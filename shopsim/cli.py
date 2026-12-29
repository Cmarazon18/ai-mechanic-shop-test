"""Commands. See them all with: python -m shopsim --help"""

import argparse

from shopsim.balance import LINEUP, balance, make_owner
from shopsim.config import load_config
from shopsim.engine import Town
from shopsim.store import DB_FILE, save_run


def run(args):
    config = load_config()
    owners = [(style, make_owner(style, config)) for style in LINEUP]
    town = Town(args.seed, owners, config, args.weeks).run()
    run_id = save_run(town)

    print(f"Run {run_id}: seed {args.seed}, {town.days // 7} weeks, saved to {DB_FILE}")
    print(f"{'shop':<20}{'run by':<14}{'profit':>10}{'rate':>6}{'staff':>7}{'rating':>8}")
    for shop in sorted(town.shops, key=town.profit, reverse=True):
        closed = f"  closed on day {shop.closed_on + 1}" if shop.closed_on is not None else ""
        print(
            f"{shop.name:<20}{shop.style:<14}{town.profit(shop) / 100:>10,.0f}"
            f"{shop.labor_rate:>6}{len(shop.mechanics):>7}{shop.rating:>8.1f}{closed}"
        )


def positive(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def main():
    parser = argparse.ArgumentParser(prog="shopsim")
    commands = parser.add_subparsers(required=True)

    command = commands.add_parser("run", help="play one run with scripted shops and save it")
    command.add_argument("--seed", type=int, default=1)
    command.add_argument("--weeks", type=positive, help="default: the config's run length")
    command.set_defaults(action=run)

    command = commands.add_parser("balance", help="play many runs to check the town is fair")
    command.add_argument("--runs", type=positive, default=200)
    command.add_argument("--first-seed", type=int, default=1001)
    command.set_defaults(action=lambda args: balance(args.runs, args.first_seed))

    args = parser.parse_args()
    args.action(args)
