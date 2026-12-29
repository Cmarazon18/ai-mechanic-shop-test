"""Makes sure no test can reach a real AI or the owner's own files."""

import os

import pytest

import shopsim.cli
from shopsim.runner import only_one_run
from shopsim.store import open_db

REAL_PATH = os.environ["PATH"]


@pytest.fixture(autouse=True)
def nothing_real(monkeypatch, tmp_path):
    home, tools = tmp_path / "home", tmp_path / "tools"
    home.mkdir()
    tools.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", str(tools))  # so `claude` can't be found
    monkeypatch.setattr(shopsim.cli, "load_secrets", dict)
    monkeypatch.setattr(shopsim.cli, "open_db", lambda: open_db(tmp_path / "test.db"))
    monkeypatch.setattr(shopsim.cli, "only_one_run", lambda: only_one_run(tmp_path / "lock"))


@pytest.fixture
def db(tmp_path):
    connection = open_db(tmp_path / "test.db")
    yield connection
    connection.close()
