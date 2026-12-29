"""Who the drivers are, and how each one picks a shop.

The whole stream of drivers is made from the seed before the run starts.
Nothing a shop decides can add, remove or change a driver.
"""

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Driver:
    id: int
    day: int
    hour: int
    job: str
    tastes: tuple  # one personal like or dislike per seat
    comeback_luck: float  # 0 to 1; low numbers mean the repair may come back


def make_drivers(seed, days, seats, config):
    """Return {(day, hour): [drivers]} for the whole run."""
    # Two streams, so changing how one is used never shifts the other.
    rng = random.Random(f"{seed}:drivers")
    comeback_rng = random.Random(f"{seed}:comebacks")

    town = config["town"]
    jobs = list(config["jobs"])
    shares = [config["jobs"][job]["share"] for job in jobs]
    mood = 1 + rng.uniform(-1, 1) * town["mood_swing"]
    season_start = rng.uniform(0, 365)

    drivers = {}
    next_id = 0
    for day in range(days):
        season = math.sin(2 * math.pi * (day + season_start) / 365)
        expected = town["drivers_per_hour"] * mood * (1 + town["season_swing"] * season)
        for hour in range(town["hours_per_day"]):
            # 4.4 expected means 4 drivers, plus a 40% chance of a fifth.
            count = int(expected) + (rng.random() < expected % 1)
            drivers[day, hour] = []
            for _ in range(count):
                driver = Driver(
                    id=next_id,
                    day=day,
                    hour=hour,
                    job=rng.choices(jobs, shares)[0],
                    tastes=tuple(random_taste(rng) for _ in range(seats)),
                    comeback_luck=comeback_rng.random(),
                )
                drivers[day, hour].append(driver)
                next_id += 1
    return drivers


def random_taste(rng):
    # The standard "Gumbel" bell-like curve for modelling choices: mostly
    # small numbers, now and then a big one (a driver who just loves a shop).
    return -math.log(-math.log(rng.random() or 1e-12))


def choose_shop(driver, shops, config):
    """Return the shop this driver picks, or None if they leave town.

    Each shop gets a score. The driver takes the highest one, unless even
    that is too low.
    """
    weights = config["drivers"]
    best_shop = None
    best_score = weights["leave_town_below"]
    for shop in shops:
        score = shop_appeal(shop, weights) + driver.tastes[shop.seat]
        if score > best_score:
            best_shop, best_score = shop, score
    return best_shop


def shop_appeal(shop, weights):
    """How good a shop looks to an average driver. Zero is an ordinary shop."""
    rating = weights["rating_weight"] * (shop.rating - weights["usual_rating"])
    wait = weights["wait_weight"] * len(shop.waiting)

    # Every dollar over the usual rate hurts, and hurts more the higher it gets.
    # Otherwise a shop could charge the maximum and buy the customers back with ads.
    dollars_over = shop.labor_rate - weights["usual_rate"]
    price = weights["price_weight"] * dollars_over
    price += weights["high_price_weight"] * max(0, dollars_over) ** 2

    # log() makes each extra ad dollar worth less than the one before.
    ads = weights["ad_weight"] * math.log(1 + shop.ad_spend / weights["ad_scale"])

    return rating - price - wait + ads
