from shopsim.balance import LINEUP, make_owner
from shopsim.config import load_config
from shopsim.engine import Town


class Recorder:
    """Wraps an owner and remembers every report and reply."""

    def __init__(self, owner):
        self.owner = owner
        self.reports = []

    def decide(self, report):
        self.reports.append(report)
        return self.owner.decide(report)


def new_town(seed=1, lineup=LINEUP, weeks=12, config=None):
    config = config or load_config()
    return Town(seed, [(style, make_owner(style, config)) for style in lineup], config, weeks)


def good_reply(**changes):
    reply = {
        "labor_rate": 110,
        "ad_spend": 500,
        "hire": 0,
        "mechanic_pay": 28,
        "job_priority": ["brakes", "oil", "engine"],
        "reasoning": "",
        "note_to_self": "",
    }
    return {**reply, **changes}
