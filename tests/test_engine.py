import pytest
from helpers import Recorder, good_reply, new_town

from shopsim.config import load_config
from shopsim.engine import Car, Mechanic

WASTEFUL = (60, 3000, 45, 4)  # loses money as fast as the limits allow


@pytest.mark.parametrize("weeks", [12, 52])
def test_same_seed_gives_an_identical_run(weeks):
    first, second = new_town(7, weeks=weeks).run(), new_town(7, weeks=weeks).run()
    assert first.ledger == second.ledger
    assert first.decisions == second.decisions
    assert first.shops[0].name == second.shops[0].name


def test_different_seeds_give_different_runs():
    assert new_town(1).run().ledger != new_town(2).run().ledger


@pytest.mark.parametrize("seed", range(10))
def test_every_ledger_adds_up(seed):
    town = new_town(seed, ["standard", "careful", "premium", WASTEFUL], weeks=52).run()
    for shop in town.shops:
        entries = [cents for _, _, seat, _, cents in town.ledger if seat == shop.seat]
        assert all(type(cents) is int for cents in entries)
        assert shop.cash == 60000 * 100 + sum(entries)


def test_decisions_cannot_change_the_drivers_or_the_luck():
    calm = new_town(3).run()
    wild = new_town(3, ["standard", "careful", "premium", WASTEFUL]).run()
    assert calm.ledger != wild.ledger
    assert calm.drivers == wild.drivers
    assert calm.quit_luck == wild.quit_luck


@pytest.mark.parametrize("seed", range(5))
def test_the_order_shops_are_handled_in_does_not_matter(seed):
    normal, backwards = new_town(seed, weeks=52), new_town(seed, weeks=52)
    backwards.shops.reverse()
    normal.run(), backwards.run()
    assert {s.seat: s.cash for s in normal.shops} == {s.seat: s.cash for s in backwards.shops}


def test_everyone_decides_from_the_same_snapshot():
    town = new_town(5)
    recorders = []
    for shop in town.shops:
        shop.owner = Recorder(shop.owner)
        recorders.append(shop.owner)
    rates_before = {shop.name: shop.labor_rate for shop in town.shops}
    meetings = 0
    while town.day < town.days:
        for recorder in recorders:
            recorder.reports.clear()
        town.run_day()
        for recorder in recorders:
            for report in recorder.reports:
                meetings += 1
                for name, rival in report["rivals"].items():
                    assert rival["labor_rate"] == rates_before[name]
        rates_before = {shop.name: shop.labor_rate for shop in town.shops}
    assert meetings >= 48


def test_first_decision_is_on_day_one_and_early_ones_are_a_week_apart():
    town = new_town(4, weeks=52).run()
    early_total = 0
    for shop in town.shops:
        days = [(day, report["trigger"]) for day, seat, report, *_ in town.decisions
                if seat == shop.seat]  # fmt: skip
        assert days[0][0] == 0
        assert [day for day, trigger in days if trigger.startswith("Weekly")] == list(
            range(0, 364, 7)
        )
        early = [day for day, trigger in days if not trigger.startswith("Weekly")]
        early_total += len(early)
        assert all(b - a >= 7 for a, b in zip(early, early[1:], strict=False))
    assert early_total > 0


def test_a_broke_shop_closes_and_its_profit_is_locked():
    town = new_town(1, ["standard", "careful", "premium", WASTEFUL], weeks=52).run()
    broke = next(shop for shop in town.shops if shop.style == WASTEFUL)
    assert broke.closed_on % 7 == 6
    assert broke.cash < 0
    assert max(day for day, _, seat, _, _ in town.ledger if seat == broke.seat) == broke.closed_on
    others = [shop for shop in town.shops if shop is not broke and shop.closed_on is None]
    for shop in others:
        assert broke not in town.rivals(shop)


def test_a_week_of_ads_costs_exactly_the_chosen_amount():
    town = new_town(1, weeks=1)
    for shop in town.shops:
        shop.owner = type("Owner", (), {"decide": lambda self, r: good_reply(ad_spend=1001)})()
    town.run()
    ads = [cents for _, _, seat, kind, cents in town.ledger if kind == "ads" and seat == 0]
    assert len(ads) == 7
    assert sum(ads) == -100100


def test_one_job_earns_what_the_spec_says():
    town = new_town(1)
    shop = town.shops[0]
    shop.today = {"profit": 0}
    driver = town.drivers[0, 0][0]
    lucky = type(driver)(**{**driver.__dict__, "job": "brakes", "comeback_luck": 0.99})
    unlucky = type(driver)(**{**driver.__dict__, "job": "brakes", "comeback_luck": 0.0})

    town.finish_job(shop, Mechanic(car=Car(lucky, 0)))
    assert town.ledger[-1][3:] == ("job", (2 * (110 - 60) + 78) * 100)
    rating = shop.rating
    town.finish_job(shop, Mechanic(car=Car(unlucky, 0)))
    assert town.ledger[-1][3:] == ("comeback", -2 * 45 * 100)
    assert shop.rating < rating


def test_rushing_low_pay_and_new_hires_cause_more_comebacks():
    town = new_town(1)
    shop = town.shops[0]
    normal = town.comeback_chance(shop, Mechanic())
    assert town.comeback_chance(shop, Mechanic(new_until=45)) > normal
    shop.mechanic_pay = 20
    assert town.comeback_chance(shop, Mechanic()) > normal
    shop.mechanic_pay = 28
    shop.waiting = [None] * 7
    assert town.comeback_chance(shop, Mechanic()) > normal


def test_quitters_join_the_best_paying_rival_with_an_open_bay():
    town = new_town(1)
    loser, full, best, other = town.shops
    full.mechanic_pay, best.mechanic_pay, other.mechanic_pay = 45, 40, 35
    full.mechanics = [Mechanic() for _ in range(4)]
    town.quit_luck[0][loser.seat] = (0.0, 0, 0.5)
    for shop in (full, best, other):
        town.quit_luck[0][shop.seat] = (1.0, 0, 0.5)
    assert town.mechanics_quit() == [loser]
    assert [len(shop.mechanics) for shop in town.shops] == [1, 4, 3, 2]
    # The last mechanic never leaves.
    assert town.mechanics_quit() == []


def test_drivers_leave_town_when_every_option_is_bad():
    config = load_config()
    config["start"]["labor_rate"] = 200
    expensive = new_town(1, config=config)
    for shop in expensive.shops:
        shop.owner = type("Owner", (), {"decide": lambda self, r: good_reply(labor_rate=200)})()
    assert expensive.run().left_town > 5 * new_town(1).run().left_town


def test_hiring_is_booked_when_the_day_starts():
    hours = {hour for _, hour, _, kind, _ in new_town(1).run().ledger if kind == "hiring"}
    assert hours == {0}
