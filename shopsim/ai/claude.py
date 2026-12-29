"""Claude, through the `claude` command line tool, signed in to a Claude plan."""

import json
import os
import signal
import subprocess
import tempfile
from pathlib import Path

from shopsim.ai import base

# The only settings passed on from this computer. Leaving everything else out keeps an
# ANTHROPIC_API_KEY, or a cloud account, from being billed by accident.
PASS_ON = (
    "PATH", "HOME", "LANG",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE",
)  # fmt: skip

ALWAYS_SET = {
    # No quiet retries inside the tool: our own retries are the same for every AI,
    # and they are counted.
    "CLAUDE_CODE_MAX_RETRIES": "0",
    "MAX_STRUCTURED_OUTPUT_RETRIES": "1",
    # Never switch to another model.
    "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK": "1",
    "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1",
    # No updates or telemetry in the middle of a run.
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_AUTOUPDATER": "1",
}


class Connector(base.Connector):
    secret_names = ("CLAUDE_CODE_OAUTH_TOKEN",)
    extra_environment = {}  # tests use this to point the tool at a pretend server
    version = None

    def check_ready(self):
        super().check_ready()
        self.version = self.version or self.run(["--version"], "", None).stdout.strip()

    def ask(self, briefing, message):
        self.check_ready()
        # An empty folder with a random name, so the tool finds no project files to read and
        # the folder's name gives nothing away.
        with tempfile.TemporaryDirectory() as briefing_folder:
            briefing_file = Path(briefing_folder) / "briefing.md"
            briefing_file.write_text(briefing, encoding="utf-8")
            with tempfile.TemporaryDirectory() as empty_folder:
                done = self.run(self.arguments(briefing_file), message, empty_folder)
        return self.read(done)

    def arguments(self, briefing_file):
        return [
            "-p",
            "--model", self.settings["model"],
            "--effort", self.settings["effort"],
            "--system-prompt-file", str(briefing_file),
            "--output-format", "json",
            "--json-schema", json.dumps(self.schema),
            "--tools", "",
            "--strict-mcp-config",  # no MCP tools
            "--disable-slash-commands",
            "--no-session-persistence",
            # Ignore the settings files on this computer. An API key saved in one of them
            # would be used, and billed, ahead of the subscription.
            "--setting-sources", "",
            "--safe-mode",  # no CLAUDE.md files, hooks or plugins
        ]  # fmt: skip

    def run(self, arguments, message, folder):
        passed_on = {name: os.environ[name] for name in PASS_ON if name in os.environ}
        environment = {**passed_on, **ALWAYS_SET, **self.secrets, **self.extra_environment}
        try:
            process = subprocess.Popen(
                ["claude", *arguments],
                cwd=folder,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,  # so a timeout can stop it and anything it started
            )
        except FileNotFoundError:
            raise base.TechnicalProblem("The `claude` command is not installed.") from None
        try:
            out, errors = process.communicate(message, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise base.TechnicalProblem(f"No answer within {self.timeout} seconds.") from None
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
        return subprocess.CompletedProcess(arguments, process.returncode, out, errors)

    def read(self, done):
        raw = done.stdout
        try:
            result = json.loads(raw)
            failed = result["is_error"]
        except (ValueError, KeyError, TypeError):
            seen = (done.stderr or raw).strip()[:500] or "nothing"
            message = f"The claude tool stopped with code {done.returncode} and said: {seen}"
            raise base.TechnicalProblem(message, raw + done.stderr) from None

        problem = unusable_reply(result)
        if failed and not problem:
            raise base.TechnicalProblem(explain(result), raw)
        self.check_model(result, raw)

        usage = result.get("usage") or {}
        reply = result.get("structured_output")
        return base.Answer(
            text=json.dumps(reply) if reply is not None else (result.get("result") or ""),
            raw=raw,
            problem=problem,
            model=self.settings["model"],
            tool_version=self.version,
            input_tokens=sum(
                usage.get(name) or 0
                for name in (
                    "input_tokens",
                    "cache_creation_input_tokens",
                    "cache_read_input_tokens",
                )
            ),
            output_tokens=usage.get("output_tokens"),
        )

    def check_model(self, result, raw):
        used = sorted(result.get("modelUsage") or {})
        if used != [self.settings["model"]]:
            message = f"Asked for {self.settings['model']} but the tool used {used or 'none'}."
            raise base.TechnicalProblem(message, raw)


def unusable_reply(result):
    """Claude did answer, but not with a decision. That's its own mistake, so it isn't a
    technical problem: it gets the same single second try as any other bad reply."""
    if result.get("subtype") == "error_max_structured_output_retries":
        return " ".join(result.get("errors") or ["The reply did not fit the required format."])
    if result.get("stop_reason") == "refusal":
        return "The model refused to answer."
    return None


def explain(result):
    said = result.get("result") or " ".join(result.get("errors") or []) or "no details"
    advice = {
        401: "Sign-in failed. Run `claude setup-token` and put the new token in .env.",
        403: "Sign-in failed. Run `claude setup-token` and put the new token in .env.",
        404: "The model in config.toml is not available to this account.",
        429: "Usage limit reached. Resume once it has reset.",
    }.get(result.get("api_error_status"), "The call failed.")
    return f"{advice} Claude said: {said}"
