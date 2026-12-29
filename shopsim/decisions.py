"""What a shop owner is told, what they may answer, and the checks on it."""

SETTINGS = ("labor_rate", "ad_spend", "mechanic_pay", "job_priority")


class DecisionError(ValueError):
    """A reply broke the rules. The message says exactly how."""


def build_report(shop, rivals, day, total_days, trigger):
    """Everything one shop may know. Rivals show only their rate and rating."""
    last = week_totals(shop.history[-7:])
    before = week_totals(shop.history[-14:-7])
    return {
        "trigger": trigger,
        "week": day // 7 + 1,
        "weeks_left": (total_days - day + 6) // 7,
        "cash": round(shop.cash / 100),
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


def check_decision(reply, shop, config):
    """Raise DecisionError if the reply is not allowed. Never fixes it quietly."""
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
    check_rate_change(reply["labor_rate"], shop.labor_rate, limits)
    check_hire(reply["hire"], shop, config)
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


def check_hire(hire, shop, config):
    low, high = config["limits"]["mechanics"]
    staff = len(shop.mechanics) + hire
    if hire and not low <= staff <= high:
        raise DecisionError(
            f"hire {hire} would leave {staff} mechanics; allowed is {low} to {high}."
        )
    cost = max(0, hire) * config["costs"]["hire"]
    if cost * 100 > shop.cash and hire > 0:
        raise DecisionError(f"hire {hire} costs ${cost}, but cash is ${shop.cash // 100}.")


def check_priority(priority, jobs):
    if not isinstance(priority, list) or sorted(map(str, priority)) != sorted(jobs):
        raise DecisionError(f"job_priority must list each of {jobs} once, got {priority!r}.")


def check_text(name, value, longest):
    if not isinstance(value, str):
        raise DecisionError(f"{name} must be text.")
    if len(value) > longest:
        raise DecisionError(f"{name} must be at most {longest} characters, got {len(value)}.")
