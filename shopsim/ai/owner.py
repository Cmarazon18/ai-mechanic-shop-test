"""Puts an AI in charge of a shop: one retry for a bad reply, patience for technical trouble."""

import json
import time

from shopsim.decisions import DecisionError, FailedDecision, check_decision

TRIES = 2


class PauseRun(Exception):
    """The run can't go on for now. Everything so far is saved, so it can be resumed."""


class AIOwner:
    def __init__(self, name, connector, briefing, config, log, sleep=None):
        """log is a store.SavedRun, which remembers every call."""
        self.name = name
        self.connector = connector
        self.briefing = briefing
        self.config = config
        self.log = log
        self.sleep = sleep or time.sleep  # tests pass in a pretend one
        self.number = 0  # which decision this is, counting from 1

    def decide(self, report):
        self.number += 1
        message = json.dumps(report, indent=2)
        for attempt in range(1, TRIES + 1):
            answer = self.get_answer(attempt, message)
            try:
                return self.read(answer, report)
            except DecisionError as error:
                problem = str(error)
                message = ask_again(report, answer.text, problem)
        raise FailedDecision(problem)

    def read(self, answer, report):
        if answer.problem:
            raise DecisionError(answer.problem)
        try:
            reply = json.loads(answer.text)
        except ValueError as error:
            raise DecisionError(f"The reply is not valid JSON: {error}") from None
        except RecursionError:
            raise DecisionError("The reply is not valid JSON: nested too deeply") from None
        check_decision(reply, report, self.config)
        return reply

    def get_answer(self, attempt, message):
        """Use the saved answer if this run already has one, so resuming never asks twice."""
        saved = self.log.find_answer(self.name, self.number, attempt, message)
        return saved or self.call(attempt, message)

    def call(self, attempt, message):
        rules = self.config["ai_calls"]
        for wait in [0, *rules["retry_waits"]]:
            if wait:
                self.sleep(wait)
            if self.log.count_calls() >= rules["max_per_run"]:
                raise PauseRun(
                    f"Reached the limit of {rules['max_per_run']} AI calls for one run. To go on, "
                    "raise max_per_run in config.toml and resume."
                )
            call = self.log.start_call(self.name, self.number, attempt, message)
            started = time.monotonic()
            try:
                answer = self.ask_connector(message)
            except Exception as error:
                # Whatever went wrong, it was not a decision, so never treat it as one.
                problem = self.describe(error)
                raw = self.connector.hide_secrets(getattr(error, "raw", ""))
                self.log.end_failed_call(call, problem, raw, time.monotonic() - started)
            else:
                self.log.end_call(call, answer, time.monotonic() - started)
                return answer
        raise PauseRun(f"{self.name}: {problem}")

    def ask_connector(self, message):
        answer = self.connector.ask(self.briefing, message)
        hide = self.connector.hide_secrets
        answer.text, answer.raw = hide(answer.text), hide(answer.raw)
        answer.problem = answer.problem and hide(answer.problem)
        return answer

    def describe(self, error):
        kind = "" if hasattr(error, "raw") else f"{type(error).__name__}: "
        return self.connector.hide_secrets(f"{kind}{error}")


def ask_again(report, last_reply, problem):
    """A fresh conversation, so it has to be shown the report and its reply again."""
    return (
        f"{json.dumps(report, indent=2)}\n\n"
        "You already answered this report, but your decision was not accepted.\n\n"
        f"Your reply was:\n{last_reply or '(nothing usable)'}\n\n"
        f"The problem: {problem}\n\n"
        "Send a corrected decision. This is your last try."
    )
