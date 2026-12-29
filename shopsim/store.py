"""Saves runs to SQLite.

A run is fully described by its seed, its config, its briefing and the AI's answers. Everything
else follows from those, so a paused run is resumed by playing it again from day 1 with the saved
answers. The saved ledger and decisions then prove that the replay matches the original.
"""

import json
import sqlite3
from pathlib import Path

from shopsim.ai.base import Answer
from shopsim.config import ROOT

DB_FILE = ROOT / "data" / "shopsim.db"
VERSION = 2

TABLES = """
CREATE TABLE runs (
    id INTEGER PRIMARY KEY, seed INTEGER, weeks INTEGER, config TEXT,
    started TEXT DEFAULT CURRENT_TIMESTAMP,
    lineup TEXT, briefing TEXT, days_done INTEGER DEFAULT 0,
    status TEXT DEFAULT 'running', message TEXT DEFAULT ''
);
CREATE TABLE shops (
    run_id INTEGER REFERENCES runs, seat INTEGER, name TEXT, style TEXT,
    start_cents INTEGER, cash_cents INTEGER, closed_on INTEGER,
    PRIMARY KEY (run_id, seat)
);
CREATE TABLE ledger (
    run_id INTEGER REFERENCES runs, day INTEGER, hour INTEGER, seat INTEGER,
    kind TEXT, cents INTEGER
);
CREATE TABLE decisions (
    run_id INTEGER REFERENCES runs, day INTEGER, seat INTEGER, report TEXT, reply TEXT,
    error TEXT
);
-- One row per call to an AI, written before the call starts.
-- outcome is 'started', 'answered' or 'failed'.
CREATE TABLE ai_calls (
    id INTEGER PRIMARY KEY, run_id INTEGER REFERENCES runs, owner TEXT,
    decision INTEGER, attempt INTEGER, started TEXT DEFAULT CURRENT_TIMESTAMP,
    message TEXT, outcome TEXT DEFAULT 'started', answer TEXT, problem TEXT, raw TEXT,
    model TEXT, tool_version TEXT, seconds REAL, input_tokens INTEGER, output_tokens INTEGER
);
CREATE INDEX ledger_by_run ON ledger (run_id, seat);
CREATE INDEX decisions_by_run ON decisions (run_id, day);
CREATE INDEX ai_calls_by_run ON ai_calls (run_id, owner, decision);
"""


class StoreError(Exception):
    """The saved data can't be used as asked. The message says why."""


def open_db(path=DB_FILE):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == VERSION:
        return db
    if db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]:
        db.close()
        raise StoreError(f"{path} was made by another version of Shop Sim. Move it elsewhere.")
    db.executescript(f"BEGIN; {TABLES} PRAGMA user_version = {VERSION}; COMMIT;")
    return db


def create_run(db, seed, weeks, config, lineup, briefing):
    with db:
        run_id = db.execute(
            "INSERT INTO runs (seed, weeks, config, lineup, briefing) VALUES (?, ?, ?, ?, ?)",
            (seed, weeks, json.dumps(config), json.dumps(lineup), briefing),
        ).lastrowid
    return SavedRun(db, run_id)


def latest_unfinished(db):
    row = db.execute("SELECT MAX(id) FROM runs WHERE status != 'finished'").fetchone()
    return row[0]


class SavedRun:
    """One run in the database."""

    def __init__(self, db, run_id):
        self.db = db
        self.id = run_id
        row = db.execute(
            "SELECT seed, weeks, config, lineup, briefing, status, days_done "
            "FROM runs WHERE id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise StoreError(f"There is no run {run_id}.")
        self.seed, self.weeks, config, lineup, self.briefing, self.status, self.days_done = row
        self.config, self.lineup = json.loads(config), json.loads(lineup)
        self.ledger = self.rows("SELECT day, hour, seat, kind, cents FROM ledger")
        self.decisions = self.rows("SELECT day, seat, report, reply, error FROM decisions")

    def rows(self, query):
        return self.db.execute(f"{query} WHERE run_id = ? ORDER BY rowid", (self.id,)).fetchall()

    # ---- progress ----

    def save_progress(self, town):
        """Add whatever is new since last time. All of it is saved, or none."""
        ledger = new_rows(self.ledger, town.ledger)
        decisions = new_rows(
            self.decisions,
            [
                (day, seat, json.dumps(report), json.dumps(reply), error)
                for day, seat, report, reply, error in town.decisions
            ],
        )
        if town.day <= self.days_done:
            return  # still replaying days that were saved before
        start = town.config["start"]["cash"] * 100
        with self.db as db:
            db.executemany(
                f"INSERT INTO ledger VALUES ({self.id}, ?, ?, ?, ?, ?)",
                ledger,
            )
            db.executemany(
                f"INSERT INTO decisions VALUES ({self.id}, ?, ?, ?, ?, ?)",
                decisions,
            )
            db.executemany(
                f"INSERT OR REPLACE INTO shops VALUES ({self.id}, ?, ?, ?, ?, ?, ?)",
                [(s.seat, s.name, s.style, start, s.cash, s.closed_on) for s in town.shops],
            )
            db.execute("UPDATE runs SET days_done = ? WHERE id = ?", (town.day, self.id))
        self.days_done = town.day
        self.ledger += ledger
        self.decisions += decisions

    def set_status(self, status, message=""):
        with self.db as db:
            db.execute(
                "UPDATE runs SET status = ?, message = ? WHERE id = ?", (status, message, self.id)
            )
        self.status = status

    # ---- AI calls ----

    def count_calls(self):
        """Every call that was started counts, even if it failed or was cut off."""
        query = "SELECT COUNT(*) FROM ai_calls WHERE run_id = ?"
        return self.db.execute(query, (self.id,)).fetchone()[0]

    def start_call(self, owner, decision, attempt, message):
        with self.db as db:
            return db.execute(
                "INSERT INTO ai_calls (run_id, owner, decision, attempt, message) "
                "VALUES (?, ?, ?, ?, ?)",
                (self.id, owner, decision, attempt, message),
            ).lastrowid

    def end_call(self, call_id, answer, seconds):
        with self.db as db:
            db.execute(
                "UPDATE ai_calls SET outcome = 'answered', answer = ?, problem = ?, raw = ?, "
                "model = ?, tool_version = ?, seconds = ?, input_tokens = ?, output_tokens = ? "
                "WHERE id = ?",
                (
                    answer.text, answer.problem, answer.raw, answer.model, answer.tool_version,
                    seconds, answer.input_tokens, answer.output_tokens, call_id,
                ),
            )  # fmt: skip

    def end_failed_call(self, call_id, problem, raw, seconds):
        with self.db as db:
            db.execute(
                "UPDATE ai_calls SET outcome = 'failed', problem = ?, raw = ?, seconds = ? "
                "WHERE id = ?",
                (problem, raw, seconds, call_id),
            )

    def find_answer(self, owner, decision, attempt, message):
        row = self.db.execute(
            "SELECT message, answer, raw, problem FROM ai_calls WHERE run_id = ? AND owner = ? "
            "AND decision = ? AND attempt = ? AND outcome = 'answered'",
            (self.id, owner, decision, attempt),
        ).fetchone()
        if row is None:
            return None
        if row[0] != message:
            raise StoreError(DIFFERENT)
        return Answer(text=row[1], raw=row[2], problem=row[3])


DIFFERENT = (
    "Replaying this run gives a different result than the first time, so it can't be resumed. "
    "The code has probably changed since it was started."
)


def new_rows(saved, played):
    """The part of played that isn't saved yet. The rest must match exactly."""
    overlap = min(len(saved), len(played))
    if saved[:overlap] != played[:overlap]:
        raise StoreError(DIFFERENT)
    return played[overlap:]
