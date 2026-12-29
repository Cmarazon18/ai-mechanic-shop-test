"""What every AI connector has in common.

To add an AI, write shopsim/ai/<name>.py with a class called Connector (copy fake.py's shape) and
add an [ai.<name>] entry to config.toml. Nothing else needs to change.
"""

import re
from dataclasses import dataclass
from importlib import import_module


@dataclass
class Answer:
    """What one call to an AI came back with."""

    text: str  # the reply, as JSON text
    raw: str  # everything the tool sent back
    problem: str | None = None  # set when the AI answered, but not with a usable reply
    model: str = ""
    tool_version: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None


class TechnicalProblem(Exception):
    """The AI could not be reached or could not answer. Not the shop owner's fault."""

    def __init__(self, message, raw=""):
        super().__init__(message)
        self.raw = raw


class Connector:
    """Report in, reply out. Every call is a brand new conversation."""

    real = True  # does a call use a real AI?
    secret_names = ()  # what it needs from .env

    def __init__(self, settings, calls, schema, secrets):
        """settings is the [ai.<name>] part of the config, calls is [ai_calls]."""
        self.settings = settings
        self.timeout = calls["timeout_seconds"]
        self.schema = schema
        self.secrets = {name: secrets[name] for name in self.secret_names if name in secrets}

    def check_ready(self):
        """Raise TechnicalProblem if a call is sure to fail. Must not call the AI."""
        for name in self.secret_names:
            if name not in self.secrets:
                raise TechnicalProblem(f"{name} is missing from .env. See .env.example.")

    def ask(self, briefing, message):
        """Return an Answer, or raise TechnicalProblem."""
        raise NotImplementedError

    def hide_secrets(self, text):
        """Everything that is saved or shown goes through here first."""
        # An AI can send half of an emoji, which can't be saved as text.
        text = text.encode("utf-8", "replace").decode()
        for value in self.secrets.values():
            text = text.replace(value, "[hidden]")
        # Also anything that merely looks like a key, in case it came from somewhere else.
        return re.sub(r"sk-[\w-]{12,}", "[hidden]", text)


def make_connector(settings, calls, schema, secrets):
    module = import_module(f"shopsim.ai.{settings['connector']}")
    return module.Connector(settings, calls, schema, secrets)
