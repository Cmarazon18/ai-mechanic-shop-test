"""Starts, plays, pauses and resumes saved runs."""

import copy
import fcntl
import json
import time
from contextlib import contextmanager

from shopsim.ai.base import make_connector
from shopsim.ai.owner import AIOwner, PauseRun
from shopsim.balance import make_owner
from shopsim.config import ROOT, load_briefing
from shopsim.decisions import DecisionError, reply_schema
from shopsim.engine import Town
from shopsim.shops import BOTS
from shopsim.store import SavedRun, StoreError, create_run

LOCK_FILE = ROOT / "data" / "run.lock"


def make_lineup(ai_names):
    """Standard, the chosen AIs, and test bots in any AI seats left over."""
    return ["standard", *ai_names, *list(BOTS)[: 3 - len(ai_names)]]


def make_connectors(names, config, secrets):
    """Also checks that each one has what it needs, before anything starts."""
    connectors = {}
    for name in names:
        connector = make_connector(
            config["ai"][name], config["ai_calls"], reply_schema(config), secrets
        )
        connector.check_ready()
        connectors[name] = connector
    return connectors


def start_run(db, seed, weeks, ai_names, config):
    """Save a new run, ready to be played."""
    config = copy.deepcopy(config)
    config["run"]["weeks"] = weeks
    lineup = make_lineup(ai_names)
    return create_run(db, seed, weeks, config, lineup, load_briefing(config))


def reopen_run(db, run_id, config):
    """Get a saved run ready to go on. The town, models and briefing stay as they were.

    Only the call limits come from today's config.toml, so the limit can be raised.
    """
    saved = SavedRun(db, run_id)
    if saved.status == "finished":
        raise StoreError(f"Run {run_id} is already finished.")
    saved.config["ai_calls"] = config["ai_calls"]
    return saved


def ai_names(saved):
    return [name for name in saved.lineup if name in saved.config["ai"]]


def play(saved, connectors, sleep=None):
    """Play until the run is finished or has to pause. Returns the town.

    Days that were played before are replayed from saved answers, with no AI calls.
    """
    config = saved.config
    owners = []
    for name in saved.lineup:
        if name in connectors:
            owner = AIOwner(name, connectors[name], saved.briefing, config, saved, sleep)
        else:
            owner = make_owner(name, config)
        owners.append((name, owner))

    town = Town(saved.seed, owners, config, saved.weeks)
    saved.set_status("running")
    try:
        while town.day < town.days:
            town.run_day()
            saved.save_progress(town)
    except PauseRun as reason:
        saved.set_status("paused", str(reason))
    except KeyboardInterrupt:
        saved.set_status("paused", "Stopped by hand.")
    except BaseException as error:
        known = isinstance(error, StoreError)
        saved.set_status("paused", str(error) if known else f"Crashed: {type(error).__name__}")
        raise
    else:
        saved.set_status("finished")
    return town


@contextmanager
def only_one_run(path=LOCK_FILE):
    """Two runs at once could resume the same run twice, and share one usage limit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StoreError("Another run is already going.") from None
        yield


def sample_report(config):
    """A realistic report from week 4 of a run, for trying out a connector."""
    lineup = make_lineup([])
    town = Town(1, [(name, make_owner(name, config)) for name in lineup], config)
    while town.day < 22:
        town.run_day()
    return town.decisions[-1][2]


def check_ai(name, connector, config):
    """Make one real call with the sample report. Returns (answer, seconds, problem)."""
    report = sample_report(config)
    owner = AIOwner(name, connector, load_briefing(config), config, log=None)
    started = time.monotonic()
    answer = None
    try:
        answer = owner.ask_connector(json.dumps(report, indent=2))
        owner.read(answer, report)
    except DecisionError as error:
        problem = f"The reply was refused: {error}"
    except Exception as error:
        problem = owner.describe(error)
    else:
        problem = None
    return answer, time.monotonic() - started, problem
