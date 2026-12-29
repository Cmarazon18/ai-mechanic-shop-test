import json
import sqlite3

from helpers import new_town

from shopsim.store import save_run


def test_a_saved_run_adds_up_in_sql(tmp_path):
    path = tmp_path / "test.db"
    town = new_town(1).run()
    assert save_run(town, path) == 1
    assert save_run(new_town(2).run(), path) == 2

    db = sqlite3.connect(path)
    wrong = db.execute(
        """SELECT shops.run_id, shops.seat FROM shops JOIN ledger USING (run_id, seat)
           GROUP BY shops.run_id, shops.seat
           HAVING cash_cents != start_cents + SUM(cents)"""
    ).fetchall()
    assert wrong == []
    assert db.execute("SELECT COUNT(*) FROM ledger WHERE run_id = 1").fetchone()[0] == len(
        town.ledger
    )
    saved = db.execute("SELECT config FROM runs WHERE id = 1").fetchone()[0]
    assert json.loads(saved) == town.config
    db.close()
