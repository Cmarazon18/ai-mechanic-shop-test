"""A pretend AI. Free, instant, and it can be told to misbehave."""

import json

from shopsim.ai import base


class Connector(base.Connector):
    real = False

    def __init__(self, *args, script=()):
        """script says what to do on each call, in order: a reply (dictionary), raw text,
        an Answer, or an exception to raise. After that it gives sensible replies."""
        super().__init__(*args)
        self.script = list(script)
        self.messages = []

    def ask(self, briefing, message):
        self.messages.append(message)
        action = self.script.pop(0) if self.script else sensible_reply(message)
        if isinstance(action, BaseException):
            raise action
        if isinstance(action, base.Answer):
            return action
        text = action if isinstance(action, str) else json.dumps(action)
        return base.Answer(text, raw=text, model="fake", tool_version="fake 1", output_tokens=1)


def sensible_reply(message):
    """Charge a dollar more when busy, a dollar less when not."""
    report, _ = json.JSONDecoder().raw_decode(message)
    now = report["settings"]
    busy = (report["busy_percent"] or 75) > 80
    return {
        **now,
        "labor_rate": max(60, min(200, now["labor_rate"] + (1 if busy else -1))),
        "hire": 0,
        "reasoning": "Busy, so charge more." if busy else "Quiet, so charge less.",
        "note_to_self": f"Week {report['week']}: moved the rate by a dollar.",
    }
