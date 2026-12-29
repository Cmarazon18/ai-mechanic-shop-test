# Shop Sim

Four repair shops compete for the same drivers and mechanics in one small town. In the end three
will be run by Claude, GPT and Gemini, and one, Standard, by fixed rules. Most profit wins.

Right now one shop can be run by Claude. The other two AI seats are filled by scripted test bots.

## Try it

Needs Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m shopsim run --seed 42
```

The same seed always gives the same town and the same luck. Runs are saved in `data/shopsim.db`.

To see an AI seat at work for free, use the pretend AI: `run --ai fake`.

## Connect Claude

This uses your Claude plan (Pro or higher), not a paid API account.

1. Install Claude Code: `curl -fsSL https://claude.ai/install.sh | bash`
2. Run `claude setup-token`, open the link it shows in any browser, and copy the token it prints.
   It lasts a year.
3. Run `cp .env.example .env && chmod 600 .env`, then paste the token into `.env`.
4. Check the model under `[ai.claude]` in `config.toml`.
5. Send one test report: `.venv/bin/python -m shopsim check-ai claude`
6. Play a short run: `.venv/bin/python -m shopsim run --ai claude --weeks 2`

Commands that use a real AI say how many calls to expect and ask for a yes first.

## When something goes wrong

- **A reply that breaks the rules** goes back once with the exact error. After a second bad reply the
  shop keeps its settings, and the run counts a failed decision.
- **A technical problem** (no network, sign-in expired, usage limit) is tried again after 10, 60 and
  300 seconds. Then the run pauses. Go on later with `.venv/bin/python -m shopsim resume`.
- **Stopping it yourself** with Ctrl+C, or losing power, is safe. `resume` works then too, and never
  asks an AI the same question twice.
- **At 120 calls** the run pauses. Raise `max_per_run` in `config.toml` to go on.

A paused run keeps the town, briefing and models it started with, even if you edit the files. It can
only be resumed by the same version of the code; if the replay doesn't match, it refuses.

## The files

| File | What it does |
|---|---|
| `config.toml` | Every number that shapes the town |
| `shopsim/customers.py` | Creates the drivers from the seed, and how each one picks a shop |
| `shopsim/engine.py` | The clock, jobs, money and mechanics |
| `prompts/shop_owner.md` | The briefing every AI gets. Numbers in `[[...]]` come from the config |
| `shopsim/decisions.py` | What an owner is told, and the checks on what it answers |
| `shopsim/ai/base.py` | What every AI connector has in common |
| `shopsim/ai/claude.py` | Talks to the `claude` program |
| `shopsim/ai/fake.py` | The pretend AI used by the tests |
| `shopsim/ai/owner.py` | Puts an AI in charge of a shop: second tries, waiting, pausing |
| `shopsim/runner.py` | Starts, plays, pauses and resumes a saved run |
| `shopsim/shops.py` | Standard, the three test bots, and the "never changes" test plan |
| `shopsim/balance.py` | Plays hundreds of runs to check the town is fair |
| `shopsim/store.py` | Saves runs to SQLite |
| `shopsim/cli.py` | The commands |

## What is really being compared

"Model plus its tool", not pure models. The `claude` program adds things of its own that we can't
turn off: a line saying it is a Claude agent, the model's name, today's date, the operating system,
and a few safety notes about downloaded files. It also decides how the reply is collected. We turn
off its tools, settings files, plugins, saved instructions and hidden retries.

## Is the town fair?

From `python -m shopsim balance`, 200 runs each, on seeds that were not used for tuning:

| Shop | Wins, 12 weeks | Last, 12 weeks | Average profit | Wins, 52 weeks |
|---|---|---|---|---|
| Standard | 34% | 16% | $31,892 | 50% |
| Premium | 32% | 22% | $30,863 | 16% |
| Price-cutter | 21% | 32% | $24,375 | 22% |
| Careful | 14% | 30% | $25,469 | 10% |

With 200 runs, each win rate could be off by about 7 points either way.

The command also tries 252 fixed plans against the bots, looking for one that always wins. The best
wins 68% of runs. The bots are simple, so a good plan should beat them, but it no longer wins every
time, and maxing everything out no longer works.
