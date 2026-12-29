"""The town: clock, jobs, money and mechanics.

Each day runs in this order: decisions (if any are due), eight working hours,
then the day's bills, quitting and closures. All money is whole cents.
"""

import random
from dataclasses import dataclass, field

from shopsim.customers import choose_shop, make_drivers
from shopsim.decisions import FailedDecision, build_report, check_decision, keep_settings

SHOP_NAMES = ["Northside Auto", "Riverside Garage", "Main Street Motors", "Hilltop Repair"]


@dataclass
class Car:
    driver: object
    hours_left: int
    waited: int = 0


@dataclass
class Mechanic:
    new_until: int = 0  # day the "new hire" period ends
    car: Car | None = None


@dataclass
class Shop:
    seat: int
    name: str
    style: str  # who is really in charge; never shown to rivals
    owner: object  # anything with decide(report) -> reply
    cash: int
    rating: float
    labor_rate: int
    ad_spend: int
    mechanic_pay: int
    job_priority: list
    mechanics: list
    waiting: list = field(default_factory=list)
    history: list = field(default_factory=list)  # one entry per finished day
    today: dict = field(default_factory=dict)
    note: str = ""
    closed_on: int | None = None
    last_early_wake: int = -999
    wake_reason: str | None = None
    cut_rate_today: bool = False


class Town:
    def __init__(self, seed, owners, config, weeks=None):
        """owners is a list of (style, owner), one per shop."""
        self.seed = seed
        self.config = config
        self.days = (weeks or config["run"]["weeks"]) * 7
        self.day = 0
        self.hour = 0
        self.ledger = []
        self.decisions = []
        self.left_town = 0

        # Who gets which name and seat is part of the seed.
        setup = random.Random(f"{seed}:setup")
        owners = setup.sample(owners, len(owners))
        names = setup.sample(SHOP_NAMES, len(owners))
        self.shops = [
            self.new_shop(seat, name, style, owner)
            for seat, (name, (style, owner)) in enumerate(zip(names, owners, strict=True))
        ]
        self.drivers = make_drivers(seed, self.days, len(owners), config)
        self.quit_luck = make_quit_luck(seed, self.days, len(owners))

    def new_shop(self, seat, name, style, owner):
        start = self.config["start"]
        return Shop(
            seat=seat,
            name=name,
            style=style,
            owner=owner,
            cash=start["cash"] * 100,
            rating=start["rating"],
            labor_rate=start["labor_rate"],
            ad_spend=start["ad_spend"],
            mechanic_pay=start["mechanic_pay"],
            job_priority=list(self.config["jobs"]),
            mechanics=[Mechanic() for _ in range(start["mechanics"])],
        )

    def open_shops(self):
        return [shop for shop in self.shops if shop.closed_on is None]

    def rivals(self, shop):
        return [other for other in self.open_shops() if other is not shop]

    # ---- clock ----

    def run(self):
        while self.day < self.days:
            self.run_day()
        return self

    def run_day(self):
        for shop in self.open_shops():
            shop.today = {"profit": 0, "busy_hours": 0, "mechanic_hours": 0, "turned_away": 0}
            shop.cut_rate_today = False
        self.hour = 0
        self.hold_decisions()
        for hour in range(self.config["town"]["hours_per_day"]):
            self.hour = hour
            self.drivers_arrive()
            for shop in self.open_shops():
                self.work_one_hour(shop)
        self.end_day()
        self.day += 1

    # ---- money ----

    def pay(self, shop, kind, cents):
        """The only place cash changes, so the ledger can never disagree with it."""
        self.ledger.append((self.day, self.hour, shop.seat, kind, cents))
        shop.cash += cents
        shop.today["profit"] += cents

    def profit(self, shop):
        return shop.cash - self.config["start"]["cash"] * 100

    # ---- decisions ----

    def hold_decisions(self):
        """Everyone due decides from the same snapshot, then all changes land at once."""
        due = [(shop, self.trigger(shop)) for shop in self.open_shops()]
        due = [(shop, trigger) for shop, trigger in due if trigger]
        reports = [
            build_report(shop, self.rivals(shop), self.day, self.days, trigger)
            for shop, trigger in due
        ]
        answers = [self.ask(shop, report) for (shop, _), report in zip(due, reports, strict=True)]
        for (shop, _), report, (reply, error) in zip(due, reports, answers, strict=True):
            self.apply_decision(shop, reply)
            self.decisions.append((self.day, shop.seat, report, reply, error))

    def ask(self, shop, report):
        """Returns (decision, None), or (current settings, what went wrong)."""
        try:
            reply = shop.owner.decide(report)
        except FailedDecision as failure:
            return keep_settings(report), str(failure)
        check_decision(reply, report, self.config)
        return reply, None

    def trigger(self, shop):
        reason, shop.wake_reason = shop.wake_reason, None
        if self.day % 7 == 0:
            return f"Weekly check-in. {reason}" if reason else "Weekly check-in."
        if reason:
            shop.last_early_wake = self.day
        return reason

    def apply_decision(self, shop, reply):
        cut = self.config["wake_ups"]["rival_cut_percent"]
        shop.cut_rate_today = reply["labor_rate"] * 100 <= shop.labor_rate * (100 - cut)
        shop.labor_rate = reply["labor_rate"]
        shop.ad_spend = reply["ad_spend"]
        shop.mechanic_pay = reply["mechanic_pay"]
        shop.job_priority = list(reply["job_priority"])
        shop.note = reply["note_to_self"]
        if reply["hire"] < 0:
            self.remove_mechanic(shop)
        for _ in range(reply["hire"]):
            self.pay(shop, "hiring", -self.config["costs"]["hire"] * 100)
            new_until = self.day + self.config["comebacks"]["new_hire_days"]
            shop.mechanics.append(Mechanic(new_until))

    # ---- drivers and repairs ----

    def drivers_arrive(self):
        for driver in self.drivers[self.day, self.hour]:
            shop = choose_shop(driver, self.open_shops(), self.config)
            if shop is None:
                self.left_town += 1
            elif len(shop.waiting) >= self.config["town"]["lot_size"]:
                shop.today["turned_away"] += 1
            else:
                hours = self.config["jobs"][driver.job]["hours"]
                shop.waiting.append(Car(driver, hours))

    def work_one_hour(self, shop):
        for mechanic in shop.mechanics:
            if mechanic.car is None and shop.waiting:
                mechanic.car = self.take_next_car(shop)
            shop.today["mechanic_hours"] += 1
            if mechanic.car is None:
                continue
            shop.today["busy_hours"] += 1
            mechanic.car.hours_left -= 1
            if mechanic.car.hours_left == 0:
                self.finish_job(shop, mechanic)
        for car in shop.waiting:
            car.waited += 1

    def take_next_car(self, shop):
        """Follow the owner's job order, unless someone has waited far too long."""
        for car in shop.waiting:
            if car.waited > self.config["town"]["max_wait_hours"]:
                break
        else:
            # min() keeps the earliest arrival when two jobs rank the same.
            car = min(shop.waiting, key=lambda car: shop.job_priority.index(car.driver.job))
        shop.waiting.remove(car)
        return car

    def finish_job(self, shop, mechanic):
        car, mechanic.car = mechanic.car, None
        job = self.config["jobs"][car.driver.job]
        costs = self.config["costs"]
        margin = shop.labor_rate - costs["shop_cost_per_hour"]
        self.pay(shop, "job", (job["hours"] * margin + job["parts_profit"]) * 100)

        came_back = car.driver.comeback_luck < self.comeback_chance(shop, mechanic)
        if came_back:
            self.pay(shop, "comeback", -job["hours"] * costs["comeback_per_hour"] * 100)
        self.update_rating(shop, car.waited, came_back)

    def comeback_chance(self, shop, mechanic):
        rules = self.config["comebacks"]
        chance = rules["base"]
        chance += rules["low_pay_per_dollar"] * max(0, rules["fair_pay"] - shop.mechanic_pay)
        if len(shop.waiting) > rules["rushed_above_waiting"]:
            chance += rules["rushed"]
        if mechanic.new_until > self.day:
            chance += rules["new_hire"]
        return chance

    def update_rating(self, shop, waited, came_back):
        rules = self.config["rating"]
        score = rules["best"] - waited * rules["wait_penalty"]
        if came_back:
            score -= rules["comeback_penalty"]
        rating = shop.rating + (score - shop.rating) * rules["speed"]
        shop.rating = min(5, max(1, rating))

    # ---- end of day ----

    def end_day(self):
        for shop in self.open_shops():
            self.pay_daily_bills(shop)
        quitters = self.mechanics_quit()
        for shop in self.open_shops():
            shop.history.append(shop.today)
        if self.day % 7 == 6:
            self.close_broke_shops()
        for shop in self.open_shops():
            shop.wake_reason = self.early_wake_reason(shop, shop in quitters)

    def pay_daily_bills(self, shop):
        costs = self.config["costs"]
        hours = self.config["town"]["hours_per_day"]
        # Dollars x percent is already cents, so no rounding is needed.
        wages = len(shop.mechanics) * shop.mechanic_pay * hours * costs["wage_percent"]
        self.pay(shop, "wages", -wages)
        self.pay(shop, "overhead", -costs["overhead_per_day"] * 100)
        # A week of ads rarely divides evenly by 7. Charging the difference
        # between running totals makes the seven days add up to the exact cent.
        day_of_week = self.day % 7
        week = shop.ad_spend * 100
        self.pay(shop, "ads", week * day_of_week // 7 - week * (day_of_week + 1) // 7)

    def mechanics_quit(self):
        """Each shop can lose one mechanic a week, on a day fixed by the seed."""
        rules = self.config["quitting"]
        leaving = []
        for shop in self.open_shops():
            luck, quit_day, _ = self.quit_luck[self.day // 7][shop.seat]
            best_pay = max((rival.mechanic_pay for rival in self.rivals(shop)), default=0)
            dollars_behind = max(0, best_pay - shop.mechanic_pay)
            chance = rules["base"] + rules["per_dollar_behind"] * dollars_behind
            if quit_day == self.day % 7 and luck < chance and len(shop.mechanics) > 1:
                leaving.append(shop)
        # Two quitting on one day may want the same bay. Luck decides, not seat order.
        leaving.sort(key=lambda shop: self.quit_luck[self.day // 7][shop.seat][0])
        for shop in leaving:
            self.remove_mechanic(shop)
        for shop in leaving:
            self.join_rival(shop)
        return leaving

    def join_rival(self, old_shop):
        """The quitter goes to the best-paying rival with an open bay, if any."""
        tie_break = self.quit_luck[self.day // 7]
        bays = self.config["town"]["bays"]
        options = [
            rival
            for rival in self.rivals(old_shop)
            if len(rival.mechanics) < bays and rival.mechanic_pay >= old_shop.mechanic_pay
        ]
        if options:
            best = max(options, key=lambda shop: (shop.mechanic_pay, tie_break[shop.seat][2]))
            best.mechanics.append(Mechanic())  # already experienced, so not "new"

    def remove_mechanic(self, shop):
        """The newest one goes. Their half-done car goes back to the front of the line."""
        mechanic = shop.mechanics.pop()
        if mechanic.car:
            shop.waiting.insert(0, mechanic.car)

    def close_broke_shops(self):
        for shop in self.open_shops():
            if shop.cash < 0:
                shop.closed_on = self.day
                shop.waiting = []
                shop.mechanics = []

    def early_wake_reason(self, shop, lost_mechanic):
        tomorrow = self.day + 1
        weekly_is_next = tomorrow % 7 == 0
        rested = tomorrow - shop.last_early_wake >= self.config["wake_ups"]["days_between"]
        if not (weekly_is_next or rested):
            return None
        if lost_mechanic:
            return "One of your mechanics quit."
        if shop.today["turned_away"]:
            return "Your lot is full and cars are being turned away."
        if any(rival.cut_rate_today for rival in self.rivals(shop)):
            return "A rival cut its labor rate by 10% or more."
        return None


def make_quit_luck(seed, days, seats):
    """For every week and seat: (luck, day of the week, tie-break), all from the seed."""
    rng = random.Random(f"{seed}:quitting")
    return [
        [(rng.random(), rng.randrange(7), rng.random()) for _ in range(seats)]
        for _ in range(days // 7)
    ]
