"""The town was approved and locked on 2026-12-29.

If a test here fails, a change moved the town. Undo it, or get the owner's approval first and
then update these numbers. Runs from before and after such a change can't be compared.
"""

import hashlib
import json

from helpers import new_town

from shopsim.config import load_config

LOCKED = [
    "run", "town", "start", "jobs", "costs", "drivers", "rating",
    "comebacks", "quitting", "limits", "wake_ups", "standard",
]  # fmt: skip


def test_the_town_numbers_have_not_changed():
    config = load_config()
    text = json.dumps({name: config[name] for name in LOCKED}, sort_keys=True)
    assert (
        hashlib.sha256(text.encode()).hexdigest()
        == "9a388693ebb79137b933311f85b92ef090d815c2971a1ebb0db8a67b7206d37c"
    )


def test_the_town_still_plays_out_the_same_way():
    results = {
        weeks: {shop.style: shop.cash for shop in new_town(42, weeks=weeks).run().shops}
        for weeks in (12, 52)
    }
    assert results == {
        12: {
            "standard": 10623660,
            "premium": 14105300,
            "careful": 7825757,
            "price-cutter": 10018520,
        },
        52: {
            "standard": 13067620,
            "premium": 14185680,
            "careful": 3980737,
            "price-cutter": 11355320,
        },
    }
