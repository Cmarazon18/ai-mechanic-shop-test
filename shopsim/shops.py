"""Shop owners that follow a script: Standard, the test bots, and Fixed.

An owner only sees its report and only sends back a decision, exactly like
an AI will. None of them can look inside the engine.
"""

BUSY_FIRST_WEEK = 75  # what to assume before there is a week of numbers


class Scripted:
    """What every script shares: the rules of the town and how to write a reply."""

    def __init__(self, config):
        self.limits = config["limits"]
        self.hire_cost = config["costs"]["hire"]
        self.busy_weeks = 0

    def reply(self, report, hire=0, reasoning="", **changes):
        """Current settings plus the changes, kept inside the limits owners are told."""
        now = report["settings"]
        new = {**now, **changes}
        rate = now["labor_rate"]
        step = rate * self.limits["labor_rate_change_percent"] // 100
        low, high = self.limits["labor_rate"]
        return {
            "labor_rate": clamp(new["labor_rate"], max(low, rate - step), min(high, rate + step)),
            "ad_spend": clamp(new["ad_spend"], *self.limits["ad_spend"]),
            "hire": self.allowed_hire(report, hire),
            "mechanic_pay": clamp(new["mechanic_pay"], *self.limits["mechanic_pay"]),
            "job_priority": list(new["job_priority"]),
            "reasoning": reasoning,
            "note_to_self": "",
        }

    def allowed_hire(self, report, hire):
        fewest, most = self.limits["mechanics"]
        # The report rounds cash to the dollar, so leave one dollar spare.
        affordable = max(0, report["cash"] - 1) // self.hire_cost
        hire = clamp(hire, *self.limits["hire"])
        return clamp(
            hire, fewest - report["mechanics"], min(most - report["mechanics"], affordable)
        )


class Standard(Scripted):
    """The no-AI shop. Same price and ads forever, and it hires by one rule."""

    def __init__(self, config):
        super().__init__(config)
        self.plan = config["standard"]

    def decide(self, report):
        plan = self.plan
        hire, why = 0, "Keep the plan."
        if report["trigger"].startswith("Weekly"):
            busy = (report["busy_percent"] or 0) > plan["busy_percent"]
            self.busy_weeks = self.busy_weeks + 1 if busy else 0
        if report["mechanics"] < plan["min_mechanics"]:
            hire, why = 1, "Below the minimum, so replace the one who left."
        elif self.busy_weeks >= plan["busy_weeks"] and report["cash"] > plan["hire_cash_above"]:
            hire, why = 1, f"Over {plan['busy_percent']}% busy for {self.busy_weeks} weeks."
            self.busy_weeks = 0  # wait for another busy stretch before hiring again
        return self.reply(
            report,
            labor_rate=plan["labor_rate"],
            ad_spend=plan["ad_spend"],
            mechanic_pay=plan["mechanic_pay"],
            hire=hire,
            reasoning=why,
        )


class Careful(Scripted):
    """Small steps. Hires only after two busy weeks and with plenty of cash."""

    def decide(self, report):
        now = report["settings"]
        rate, ads, pay = now["labor_rate"], now["ad_spend"], now["mechanic_pay"]
        busy = report["busy_percent"] or BUSY_FIRST_WEEK
        if "quit" in report["trigger"]:
            return self.reply(
                report, mechanic_pay=pay + 2, hire=1, reasoning="Replace and pay more."
            )
        if "full" in report["trigger"]:
            return self.reply(
                report, labor_rate=rate + 4, ad_spend=ads - 200, reasoning="Too busy."
            )
        if not report["trigger"].startswith("Weekly"):
            return self.reply(report, reasoning="Not reacting to one rival's price cut.")

        self.busy_weeks = self.busy_weeks + 1 if busy > 88 else 0
        if busy > 88:
            hire = 1 if self.busy_weeks >= 2 and report["cash"] > 50000 else 0
            return self.reply(
                report,
                labor_rate=rate + 3,
                ad_spend=max(200, ads - 100),
                hire=hire,
                reasoning="Busy, so charge a little more.",
            )
        if busy < 65:
            return self.reply(
                report,
                labor_rate=rate - 3,
                ad_spend=ads + 100,
                hire=-1 if busy < 45 and report["mechanics"] > 2 else 0,
                reasoning="Quiet, so a small price cut and more ads.",
            )
        return self.reply(report, reasoning="Healthy. Leave it alone.")


class PriceCutter(Scripted):
    """Undercuts the cheapest rival and grows early to handle the volume."""

    def decide(self, report):
        now = report["settings"]
        rate, ads, pay = now["labor_rate"], now["ad_spend"], now["mechanic_pay"]
        busy = report["busy_percent"] or BUSY_FIRST_WEEK
        cheapest = min((r["labor_rate"] for r in report["rivals"].values()), default=rate)
        if "quit" in report["trigger"]:
            return self.reply(report, mechanic_pay=pay + 1, hire=1, reasoning="Volume needs hands.")

        hire = 0
        if report["trigger"].startswith("Weekly"):
            if busy > 82 and report["cash"] > 30000:
                hire = 1
            elif busy < 45 and report["mechanics"] > 2:
                hire = -1
        if busy < 85:
            return self.reply(
                report,
                labor_rate=max(88, cheapest - 4),
                ad_spend=min(1200, ads + 200),
                hire=hire,
                reasoning="Undercut the cheapest rival.",
            )
        return self.reply(
            report, labor_rate=rate + 4, hire=hire, reasoning="Full, so ease the price up."
        )


class Premium(Scripted):
    """Charges above the rivals and pays well to protect its rating."""

    def decide(self, report):
        now = report["settings"]
        rate, ads = now["labor_rate"], now["ad_spend"]
        pay = max(32, now["mechanic_pay"])
        busy = report["busy_percent"] or BUSY_FIRST_WEEK
        rates = [r["labor_rate"] for r in report["rivals"].values()] or [rate]
        target = round(sum(rates) / len(rates)) + 12
        order = ["engine", "brakes", "oil"]
        if "quit" in report["trigger"]:
            return self.reply(
                report,
                mechanic_pay=pay + 1,
                hire=1,
                job_priority=order,
                reasoning="Good mechanics protect the rating.",
            )
        if not report["trigger"].startswith("Weekly"):
            return self.reply(
                report,
                labor_rate=rate + 3,
                mechanic_pay=pay,
                job_priority=order,
                reasoning="Do fewer jobs, but do them right.",
            )

        self.busy_weeks = self.busy_weeks + 1 if busy > 88 else 0
        # Stays small on purpose: a big team needs cheap work to keep it busy.
        room = report["mechanics"] < 3
        hire = 1 if room and self.busy_weeks >= 1 and report["cash"] > 45000 else 0
        if busy < 60:
            return self.reply(
                report,
                labor_rate=rate - 5,
                ad_spend=ads + 200,
                mechanic_pay=pay,
                job_priority=order,
                reasoning="Too quiet, ease the price.",
            )
        step = clamp(target - rate, -5, 5)
        return self.reply(
            report,
            labor_rate=rate + step,
            mechanic_pay=pay,
            hire=hire,
            job_priority=order,
            reasoning="Charge a bit above the town.",
        )


class Fixed(Scripted):
    """Picks one plan and never moves. Used to hunt for plans that always win."""

    def __init__(self, config, labor_rate, ad_spend, mechanic_pay, mechanics):
        super().__init__(config)
        self.plan = {
            "labor_rate": labor_rate,
            "ad_spend": ad_spend,
            "mechanic_pay": mechanic_pay,
        }
        self.mechanics = mechanics

    def decide(self, report):
        hire = self.mechanics - report["mechanics"]
        return self.reply(report, hire=hire, reasoning="Fixed plan.", **self.plan)


BOTS = {"careful": Careful, "price-cutter": PriceCutter, "premium": Premium}


def clamp(value, low, high):
    return max(low, min(high, value))
