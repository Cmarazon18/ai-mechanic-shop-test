import os

import pytest

import shopsim.cli
from shopsim.ai import fake
from shopsim.ai.base import TechnicalProblem
from shopsim.config import load_secrets


def command(*arguments):
    shopsim.cli.main([str(argument) for argument in arguments])


def test_run_and_check_with_the_fake_ai(capsys):
    command("run", "--ai", "fake", "--weeks", 2)
    shown = capsys.readouterr().out
    assert "AI calls used: " in shown
    assert "PAUSED" not in shown
    command("check-ai", "fake")
    assert "format and limits are fine" in capsys.readouterr().out


def test_a_run_without_ai_still_works(capsys):
    command("run", "--weeks", 2)
    assert "AI calls" not in capsys.readouterr().out


def test_a_paused_run_says_how_to_go_on(monkeypatch, capsys):
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    ask = fake.Connector.ask

    def limit_reached(self, briefing, message):
        raise TechnicalProblem("Usage limit reached.")

    monkeypatch.setattr(fake.Connector, "ask", limit_reached)
    with pytest.raises(SystemExit, match="(?s)PAUSED on day 1.*Usage limit.*resume --run 1"):
        command("run", "--ai", "fake", "--weeks", 2)
    monkeypatch.setattr(fake.Connector, "ask", ask)
    command("resume")
    assert "AI calls used: " in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no paused run"):
        command("resume")


def test_a_real_ai_is_never_started_without_a_yes(monkeypatch):
    monkeypatch.setattr("shopsim.ai.claude.Connector.check_ready", lambda self: None)
    monkeypatch.setattr(
        "shopsim.ai.claude.Connector.ask", lambda *args: pytest.fail("a call was made")
    )
    monkeypatch.setattr("sys.stdin", open(os.devnull))
    for arguments in (["run", "--ai", "claude"], ["check-ai", "claude"], ["check-ai"]):
        with pytest.raises(SystemExit, match="--yes"):
            command(*arguments)


def test_mistakes_get_a_plain_message():
    with pytest.raises(SystemExit, match="no .ai.gtp. in config.toml"):
        command("run", "--ai", "gtp")
    with pytest.raises(SystemExit, match="only have one shop"):
        command("run", "--ai", "fake", "fake")
    with pytest.raises(SystemExit, match="CLAUDE_CODE_OAUTH_TOKEN is missing"):
        command("run", "--ai", "claude")
    with pytest.raises(SystemExit, match="no run 99"):
        command("resume", "--run", 99)


def test_secrets_file(tmp_path):
    path = tmp_path / ".env"
    assert load_secrets(path) == {}
    path.write_text("# comment\nONE=1\nTWO = 'a=b' \nEMPTY=\nnonsense\n")
    path.chmod(0o644)
    with pytest.raises(PermissionError, match="chmod 600"):
        load_secrets(path)
    path.chmod(0o600)
    assert load_secrets(path) == {"ONE": "1", "TWO": "a=b"}
    assert "ONE" not in os.environ
