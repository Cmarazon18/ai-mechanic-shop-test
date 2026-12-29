"""The Claude connector. No real AI: either a stand-in program, or the real `claude` program
with a made-up token, an empty home folder, and a pretend server on this computer."""

import json
import os
import shutil
import sys
import time

import pytest
from conftest import REAL_PATH
from fake_claude_server import FakeServer
from helpers import good_reply

from shopsim.ai import claude
from shopsim.ai.base import TechnicalProblem
from shopsim.config import load_config
from shopsim.decisions import reply_schema

TOKEN = "made-up-token-for-tests"


def make_claude(secrets=None, **calls):
    config = load_config()
    secrets = {"CLAUDE_CODE_OAUTH_TOKEN": TOKEN} if secrets is None else secrets
    settings = config["ai_calls"] | calls
    return claude.Connector(config["ai"]["claude"], settings, reply_schema(config), secrets)


def good_result(**changes):
    result = {
        "is_error": False,
        "subtype": "success",
        "stop_reason": "tool_use",
        "structured_output": good_reply(),
        "modelUsage": {load_config()["ai"]["claude"]["model"]: {}},
        "usage": {"input_tokens": 100, "cache_read_input_tokens": 20, "output_tokens": 7},
    }
    return {**result, **changes}


@pytest.fixture
def stand_in(tmp_path):
    """Installs a pretend `claude` program made of the given Python lines."""

    def install(lines):
        program = tmp_path / "tools" / "claude"
        start = f"#!{sys.executable}\nimport json, os, sys, time, subprocess\n"
        version = "if '--version' in sys.argv: print('9.9.9 (Claude Code)'); sys.exit()\n"
        program.write_text(start + version + lines)
        program.chmod(0o755)

    return install


# ---- with the stand-in program ----


def test_a_good_answer_is_read(stand_in):
    stand_in(f"print({json.dumps(good_result())!r})")
    answer = make_claude().ask("briefing", "report")
    assert json.loads(answer.text) == good_reply()
    assert answer.problem is None
    assert (answer.input_tokens, answer.output_tokens) == (120, 7)
    assert answer.tool_version == "9.9.9 (Claude Code)"


def test_what_the_tool_is_given(stand_in, tmp_path, monkeypatch):
    seen_file = tmp_path / "seen.json"
    stand_in(
        "briefing = open(sys.argv[sys.argv.index('--system-prompt-file') + 1]).read()\n"
        "seen = {'environment': dict(os.environ), 'folder': os.getcwd(), 'files': os.listdir(),"
        " 'message': sys.stdin.read(), 'briefing': briefing, 'arguments': sys.argv}\n"
        f"json.dump(seen, open({str(seen_file)!r}, 'w'))\n"
        f"print({json.dumps(good_result())!r})"
    )
    for name in ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                 "CLAUDE_CODE_USE_BEDROCK", "OPENAI_API_KEY"]:  # fmt: skip
        monkeypatch.setenv(name, "must not be passed on")
    make_claude().ask("the briefing é", "the report é")
    seen = json.loads(seen_file.read_text())

    assert "must not be passed on" not in seen["environment"].values()
    assert seen["environment"]["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN
    assert TOKEN not in seen["arguments"]
    assert (seen["briefing"], seen["message"]) == ("the briefing é", "the report é")
    assert seen["files"] == []
    assert "shop" not in seen["folder"].lower()
    assert not os.path.exists(seen["folder"])  # tidied up afterwards
    assert "--bare" not in seen["arguments"]
    tools = seen["arguments"].index("--tools")
    assert seen["arguments"][tools + 1] == ""


@pytest.mark.parametrize(
    ("changes", "complaint"),
    [
        ({"api_error_status": 401, "result": "expired"}, "setup-token"),
        ({"api_error_status": 429, "result": "resets 5pm"}, "Usage limit reached.*resets 5pm"),
        ({"api_error_status": 404, "result": "no model"}, "not available"),
        ({"api_error_status": None, "result": "Connection refused"}, "Connection refused"),
        ({"result": None}, "no details"),
    ],
)
def test_failures_are_technical_problems(stand_in, changes, complaint):
    result = good_result(is_error=True, structured_output=None, modelUsage={}, **changes)
    stand_in(f"print({json.dumps(result)!r}); sys.exit(1)")
    with pytest.raises(TechnicalProblem, match=complaint):
        make_claude().ask("", "")


def test_another_model_is_never_accepted(stand_in):
    stand_in(f"print({json.dumps(good_result(modelUsage={'claude-other': {}}))!r})")
    with pytest.raises(TechnicalProblem, match="claude-other"):
        make_claude().ask("", "")


@pytest.mark.parametrize(
    "result",
    [
        good_result(is_error=True, structured_output=None, stop_reason="refusal"),
        good_result(
            is_error=True,
            structured_output=None,
            subtype="error_max_structured_output_retries",
            errors=["labor_rate: must be integer"],
        ),
    ],
)
def test_refusing_or_a_wrong_shape_is_a_bad_reply_not_a_technical_problem(stand_in, result):
    stand_in(f"print({json.dumps(result)!r}); sys.exit(1)")
    assert make_claude().ask("", "").problem


@pytest.mark.parametrize("output", ["", "Segmentation fault", "[]", "null", "{}"])
def test_garbage_from_the_tool_is_a_technical_problem(stand_in, output):
    stand_in(f"print({output!r}); print('it broke', file=sys.stderr); sys.exit(3)")
    with pytest.raises(TechnicalProblem, match="code 3 and said: it broke"):
        make_claude().ask("", "")


def test_a_timeout_stops_the_tool_and_everything_it_started(stand_in, tmp_path):
    pid_file = tmp_path / "pid"
    stand_in(
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(60)"
    )
    started = time.monotonic()
    with pytest.raises(TechnicalProblem, match="No answer within 1 seconds"):
        make_claude(timeout_seconds=1).ask("", "")
    assert time.monotonic() - started < 10
    assert is_gone(int(pid_file.read_text()))


def is_gone(pid):
    for _ in range(50):
        try:
            state = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0]
        except (FileNotFoundError, ProcessLookupError):
            return True
        if state == "Z":  # stopped, just not cleared away yet
            return True
        time.sleep(0.1)
    return False


def test_missing_token_or_program_is_noticed_before_a_run():
    with pytest.raises(TechnicalProblem, match="CLAUDE_CODE_OAUTH_TOKEN is missing"):
        make_claude(secrets={}).check_ready()
    with pytest.raises(TechnicalProblem, match="not installed"):
        make_claude().check_ready()


# ---- with the real program and a pretend server ----

needs_claude = pytest.mark.skipif(
    not shutil.which("claude", path=REAL_PATH), reason="the claude program is not installed"
)


@pytest.fixture
def ask_real_program(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", REAL_PATH)
    # An API key and instructions left in Claude's own settings must not be used.
    settings = tmp_path / "home" / ".claude"
    settings.mkdir()
    key = {"env": {"ANTHROPIC_API_KEY": "sk-ant-this-would-cost-money"}}
    (settings / "settings.json").write_text(json.dumps(key))
    (settings / "CLAUDE.md").write_text("LEFTOVER INSTRUCTIONS")

    def ask(answer):
        with FakeServer(answer) as server:
            connector = make_claude(timeout_seconds=60)
            connector.extra_environment = {"ANTHROPIC_BASE_URL": server.url}
            try:
                return connector.ask("THE BRIEFING", "THE REPORT"), server.requests
            except TechnicalProblem as problem:
                return problem, server.requests

    return ask


@needs_claude
def test_real_program_good_answer(ask_real_program):
    answer, requests = ask_real_program(good_reply())
    assert json.loads(answer.text) == good_reply()
    assert (answer.input_tokens, answer.output_tokens) == (1200, 90)
    assert len(requests) == 1
    headers, body = requests[0]
    assert headers["authorization"] == f"Bearer {TOKEN}"
    assert "x-api-key" not in headers
    assert body["model"] == load_config()["ai"]["claude"]["model"]
    sent = json.dumps(body)
    assert "THE BRIEFING" in sent and "THE REPORT" in sent
    assert "LEFTOVER" not in sent
    assert "shopsim" not in sent.lower()
    tools = {tool["name"] for tool in body.get("tools", [])}
    assert not tools & {"Bash", "Read", "Edit", "Write", "WebSearch", "WebFetch"}


@needs_claude
def test_real_program_wrong_shape_gets_no_hidden_extra_tries(ask_real_program):
    answer, requests = ask_real_program({"labor_rate": "lots"})
    assert "must be integer" in answer.problem
    assert len(requests) == 1


@needs_claude
@pytest.mark.parametrize(
    ("status", "complaint"), [(401, "Sign-in failed"), (429, "Usage limit"), (529, "Overloaded")]
)
def test_real_program_errors(ask_real_program, status, complaint):
    problem, _ = ask_real_program(status)
    assert isinstance(problem, TechnicalProblem)
    assert complaint in str(problem)
    assert TOKEN not in problem.raw
