"""Plays many fast runs with scripted owners to see whether the town is fair.

Two questions:
  1. Does any test bot win too often, and does everyone win sometimes?
  2. Is there one fixed plan that beats everybody no matter what?
"""

from collections import defaultdict
from itertools import product
from multiprocessing import Pool

from shopsim.config import load_config
from shopsim.engine import Town
from shopsim.shops import BOTS, Fixed, Standard

LINEUP = ["standard", *BOTS]

# The plans tried by the hunt: every mix of these.
RATES = [80, 95, 110, 125, 140, 160, 200]
ADS = [0, 500, 1500, 3000]
PAYS = [18, 28, 34]
STAFF = [2, 3, 4]


def make_owner(style, config):
    """A style is a bot's name, or a (rate, ads, pay, mechanics) plan."""
    if isinstance(style, tuple):
        return Fixed(config, *style)
    if style == "standard":
        return Standard(config)
    return BOTS[style](config)


def play(job):
    """One whole run. Returns {style: (profit in dollars, closed or not)}."""
    seed, weeks, lineup, config = job
    owners = [(style, make_owner(style, config)) for style in lineup]
    town = Town(seed, owners, config, weeks).run()
    return {
        shop.style: (town.profit(shop) / 100, shop.closed_on is not None) for shop in town.shops
    }


def play_all(jobs):
    with Pool() as pool:
        return pool.map(play, jobs, chunksize=8)


def summarize(results):
    """Turn a list of runs into one row of totals per style."""
    rows = defaultdict(lambda: {"runs": 0, "wins": 0, "last": 0, "closed": 0, "profits": []})
    for result in results:
        order = sorted(result, key=lambda style: result[style][0])
        rows[order[-1]]["wins"] += 1
        rows[order[0]]["last"] += 1
        for style, (profit, closed) in result.items():
            rows[style]["runs"] += 1
            rows[style]["closed"] += closed
            rows[style]["profits"].append(profit)
    return dict(rows)


def print_table(title, rows):
    print(f"\n{title}")
    titles = f"{'shop':<14}{'wins':>7}{'last':>7}{'avg profit':>13}{'worst':>11}{'best':>11}"
    print(f"{titles}{'closed':>8}")
    for style, row in sorted(rows.items(), key=lambda item: -item[1]["wins"]):
        profits, runs = row["profits"], row["runs"]
        print(
            f"{style:<14}{row['wins'] / runs:>7.0%}{row['last'] / runs:>7.0%}"
            f"{sum(profits) / runs:>13,.0f}{min(profits):>11,.0f}{max(profits):>11,.0f}"
            f"{row['closed']:>8}"
        )


def hunt_jobs(plan, seeds, weeks, config):
    """The plan plays against three of the four usual shops, taking turns to sit out."""
    jobs = []
    for seed in seeds:
        others = [style for i, style in enumerate(LINEUP) if i != seed % len(LINEUP)]
        jobs.append((seed, weeks, [plan, *others], config))
    return jobs


def try_plans(plans, seeds, weeks, config):
    """Returns [(win rate, average profit, plan)], best first."""
    jobs = [job for plan in plans for job in hunt_jobs(plan, seeds, weeks, config)]
    results = play_all(jobs)
    scores = []
    for i, plan in enumerate(plans):
        mine = results[i * len(seeds) : (i + 1) * len(seeds)]
        row = summarize(mine)[plan]
        scores.append((row["wins"] / len(seeds), sum(row["profits"]) / len(seeds), plan))
    return sorted(scores, reverse=True)


def hunt(first_seed, runs, weeks, config):
    """Try every plan briefly, then test the best few properly on different seeds."""
    plans = list(product(RATES, ADS, PAYS, STAFF))
    quick_seeds = range(first_seed + runs, first_seed + runs + 20)
    best = [plan for _, _, plan in try_plans(plans, quick_seeds, weeks, config)[:5]]
    return try_plans(best, range(first_seed, first_seed + runs), weeks, config)


def balance(runs, first_seed):
    config = load_config()
    seeds = range(first_seed, first_seed + runs)
    for weeks in (12, 52):
        rows = summarize(play_all([(seed, weeks, LINEUP, config) for seed in seeds]))
        print_table(f"{runs} runs of {weeks} weeks, seeds {seeds[0]} to {seeds[-1]}", rows)

    count = len(RATES) * len(ADS) * len(PAYS) * len(STAFF)
    print(f"\nBest fixed plans out of {count}, {runs} runs of 12 weeks each (25% wins is average)")
    print(f"{'rate':>5}{'ads':>7}{'pay':>5}{'staff':>7}{'wins':>7}{'avg profit':>13}")
    for wins, profit, (rate, ads, pay, staff) in hunt(first_seed, runs, 12, config):
        print(f"{rate:>5}{ads:>7}{pay:>5}{staff:>7}{wins:>7.0%}{profit:>13,.0f}")
