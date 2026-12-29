# Shop Sim

`SPEC.md` is the source of truth. Build one stage at a time and stop after each one.
Never call a real AI model without asking first. Tests must never use one.

**Status:** stage 1 is done. The town numbers and the Standard and bot rules were approved and are
**locked** by `tests/test_locked.py`. Changing them needs the owner's approval. Stage 2 (one AI
shop) is built and tested with fakes. Its two real checks, `check-ai claude` and a 2-week run, still
need the owner's OK and have not been done.

**Models:** the owner chose the Claude model and medium effort now in `config.toml`. For GPT in
stage 3 the owner wants Astra 6.3 at medium effort. That is still to be confirmed: check the exact
model name, and that `codex exec` offers it on a ChatGPT plan, then ask the owner before using it.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt   # once
.venv/bin/python -m shopsim run --seed 42                                # one saved run
.venv/bin/python -m shopsim run --ai fake --weeks 4                      # with a pretend AI
.venv/bin/python -m shopsim resume                                       # go on after a pause
.venv/bin/python -m shopsim check-ai claude                              # REAL call: ask first
.venv/bin/python -m shopsim balance                                      # is the town fair?
.venv/bin/python -m pytest -q                                            # test
.venv/bin/ruff check . && .venv/bin/ruff format --check .                # lint
```

`balance` uses seeds 1001 to 1200. When tuning, pass `--first-seed 50001` or similar, so the
numbers in the README are always from seeds that were not tuned on.

## Decided where the spec was silent

- A comeback costs $45 per hour of the job and hurts the rating. It uses no bay time.
- "Rushing" means more than 6 cars waiting.
- Hiring without the cash is an invalid decision. The report shows cash, so the owner can check.
- A quitter who joins a rival costs that rival nothing up front and is not a "new hire".
  The last mechanic never quits.
- Each shop can lose at most one mechanic a week, on a day picked by the seed.
- Standard's busy weeks must be in a row, and the count starts again after it hires.
- Early wake-ups are noticed at the end of a day and handled the next morning. If that is a
  weekly check-in, the two are merged and the early one is not used up.
- Standard and the test bots are woken early too, like the AIs will be.

## How saving and resuming works

A run is its seed, config, briefing and AI answers. `resume` plays it again from day 1 and uses the
saved answers instead of asking. The saved ledger and decisions must match the replay exactly. So
any change to the engine, bots or report breaks runs that are paused at that moment. That is fine,
but say so.

## Claude connector: learned by testing claude 2.1.358 against a pretend server

- Leaving `ANTHROPIC_API_KEY` out of the environment is not enough. One saved in
  `~/.claude/settings.json` is still used and billed, even with `--safe-mode`.
  `--setting-sources ""` prevents it.
- By default it silently retries a wrongly shaped reply up to 5 times.
  `MAX_STRUCTURED_OUTPUT_RETRIES=1` stops that. For the same reason the schema has no limits in it.
- It can switch models by itself. Two settings turn that off, and the model used is checked.
- `is_error` is also true for refusals and wrong shapes. Those are bad replies, not technical trouble.
- The docs still say `--bare` will become the default for `-p`. Then the token would be ignored and
  runs would pause with a sign-in error. `tests/test_claude.py` would fail on that version first.
- Inside a Claude Code cloud session, `claude` finds that session's own sign-in. Never run it there
  without the made-up token and pretend server the tests use.

## To revisit if it causes trouble

- **"Percent of bay time used"** is really the percent of *mechanic* time used
  (`busy_percent` in the report). A shop with 2 mechanics and 4 bays could never pass 50% of
  bay time, so Standard's "over 90% busy" rule would never fire. The owner has seen this and
  chose to leave it for now. The AI briefing explains it.
- **Bankruptcy almost never happens in 12 weeks.** The owner is fine with that: the project is
  about who earns the most, not who survives.
- **Sensible fixed plans still beat the bots** about two times in three (see README). If all
  three AIs settle on the same plan in stage 3, the town needs another look.
