import json
import re

import pytest
from helpers import good_reply, new_town

from shopsim.config import load_briefing, load_config
from shopsim.decisions import DecisionError, build_report, check_decision, reply_schema
from shopsim.shops import Standard


def first_report(town):
    return build_report(town.shops[0], town.shops[1:], 0, town.days, "Weekly check-in.")


def check(**changes):
    town = new_town(1)
    check_decision(good_reply(**changes), first_report(town), town.config)


def test_a_good_reply_passes():
    check()
    check(labor_rate=132, ad_spend=3000, hire=2, mechanic_pay=45, reasoning="x" * 600)
    check(labor_rate=88, ad_spend=0, hire=-1, mechanic_pay=18, note_to_self="x" * 300)


@pytest.mark.parametrize(
    "changes",
    [
        {"labor_rate": 133},  # more than 20% up
        {"labor_rate": 87},  # more than 20% down
        {"labor_rate": 201},
        {"labor_rate": 110.5},
        {"labor_rate": "110"},
        {"ad_spend": -1},
        {"ad_spend": 3001},
        {"hire": 3},
        {"hire": -2},
        {"hire": True},
        {"mechanic_pay": 17},
        {"mechanic_pay": 46},
        {"job_priority": ["oil", "brakes"]},
        {"job_priority": ["oil", "oil", "engine"]},
        {"job_priority": "oil"},
        {"job_priority": [["oil"], "brakes", "engine"]},
        {"reasoning": "x" * 601},
        {"note_to_self": None},
        {"cash": 1000000},  # an owner can't report its own results
    ],
)
def test_bad_replies_are_refused(changes):
    with pytest.raises(DecisionError):
        check(**changes)


def test_missing_fields_and_non_objects_are_refused():
    town = new_town(1)
    for bad in ({}, [], None, "text"):
        with pytest.raises(DecisionError):
            check_decision(bad, first_report(town), town.config)


def test_hiring_needs_the_cash_and_the_room():
    town = new_town(1)
    shop = town.shops[0]

    def try_to_hire(number):
        check_decision(good_reply(hire=number), first_report(town), town.config)

    shop.cash = 17999_99
    try_to_hire(1)
    with pytest.raises(DecisionError, match="cash"):
        try_to_hire(2)
    shop.cash = 60000_00
    shop.mechanics = shop.mechanics * 2
    with pytest.raises(DecisionError, match="mechanics"):
        try_to_hire(1)
    shop.mechanics = shop.mechanics[:1]
    with pytest.raises(DecisionError, match="mechanics"):
        try_to_hire(-1)


def test_a_shop_in_debt_can_still_reply_without_hiring():
    town = new_town(1)
    town.shops[0].cash = -100
    check_decision(good_reply(), first_report(town), town.config)


def test_the_schema_matches_the_checks():
    config = load_config()
    schema = reply_schema(config)
    assert set(schema["properties"]) == set(good_reply())
    # A limit in the schema would give some AIs hidden extra tries.
    assert not {"minimum", "maximum", "maxLength"} & set(re.findall(r"\w+", json.dumps(schema)))


def test_the_briefing_is_filled_in_and_gives_nothing_away():
    config = load_config()
    config["run"]["weeks"] = 7
    config["costs"]["hire"] = 8765
    text = load_briefing(config)
    assert "[[" not in text
    assert "lasts 7 weeks" in text
    assert "$8765" in text
    for word in ["Claude", "GPT", "Gemini", "Standard", "AI ", "seed", "0.022", "4.4"]:
        assert word not in text
    example = json.loads(text[text.rindex("{") :])
    assert set(example) == set(good_reply())


def test_reports_never_contain_a_rivals_private_numbers():
    town = new_town(1)
    me, *rivals = town.shops
    for number, rival in enumerate(rivals):
        rival.cash = 7770001 + number
        rival.mechanic_pay = 41 + number
        rival.ad_spend = 2221 + number
        rival.note = "SECRET"
    report = build_report(me, rivals, 0, town.days, "Weekly check-in.")
    for rival in report["rivals"].values():
        assert set(rival) == {"labor_rate", "rating"}
    text = json.dumps(report)
    for secret in ["SECRET", "777", "222", '"mechanic_pay": 4', *(r.style for r in rivals)]:
        assert secret not in text


def test_standard_follows_its_rules():
    town = new_town(1)
    standard = Standard(town.config)
    report = build_report(town.shops[0], town.shops[1:], 7, town.days, "Weekly check-in.")
    report["cash"] = 60001

    report["busy_percent"] = 91
    assert [standard.decide(report)["hire"] for _ in range(5)] == [0, 0, 0, 1, 0]

    # A quieter week, or not enough cash, means no hire.
    report["busy_percent"] = 90
    assert standard.decide(report)["hire"] == 0
    report["busy_percent"], report["cash"] = 95, 60000
    assert [standard.decide(report)["hire"] for _ in range(4)] == [0, 0, 0, 0]

    report["mechanics"], report["trigger"] = 1, "One of your mechanics quit."
    assert standard.decide(report)["hire"] == 1
