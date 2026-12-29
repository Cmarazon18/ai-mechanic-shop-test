# Shop Sim: spec for Claude Code

Build a simulation where three real AI models (Claude, GPT and Gemini) each run a mechanic shop in the same fictional town and compete for the same drivers and mechanics. A fourth shop, Standard, follows fixed rules with no AI. I watch it live in a browser, read why each AI did what it did, and can trigger events.

The winner is the shop with the most total profit at the end. The point is a fair comparison, so when "looks cool" and "is fair" conflict, pick fair and tell me.

## How to work with me

- Build in the five stages below. After each one, run its checks, show me the results, explain the main files in plain language, commit, and **stop until I say continue**.
- I'm learning Python. Prefer short, readable functions over clever ones, and comment on why, not what.
- If this spec is wrong, unclear or out of date, say so and suggest a fix instead of quietly working around it.
- Never report something as working unless you ran it. If you couldn't test it, say that.
- Ask before you push to a remote, install system packages, or start a run that calls real models.
- In stage 1, create a short `CLAUDE.md` that points here and lists the commands to run, test and lint.

## The reference file

`reference/demo.html` is a working demo of the look and controls. Open it in a browser and read its script before stage 5.

**Copy from it:** the street of shops, the bar showing who drivers are picking, clock controls, event buttons, the decision list with "what it was told" and "what it sent back", and the profit chart.

**Do not copy its engine.** It is a toy with known problems:
- Scripts make the decisions. No real AI is involved.
- Shops decide one after another, so later shops see earlier shops' new prices.
- Shops can go into debt forever.
- Its rules are lopsided. Over 100 test runs, one scripted style won 61% of the time at 12 weeks, and the 12-week leader was also the full-year winner in only 51 runs.

If the file is missing or is only a wrapper page with no simulation script inside, stop and tell me.

## Where it runs

- One unprivileged Debian LXC: 1 vCPU, 2 GB RAM, 8 GB disk. Project folder: `/opt/shopsim`.
- Python 3 in a venv, SQLite for storage, Flask for the web page. No Docker, Kubernetes, message queue or agent framework.
- The page is served on port 8080 on my local network only. Never expose it to the internet.

## Layout

```
SPEC.md  CLAUDE.md  README.md  config.toml  .env.example  .gitignore
reference/demo.html
prompts/shop_owner.md      the one briefing every AI gets
shopsim/
  engine.py                clock, jobs, money, mechanics
  customers.py             how a driver picks a shop (I may rewrite this myself)
  shops.py                 the Standard rules and the scripted test bots
  decisions.py             report format, reply format, validation
  store.py                 SQLite
  cli.py                   run, resume, balance, compare, check-ai
  web.py  static/          live page
  ai/base.py  ai/claude.py  ai/gpt.py  ai/gemini.py  ai/fake.py
tests/
```

Each AI gets one connector file with the same interface: report in, reply out. Adding another AI later should mean one new file and one config entry, with no engine changes.

## Rules of the town

**Code owns the facts.** An AI only sends decisions. It never reports its own cash, customers or results.

Put every number below in `config.toml`. They are starting points from the demo, not balanced values. Expect to change them in stage 1.

| Setting | Start value |
|---|---|
| Run length | 84 days (12 weeks) |
| Working day | 8 hourly steps, 7 days a week |
| Each shop starts with | $60,000 cash, 2 mechanics, 4 bays, 3.6 rating |
| Starting choices | $110/hr labor rate, $500/week ads, $28/hr mechanic pay |
| Drivers per hour, whole town | about 4.4 on average, varied by season and chance |
| Oil change | 50% of jobs, 1 hour, $26 parts profit |
| Brakes | 35% of jobs, 2 hours, $78 parts profit |
| Engine work | 15% of jobs, 6 hours, $235 parts profit |
| Shop cost per billed hour | $60 |
| Wages | pay x 8 hours x 1.15 per mechanic per day, busy or not |
| Overhead | $80 per day |
| Hiring | $9,000 each, and more comebacks from that mechanic for 45 days |

- **Income per job:** hours x (labor rate - shop cost per billed hour) + parts profit.
- **Drivers** choose using labor rate, rating, wait and ads, plus some randomness. They can also leave town if every option is bad. A full lot (9 waiting) turns cars away. Keep this in `customers.py` as one small, well-explained function so I can rewrite it.
- **Rating** moves slowly toward how recent customers were treated. Long waits and comebacks hurt it.
- **Comebacks** are repairs that come back at the shop's cost. Rushing, low pay and new hires make them more likely.
- **Mechanics** can quit when rivals pay more, and may join the rival with the best pay and an open bay.
- **Bankruptcy:** a shop with cash below zero at the end of a week closes. Its drivers go elsewhere, and its profit is locked where it was.
- **Money** is whole cents in a ledger table. A shop's cash must always equal starting cash plus its ledger entries. Hiring, wages, ads and comebacks all go through the ledger.

**Randomness must be repeatable and fair.** Every run has a seed. Create the stream of drivers (arrival time, job type, personal preferences) from the seed alone, so all shops' choices face the same town and no decision can change which drivers exist. Use separate random streams for drivers, quitting and comebacks.

## Decisions

Each AI shop decides once a week, starting on day 1. It is also woken early when:
- one of its mechanics quits
- its lot is full and it is turning cars away
- a rival cuts its rate by 10% or more

Allow at most one early wake-up per shop every 7 days.

**Everyone decides at the same moment.** Pause the clock, build every report from the same snapshot, call the AIs in parallel, wait for all of them, then apply all replies together. A fast model must gain nothing from being fast.

**The report** has: trigger, week, weeks left, cash, profit last week, percent of bay time used, cars waiting, cars turned away, rating, mechanics, current settings, rivals' labor rates and ratings, how last week's numbers compare with the week before, and its own last note.
Never include rivals' cash, profit, pay, notes or reasoning.

**Hide who is who.** Give each shop a neutral name, such as Northside Auto, assigned at random per run. The AIs see only those names. The live page shows me which model is behind each one.

**The reply:**

```json
{
  "labor_rate": 115,
  "ad_spend": 1200,
  "hire": 1,
  "mechanic_pay": 29,
  "job_priority": ["brakes", "oil", "engine"],
  "reasoning": "Two or three sentences on why.",
  "note_to_self": "One thing to remember next time."
}
```

Limits: labor rate $60 to $200 and at most 20% change per decision, ads $0 to $3,000 a week, hire -1 to 2 without going over 4 mechanics or under 1, pay $18 to $45, reasoning up to 600 characters, note up to 300. State these limits in the briefing.

**When something goes wrong:**
- **Invalid reply:** send it back once with the exact error. If it fails again, keep the shop's current settings and log it as a failed decision.
- **Timeout, network error, expired sign-in or usage limit:** this is a technical problem, not a business choice. Retry with growing waits, then save and pause the whole run with a clear message. `resume` continues from that point.

Save every report, raw reply, final decision, model name, tool version, time taken and token count when available.

## The briefing

Every AI gets the same text from `prompts/shop_owner.md`, with no wording tuned to a model. It says: you own one repair shop in a small town with three rivals, your goal is the most total profit by the end of the run, here is what things cost, here are your limits, here is what drivers broadly care about, and reply only in the required format. Don't reveal the exact formulas. Don't tell it which models are playing.

## Calling the three AIs

I want to use my Claude and ChatGPT subscriptions, plus a free Gemini API key. These tools change often, so **check `--help` and the current official docs before writing each connector**, and tell me if anything here is out of date.

**Claude:** `claude -p`, signed in to my Claude plan.
- On a machine with no browser, `claude setup-token` makes a token that goes in `CLAUDE_CODE_OAUTH_TOKEN`.
- Use `--tools ""` so it has no tools, block MCP tools too, and use `--system-prompt-file`, `--output-format json`, `--json-schema`, `--model` and `--no-session-persistence`.
- Do not use `--bare`, because it ignores subscription sign-in. The docs say it will become the default for `-p` later, so check for that.
- Check `is_error`, then read `structured_output`.
- Make sure `ANTHROPIC_API_KEY` is not set for this call, so it can't bill an API account.

**GPT:** `codex exec`, signed in with ChatGPT.
- Use `--output-schema`, `--ephemeral`, `--skip-git-repo-check`, the read-only sandbox and an explicit model.
- Read-only may still let it read files. Run it as a separate Linux user, from an empty folder, with no permission to read `/opt/shopsim`, the database or `.env`. Use a narrow sudoers rule that allows only that one command.
- Make sure no OpenAI API key is set for this call.

**Gemini:** Google's official Python SDK with `GEMINI_API_KEY`, using a Flash model on the free tier and structured output. Respect rate-limit responses. Don't use Gemini CLI, which no longer serves personal accounts.

**For all three:**
- Start a fresh conversation for every decision. The only memory is `note_to_self`.
- Put model names in config. Suggest a lighter model from each company so the matchup is roughly even, and let me confirm the choice.
- Never switch to a paid API or a different model by itself. If the planned one isn't available, pause.
- Cap real calls per run in config (start at 120) and pause at the cap.
- `check-ai` sends each AI one sample report and shows whether sign-in, format and limits work. For GPT, it also proves the separate user cannot read the database.

The command-line tools add some hidden instructions of their own, so this compares "model plus its tool", not pure models. Say so in the README.

## Secrets

- Keys and tokens live in `.env`, readable only by the service user. Commit `.env.example` with blank values.
- Add `.env`, the database, logs and the venv to `.gitignore` before the first commit.
- Never print, log or save a secret, including inside saved error messages.

## The live page

- **Live:** one town day takes about 10 seconds. **Fast:** no waiting. **Pause** works in both. The clock always stops while the AIs decide, and the page shows which ones are still thinking.
- Show what the demo shows, plus failed decisions, paused-run messages and closed shops.
- Any finished run can be replayed at any speed from saved data, with no AI calls.
- Event buttons: cold snap (more repairs for two weeks), gas price spike (fewer repairs for three weeks), poach a mechanic from the leader.
- **Pressing an event button marks that run as "interfered with"**, and it is left out of comparisons.
- Treat all AI text as untrusted. Display it as plain text, never as HTML.
- Must be usable at phone width.

## Stages

**1. The town, with no AI.** Engine, ledger, seeds, Standard, and three scripted test bots: careful, price-cutter and premium. Standard's plan is $110/hr, $500 ads, hire after four weeks over 90% busy if cash is above $60,000, and replace anyone who quits when it would drop below two mechanics.
Then run `balance`: 200 fast runs at 12 weeks and 200 at 52 weeks.
*Done when:* the same seed gives an identical run, every ledger adds up, no bot wins more than about half the runs at 12 weeks, every bot wins some, and Standard finishes above last in a reasonable share of runs. Show me the win table and what you changed. Lock the Standard rules and town numbers after I approve them.

**2. One AI shop.** Report, validation, pause and resume, the fake AI and the Claude connector. The other two AI seats use test bots.
*Done when:* tests using the fake AI cover bad JSON, out-of-range values, timeouts, usage limits and resuming mid-run. Then, with my OK, one real `check-ai` call and one 2-week run.

**3. All three AIs.** GPT and Gemini connectors, and parallel decisions.
*Done when:* `check-ai` passes for all three, a test proves all reports come from the same snapshot, a test proves no report contains a rival's private numbers, and, with my OK, a full 12-week run finishes.

**4. Fair comparison.** `compare --runs N` uses N seeds and rotates which model gets which seat. It reports average profit, spread, wins, bankruptcies and failed decisions per model.
*Done when:* it works with the fake AI, estimates how many real calls it will use before starting, and says plainly that fewer than 10 runs can't support a claim about which model is best.

**5. The live page.** As described above, plus a systemd service.
*Done when:* I can watch a live run, open any decision, trigger an event, replay a finished run, and see the service come back after a reboot without starting a run by itself.

Automated tests always use the fake AI. They must never use my subscriptions.

## Not in this version

Messages between shops, local models, more than three AIs, logins, and anything reachable from the internet. Keep the connector design open enough to add AIs later, but don't build for the rest.
