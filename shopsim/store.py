"""Saves runs to SQLite.

A run is fully described by its seed, its config and the decisions made, so
those are saved along with the ledger. That is enough to replay it exactly.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

DB_FILE = Path(__file__).parent.parent / "data" / "shopsim.db"

TABLES = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, seed INTEGER, weeks INTEGER, config TEXT,
    started TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS shops (
    run_id INTEGER REFERENCES runs, seat INTEGER, name TEXT, style TEXT,
    start_cents INTEGER, cash_cents INTEGER, closed_on INTEGER,
    PRIMARY KEY (run_id, seat)
);
CREATE TABLE IF NOT EXISTS ledger (
    run_id INTEGER REFERENCES runs, day INTEGER, hour INTEGER, seat INTEGER,
    kind TEXT, cents INTEGER
);
CREATE TABLE IF NOT EXISTS decisions (
    run_id INTEGER REFERENCES runs, day INTEGER, seat INTEGER, report TEXT, reply TEXT
);
CREATE INDEX IF NOT EXISTS ledger_by_run ON ledger (run_id, seat);
CREATE INDEX IF NOT EXISTS decisions_by_run ON decisions (run_id, day);
"""


def open_db(path=DB_FILE):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(TABLES)
    return db


def save_run(town, path=DB_FILE):
    """Save a finished run and return its number. All of it is saved, or none."""
    start = town.config["start"]["cash"] * 100
    with closing(open_db(path)) as db, db:
        run_id = db.execute(
            "INSERT INTO runs (seed, weeks, config) VALUES (?, ?, ?)",
            (town.seed, town.days // 7, json.dumps(town.config)),
        ).lastrowid
        db.executemany(
            "INSERT INTO shops VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(run_id, s.seat, s.name, s.style, start, s.cash, s.closed_on) for s in town.shops],
        )
        db.executemany(
            "INSERT INTO ledger VALUES (?, ?, ?, ?, ?, ?)",
            [(run_id, *entry) for entry in town.ledger],
        )
        db.executemany(
            "INSERT INTO decisions VALUES (?, ?, ?, ?, ?)",
            [
                (run_id, day, seat, json.dumps(report), json.dumps(reply))
                for day, seat, report, reply in town.decisions
            ],
        )
    return run_id
