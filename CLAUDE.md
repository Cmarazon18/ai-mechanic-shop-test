# Shop Sim

`SPEC.md` is the source of truth. Build one stage at a time and stop after each one.
Never call a real AI model without asking first. Tests must never use one.

**Status:** stage 1 is done. The town numbers and the Standard and bot rules were approved and are
**locked** by `tests/test_locked.py`. Changing them needs the owner's approval.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt   # once
.venv/bin/python -m shopsim run --seed 42                                # one saved run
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

## To revisit if it causes trouble

- **"Percent of bay time used"** is really the percent of *mechanic* time used
  (`busy_percent` in the report). A shop with 2 mechanics and 4 bays could never pass 50% of
  bay time, so Standard's "over 90% busy" rule would never fire. The owner has seen this and
  chose to leave it for now. Say it clearly in the AI briefing in stage 2.
- **Bankruptcy almost never happens in 12 weeks.** The owner is fine with that: the project is
  about who earns the most, not who survives.
- **Sensible fixed plans still beat the bots** about two times in three (see README). If all
  three AIs settle on the same plan in stage 3, the town needs another look.
