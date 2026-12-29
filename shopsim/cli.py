"""Commands. See them all with: python -m shopsim --help"""

import argparse
import sys
from contextlib import closing

from shopsim.ai.base import TechnicalProblem
from shopsim.balance import balance
from shopsim.config import load_config, load_secrets
from shopsim.runner import (
    ai_names,
    check_ai,
    make_connectors,
    only_one_run,
    play,
    reopen_run,
    start_run,
)
from shopsim.store import StoreError, latest_unfinished, open_db


class Stop(Exception):
    """Ends the program with a message instead of a crash report."""


def run(args):
    config = load_config()
    weeks = args.weeks or config["run"]["weeks"]
    names = known_ais(args.ai, config)
    if len(names) > 3:
        raise Stop("There are only 3 seats for AIs.")
    with only_one_run():
        connectors = make_connectors(names, config, load_secrets())
        confirm(connectors, config, weeks, args.yes)
        with closing(open_db()) as db:
            saved = start_run(db, args.seed, weeks, names, config)
            finish(saved, connectors)


def resume(args):
    config = load_config()
    with only_one_run(), closing(open_db()) as db:
        run_id = args.run or latest_unfinished(db)
        if run_id is None:
            raise Stop("There is no paused run.")
        saved = reopen_run(db, run_id, config)
        connectors = make_connectors(ai_names(saved), saved.config, load_secrets())
        weeks_left = saved.weeks - saved.days_done // 7
        confirm(connectors, saved.config, weeks_left, args.yes, saved.count_calls())
        finish(saved, connectors)


def finish(saved, connectors):
    print(f"Run {saved.id}: seed {saved.seed}, {saved.weeks} weeks", flush=True)
    town = play(saved, connectors)
    print_results(town, saved)
    if saved.status == "paused":
        message = saved.db.execute("SELECT message FROM runs WHERE id = ?", (saved.id,)).fetchone()[
            0
        ]
        raise Stop(
            f"PAUSED on day {town.day + 1}. {message}\n"
            f"Go on with: python -m shopsim resume --run {saved.id}"
        )


def print_results(town, saved):
    failed = {shop.seat: 0 for shop in town.shops}
    for _, seat, _, _, error in town.decisions:
        failed[seat] += error is not None
    titles = f"{'shop':<20}{'run by':<14}{'profit':>10}{'rate':>6}{'staff':>7}{'rating':>8}"
    print(f"{titles}{'failed':>8}")
    for shop in sorted(town.shops, key=town.profit, reverse=True):
        closed = f"  closed on day {shop.closed_on + 1}" if shop.closed_on is not None else ""
        print(
            f"{shop.name:<20}{shop.style:<14}{town.profit(shop) / 100:>10,.0f}"
            f"{shop.labor_rate:>6}{len(shop.mechanics):>7}{shop.rating:>8.1f}"
            f"{failed[shop.seat]:>8}{closed}"
        )
    if ai_names(saved):
        print(f"AI calls used: {saved.count_calls()}")


def check(args):
    config = load_config()
    names = known_ais(args.ai or [name for name in config["ai"] if name != "fake"], config)
    all_good = True
    for name in names:
        print(f"\n{name}: model {config['ai'][name]['model']}")
        try:
            connectors = make_connectors([name], config, load_secrets())
        except TechnicalProblem as error:
            print(f"  NOT READY  {error}")
            all_good = False
            continue
        if connectors[name].real and not args.yes:
            ask_yes(f"  This makes 1 real call to {name}.")
        answer, seconds, problem = check_ai(name, connectors[name], config)
        if answer:
            print(f"  signed in  yes, with {answer.tool_version}, in {seconds:.1f} seconds")
            print(f"  tokens     {answer.input_tokens} in, {answer.output_tokens} out")
            print(f"  reply      {answer.text}")
        print(f"  PROBLEM    {problem}" if problem else "  OK         format and limits are fine")
        all_good = all_good and problem is None
    if not all_good:
        raise Stop("\nNot every AI is ready.")


def known_ais(names, config):
    for name in names:
        if name not in config["ai"]:
            raise Stop(f"There is no [ai.{name}] in config.toml. Known: {', '.join(config['ai'])}.")
    if len(set(names)) != len(names):
        raise Stop("Each AI can only have one shop.")
    return names


def confirm(connectors, config, weeks, already_yes, used=0):
    """Real AIs use up someone's plan, so never start them without a clear yes."""
    real = [name for name, connector in connectors.items() if connector.real]
    if not real or already_yes:
        return
    most = max(0, config["ai_calls"]["max_per_run"] - used)
    ask_yes(
        f"This uses real AI: {', '.join(real)}. Expect about {weeks * len(real)} to "
        f"{weeks * 2 * len(real)} calls, and never more than {most}."
    )


def ask_yes(question):
    if not sys.stdin.isatty():
        raise Stop(f"{question.strip()} Add --yes to allow it.")
    if input(f"{question} Type yes to go on: ").strip().lower() != "yes":
        raise Stop("Nothing was started.")


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def make_parser():
    parser = argparse.ArgumentParser(prog="shopsim")
    commands = parser.add_subparsers(required=True)

    command = commands.add_parser("run", help="play one run and save it")
    command.add_argument("--seed", type=int, default=1)
    command.add_argument("--weeks", type=positive, help="default: the config's run length")
    command.add_argument(
        "--ai", nargs="+", default=[], metavar="NAME", help="AIs from config.toml, such as fake"
    )
    command.add_argument("--yes", action="store_true", help="allow real AI calls without asking")
    command.set_defaults(action=run)

    command = commands.add_parser("resume", help="go on with a paused run")
    command.add_argument("--run", type=int, help="default: the newest unfinished run")
    command.add_argument("--yes", action="store_true", help="allow real AI calls without asking")
    command.set_defaults(action=resume)

    command = commands.add_parser("check-ai", help="send each AI one sample report")
    command.add_argument("ai", nargs="*", metavar="NAME", help="default: every real AI")
    command.add_argument("--yes", action="store_true", help="allow real AI calls without asking")
    command.set_defaults(action=check)

    command = commands.add_parser("balance", help="play many runs to check the town is fair")
    command.add_argument("--runs", type=positive, default=200)
    command.add_argument("--first-seed", type=int, default=1001)
    command.set_defaults(action=lambda args: balance(args.runs, args.first_seed))
    return parser


def main(arguments=None):
    args = make_parser().parse_args(arguments)
    try:
        args.action(args)
    except (Stop, StoreError, TechnicalProblem, PermissionError) as problem:
        sys.exit(str(problem))
