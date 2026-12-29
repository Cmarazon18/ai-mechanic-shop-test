"""Whole runs with the fake AI: bad replies, technical trouble, pausing and resuming."""

import json

import pytest
from helpers import good_reply

from shopsim.ai import fake
from shopsim.ai.base import TechnicalProblem
from shopsim.config import load_config
from shopsim.decisions import reply_schema
from shopsim.runner import only_one_run, play, reopen_run, start_run
from shopsim.store import SavedRun, StoreError, open_db

LIMIT = TechnicalProblem("Usage limit reached.", raw="429")
TIMEOUT = TechnicalProblem("No answer within 180 seconds.")


def fake_ai(*script, config=None, secrets=None):
    config = config or load_config()
    connector = fake.Connector(
        config["ai"]["fake"], config["ai_calls"], reply_schema(config), secrets or {}, script=script
    )
    return connector


class Game:
    """A saved run with one fake AI, plus what happened while playing it."""

    def __init__(self, db, *script, weeks=4, seed=1, config=None):
        self.db = db
        self.config = config or load_config()
        self.saved = start_run(db, seed, weeks, ["fake"], self.config)
        self.play(*script)

    def play(self, *script):
        self.connector = fake_ai(*script, config=self.config)
        self.waits = []
        self.town = play(self.saved, {"fake": self.connector}, sleep=self.waits.append)

    def resume(self, *script):
        # A new SavedRun, because in real life the program has been restarted.
        self.saved = reopen_run(self.db, self.saved.id, self.config)
        self.play(*script)

    @property
    def shop(self):
        return next(shop for shop in self.town.shops if shop.style == "fake")

    def decisions(self):
        return [row for row in self.town.decisions if row[1] == self.shop.seat]

    def calls(self, columns="outcome, attempt, answer, problem"):
        query = f"SELECT {columns} FROM ai_calls WHERE run_id = ? ORDER BY id"
        return self.db.execute(query, (self.saved.id,)).fetchall()

    def message(self):
        query = "SELECT message FROM runs WHERE id = ?"
        return self.db.execute(query, (self.saved.id,)).fetchone()[0]


def test_a_normal_run_is_saved_completely(db):
    game = Game(db, good_reply(labor_rate=125, note_to_self="Remember me."))
    assert game.saved.status == "finished"
    assert game.waits == []
    first, second = game.decisions()[:2]
    assert first[3]["labor_rate"] == 125
    assert second[2]["settings"]["labor_rate"] == 125
    assert second[2]["your_last_note"] == "Remember me."
    for model, version, seconds, tokens in game.calls(
        "model, tool_version, seconds, output_tokens"
    ):
        assert (model, version, tokens) == ("fake", "fake 1", 1)
        assert seconds >= 0

    again = SavedRun(db, game.saved.id)
    assert again.ledger == game.town.ledger
    assert [json.loads(row[3]) for row in again.decisions] == [d[3] for d in game.town.decisions]
    wrong = db.execute(
        """SELECT shops.seat FROM shops JOIN ledger USING (run_id, seat)
           GROUP BY shops.seat HAVING cash_cents != start_cents + SUM(cents)"""
    ).fetchall()
    assert wrong == []


@pytest.mark.parametrize(
    ("bad", "complaint"),
    [
        ("{not json", "not valid JSON"),
        ("", "not valid JSON"),
        ("[" * 100_000, "not valid JSON"),
        ("half an emoji \ud83d", "not valid JSON"),
        (good_reply(labor_rate=500), "labor_rate must be from 60 to 200, got 500."),
        (good_reply(labor_rate=150), "at most 20% from 110, got 150."),
        (good_reply(ad_spend=99999), "ad_spend must be from 0 to 3000"),
    ],
)
def test_a_bad_reply_gets_one_more_try_with_the_exact_error(db, bad, complaint):
    game = Game(db, bad, good_reply(labor_rate=120))
    assert game.saved.status == "finished"
    assert game.waits == []
    day, _, _, reply, error = game.decisions()[0]
    assert (day, reply["labor_rate"], error) == (0, 120, None)
    assert complaint in game.connector.messages[1]
    assert '"trigger": "Weekly check-in."' in game.connector.messages[1]
    assert [call[:2] for call in game.calls()[:3]] == [("answered", 1), ("answered", 2),
                                                       ("answered", 1)]  # fmt: skip


def test_odd_characters_in_a_good_reply_are_saved(db):
    game = Game(db, json.dumps(good_reply(reasoning="\ud83d <b>é</b>\x00", note_to_self="🔧")))
    assert game.saved.status == "finished"
    assert game.decisions()[0][3]["reasoning"] == "\ud83d <b>é</b>\x00"
    assert game.decisions()[1][2]["your_last_note"] == "🔧"


def test_two_bad_replies_keep_the_settings_and_log_a_failed_decision(db):
    start = good_reply(labor_rate=120, note_to_self="Keep this.")
    game = Game(db, start, "nonsense", good_reply(hire=9))
    _, _, _, reply, error = game.decisions()[1]
    assert "hire must be from -1 to 2, got 9." in error
    assert reply["labor_rate"] == 120
    assert reply["hire"] == 0
    assert reply["note_to_self"] == "Keep this."
    assert game.saved.status == "finished"
    saved_errors = [row[4] for row in SavedRun(db, game.saved.id).decisions if row[4]]
    assert saved_errors == [error]


def test_short_technical_trouble_is_waited_out_and_is_not_a_bad_decision(db):
    game = Game(db, TIMEOUT, TIMEOUT, good_reply(labor_rate=121))
    assert game.waits == [10, 60]
    assert game.saved.status == "finished"
    assert game.decisions()[0][3]["labor_rate"] == 121
    assert all(error is None for *_, error in game.decisions())
    assert [call[0] for call in game.calls()[:3]] == ["failed", "failed", "answered"]
    assert game.calls()[0][3] == "No answer within 180 seconds."


def test_an_unexpected_crash_in_a_connector_pauses_instead_of_losing_the_run(db):
    game = Game(db, *[KeyError("oops")] * 4)
    assert game.saved.status == "paused"
    assert "KeyError" in game.message()


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_usage_limit_pauses_and_resuming_gives_the_same_run(db, seed):
    whole = Game(db, weeks=6, seed=seed)
    # Let three decisions through, then hit the limit until it gives up.
    answers = [json.loads(call[2]) for call in whole.calls()]
    game = Game(db, *answers[:3], *[LIMIT] * 4, weeks=6, seed=seed)
    assert game.saved.status == "paused"
    assert game.waits == [10, 60, 300]
    assert "Usage limit reached." in game.message()
    assert game.saved.days_done == game.town.day > 0

    game.resume()
    assert game.saved.status == "finished"
    assert len(game.connector.messages) == len(answers) - 3  # nothing was asked twice
    assert game.town.ledger == whole.town.ledger
    assert game.town.decisions == whole.town.decisions
    assert SavedRun(db, game.saved.id).ledger == whole.town.ledger
    assert SavedRun(db, game.saved.id).decisions == whole.saved.decisions


def test_being_paused_again_and_again_changes_nothing(db):
    whole = Game(db, weeks=5)
    game = Game(db, *[LIMIT] * 4, weeks=5)
    pauses = 0
    while game.saved.status == "paused":
        pauses += 1
        assert pauses < 50
        # One answer gets through each time.
        answer = json.loads(whole.calls()[pauses - 1][2])
        game.resume(answer, *[LIMIT] * 4)
    assert pauses == len(whole.calls())
    assert SavedRun(db, game.saved.id).ledger == whole.town.ledger


def test_a_pause_between_the_two_tries_does_not_give_extra_tries(db):
    game = Game(db, "nonsense", *[LIMIT] * 4)
    assert game.saved.status == "paused"
    game.resume("still nonsense")
    assert "last try" in game.connector.messages[0]
    assert "not valid JSON" in game.decisions()[0][4]


def test_stopping_it_by_hand_pauses_and_the_cut_off_call_still_counts(db):
    game = Game(db, good_reply(), KeyboardInterrupt())
    assert game.saved.status == "paused"
    assert game.message() == "Stopped by hand."
    assert [call[0] for call in game.calls()] == ["answered", "started"]
    game.resume()
    assert game.saved.status == "finished"


def test_the_call_limit_pauses_and_can_be_raised(db):
    config = load_config()
    config["ai_calls"]["max_per_run"] = 3
    game = Game(db, good_reply(), TIMEOUT, config=config)
    assert game.saved.status == "paused"
    assert "limit of 3 AI calls" in game.message()
    assert len(game.calls()) == 3

    game.resume()  # still at the limit, so no call is made
    assert game.connector.messages == []
    assert len(game.calls()) == 3

    config["ai_calls"]["max_per_run"] = 120
    game.resume()
    assert game.saved.status == "finished"


def test_resuming_uses_the_saved_town_and_models_not_the_new_config(db):
    whole = Game(db)
    game = Game(db, *[LIMIT] * 4)
    game.config["start"]["cash"] = 1
    game.config["ai"]["fake"]["model"] = "another"
    game.resume()
    assert game.town.ledger == whole.town.ledger
    assert game.saved.config["ai"]["fake"]["model"] == "fake"


def test_a_run_that_no_longer_replays_the_same_is_refused_and_left_alone(db):
    game = Game(db, good_reply(), *[LIMIT] * 4)
    with db:
        db.execute("UPDATE ledger SET cents = cents + 1 WHERE rowid = 5")
    rows = db.execute("SELECT * FROM ledger").fetchall()
    with pytest.raises(StoreError, match="different result"):
        game.resume()
    assert db.execute("SELECT * FROM ledger").fetchall() == rows
    assert "different result" in game.message()


def test_a_finished_run_cannot_be_resumed(db):
    game = Game(db)
    with pytest.raises(StoreError, match="already finished"):
        game.resume()


def test_secrets_never_reach_the_database(db):
    token = "my-very-secret-token"
    other = "sk-ant-api03-abcdefghijklmnop"
    config = load_config()
    connector = fake_ai(
        TechnicalProblem(f"401 for {token}", raw=f"header {token} {other}"),
        good_reply(reasoning=f"I saw {token} and {other}"),
        ValueError(token),
        config=config,
    )
    connector.secrets = {"TOKEN": token}
    saved = start_run(db, 1, 4, ["fake"], config)
    play(saved, {"fake": connector}, sleep=lambda seconds: None)
    assert saved.status == "finished"
    everything = "\n".join(db.iterdump())
    assert "[hidden]" in everything
    assert token not in everything
    assert other not in everything


def test_the_ai_is_never_told_who_is_who(db):
    game = Game(db, weeks=8)
    text = "\n".join(game.connector.messages)
    for word in ["fake", "standard", "careful", "price-cutter", "seat", "style"]:
        assert word not in text


def test_only_one_run_at_a_time(tmp_path):
    with only_one_run(tmp_path / "x"):
        with pytest.raises(StoreError, match="already going"):
            with only_one_run(tmp_path / "x"):
                pass
    with only_one_run(tmp_path / "x"):
        pass


def test_a_database_from_another_version_is_left_alone(tmp_path):
    db = open_db(tmp_path / "old.db")
    db.execute("PRAGMA user_version = 1")
    db.close()
    with pytest.raises(StoreError, match="another version"):
        open_db(tmp_path / "old.db")
