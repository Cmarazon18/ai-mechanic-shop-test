# Shop Sim

Four repair shops compete for the same drivers and mechanics in one small town. In the end three
will be run by Claude, GPT and Gemini, and one, Standard, by fixed rules. Most profit wins.

Right now the town works with scripted shops only. No AI is connected yet.

## Try it

Needs Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m shopsim run --seed 42
```

The same seed always gives the same run. Runs are saved in `data/shopsim.db`.

## The files

| File | What it does |
|---|---|
| `config.toml` | Every number that shapes the town |
| `shopsim/customers.py` | Creates the drivers from the seed, and how each one picks a shop |
| `shopsim/engine.py` | The clock, jobs, money and mechanics |
| `shopsim/decisions.py` | What an owner is told, and the checks on what it answers |
| `shopsim/shops.py` | Standard, the three test bots, and the "never changes" test plan |
| `shopsim/balance.py` | Plays hundreds of runs to check the town is fair |
| `shopsim/store.py` | Saves runs to SQLite |
| `shopsim/cli.py` | The commands |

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
