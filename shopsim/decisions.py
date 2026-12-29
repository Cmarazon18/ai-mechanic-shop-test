"""What a shop owner is told, what they may answer, and the checks on it."""

SETTINGS = ("labor_rate", "ad_spend", "mechanic_pay", "job_priority")


class DecisionError(ValueError):
    """A reply broke the rules. The message says exactly how."""


class FailedDecision(Exception):
    """An owner used up its tries. The shop keeps its current settings."""


def keep_settings(report):
    """The decision used when an owner fails to give a valid one."""
    return {
        **report["settings"],
        "hire": 0,
        "reasoning": "",
        "note_to_self": report["your_last_note"],
    }


def reply_schema(config):
    """The shape of a reply, for tools that can enforce one.

    It leaves out the limits on purpose. Some tools quietly make their model try again until the
    schema fits, so limits in here would give that model extra tries the others don't get.
    """
    number, text = {"type": "integer"}, {"type": "string"}
    fields = {
        "labor_rate": number,
        "ad_spend": number,
        "hire": number,
        "mechanic_pay": number,
        "job_priority": {
            "type": "array",
            "items": {"type": "string", "enum": list(config["jobs"])},
        },
        "reasoning": text,
        "note_to_self": text,
    }
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def build_report(shop, rivals, day, total_days, trigger):
    """Everything one shop may know. Rivals show only their rate and rating."""
    last = week_totals(shop.history[-7:])
    before = week_totals(shop.history[-14:-7])
    return {
        "trigger": trigger,
        "week": day // 7 + 1,
        "weeks_left": (total_days - day + 6) // 7,
        "cash": shop.cash // 100,  # rounded down, so it never promises money that isn't there
        "profit_last_week": last["profit"],
        "busy_percent": last["busy_percent"],
        "cars_waiting": len(shop.waiting),
        "cars_turned_away": last["turned_away"],
        "rating": round(shop.rating, 1),
        "mechanics": len(shop.mechanics),
        "settings": {name: getattr(shop, name) for name in SETTINGS},
        "rivals": {
            rival.name: {"labor_rate": rival.labor_rate, "rating": round(rival.rating, 1)}
            for rival in rivals
        },
        "change_from_week_before": compare_weeks(last, before),
        "your_last_note": shop.note,
    }


def week_totals(days):
    """Add up to seven days. None means there is nothing to report yet."""
    if not days:
        return {"profit": None, "busy_percent": None, "turned_away": None}
    capacity = sum(day["mechanic_hours"] for day in days)
    busy = sum(day["busy_hours"] for day in days)
    return {
        "profit": round(sum(day["profit"] for day in days) / 100),
        "busy_percent": round(100 * busy / capacity),
        "turned_away": sum(day["turned_away"] for day in days),
    }


def compare_weeks(last, before):
    if before["profit"] is None:
        return None
    return {name: last[name] - before[name] for name in last}


def check_decision(reply, report, config):
    """Raise DecisionError if the reply is not allowed. Never fixes it quietly.

    It checks against the report, so an owner is only held to what it was told.
    """
    limits = config["limits"]
    expected = {
        "labor_rate", "ad_spend", "hire", "mechanic_pay",
        "job_priority", "reasoning", "note_to_self",
    }  # fmt: skip
    if not isinstance(reply, dict):
        raise DecisionError("The reply must be a JSON object.")
    if set(reply) != expected:
        missing, extra = sorted(expected - set(reply)), sorted(set(reply) - expected)
        raise DecisionError(f"Wrong fields. Missing: {missing}. Not allowed: {extra}.")

    for name in ("labor_rate", "ad_spend", "hire", "mechanic_pay"):
        check_number(name, reply[name], *limits[name])
    check_rate_change(reply["labor_rate"], report["settings"]["labor_rate"], limits)
    check_hire(reply["hire"], report, config)
    check_priority(reply["job_priority"], list(config["jobs"]))
    check_text("reasoning", reply["reasoning"], limits["reasoning_length"])
    check_text("note_to_self", reply["note_to_self"], limits["note_length"])


def check_number(name, value, low, high):
    # Python counts True as the number 1, so rule it out by exact type.
    if type(value) is not int:
        raise DecisionError(f"{name} must be a whole number, got {value!r}.")
    if not low <= value <= high:
        raise DecisionError(f"{name} must be from {low} to {high}, got {value}.")


def check_rate_change(new, old, limits):
    percent = limits["labor_rate_change_percent"]
    if abs(new - old) * 100 > old * percent:
        raise DecisionError(f"labor_rate can change by at most {percent}% from {old}, got {new}.")


def check_hire(hire, report, config):
    if hire == 0:
        return
    low, high = config["limits"]["mechanics"]
    staff = report["mechanics"] + hire
    if not low <= staff <= high:
        raise DecisionError(
            f"hire {hire} would leave {staff} mechanics; allowed is {low} to {high}."
        )
    cost = hire * config["costs"]["hire"]
    if hire > 0 and cost > report["cash"]:
        raise DecisionError(f"hire {hire} costs ${cost}, but cash is ${report['cash']}.")


def check_priority(priority, jobs):
    if not isinstance(priority, list) or sorted(map(str, priority)) != sorted(jobs):
        raise DecisionError(f"job_priority must list each of {jobs} once, got {priority!r}.")


def check_text(name, value, longest):
    if not isinstance(value, str):
        raise DecisionError(f"{name} must be text.")
    if len(value) > longest:
        raise DecisionError(f"{name} must be at most {longest} characters, got {len(value)}.")
