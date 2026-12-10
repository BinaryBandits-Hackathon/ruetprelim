# Night Watch

Real-time fraud rule engine for the BYTE CITY AI Hackathon (RUET CSE Fest 2K27), Mission 01.
It exposes `GET /health` and `POST /decide`.

**Live:** https://binary-bandits-ruet-prelims.onrender.com ([health check](https://binary-bandits-ruet-prelims.onrender.com/health))

## Status

| Part | State |
|---|---|
| Validation and error codes | Done |
| Event order, gaps, duplicates, late events | Done |
| Ledger, holds, hourly capacity, freezes, verdicts | Done |
| Every fact and feature of the keyword table | Done |
| English rule reader | Done; see the latest fixes below |
| Deployment | Live on Render (Docker, Singapore, one instance) |

Checked on 10 December 2026:

- 1,449 automated tests pass.
- Night 0 matches on every graded field, on the live URL.
- 8 nights at once with about 30 requests each: slowest answer 3.65 s on the live URL (limit 8 s).
- A separate 76-check audit written from the two PDFs passes on the live URL.

Latest fixes:

- Reasons come only from the rules with the winning decision, and a duplicate may have another `received_at`
  (`tests/test_rulings.py`; see "Organizers' clarifications" below).
- In nested conditions every "either" gets its own "or": "either not either A or B or C" is (not (A or B)) or C.
- Phrases such as "the card's entry mode" or "the device's number of failed logins" are read again, not taken
  for something the keyword table lacks (`tests/test_rules_still_valid.py`).

Earlier fixes to the rule reader (`tests/test_rules_second_fact.py`):

- "... in the 10 minutes before this one, and this payment is 5000 Taka or more" keeps its second condition.
- "... and it happened 45 minutes ago or less" refers to the event named just before.
- A second comparison in a time-window phrase is never dropped silently.

## Run it

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # Linux/macOS: .venv/bin/python
.venv/Scripts/python -m uvicorn app.main:app --port 8000 --workers 1
```

Use **one worker and one instance**: the state of every night is kept in memory.
A `Dockerfile` is included; it listens on `$PORT` (default 8000).

## Test it

```
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python tools/live_check.py https://your-deployed-url
.venv/Scripts/python tools/check_rule.py "If the amount is 5000 Taka or more, hold it ..."
```

## Deployment

Render builds the `Dockerfile` from `main`; no environment variables are needed. The health check path is `/health`.
UptimeRobot calls `/health` every 5 minutes so that the free instance does not go to sleep.
A restart or redeploy clears the nights in memory, so never deploy while nights are being played.

## How it works

| File | Job |
|---|---|
| `app/main.py` | HTTP layer; finds the night an event belongs to |
| `app/validation.py` | Exact 400 errors; drops fields the contract does not list |
| `app/night.py` | Event order, gaps, duplicates, ledger, holds, freezes, verdicts |
| `app/rule_reader.py` | English rule -> all / any / not tree, outcome and stop flag |
| `app/leaf.py` | One English phrase -> one keyword, operator and value |
| `app/facts.py` | Every built-in fact and feature of the keyword table |
| `app/engine.py` | Operators with strict types, rule evaluation, combining matches |

- **No AI or network call at run time.** Rules are read by our own deterministic parser.
- **Order:** an event waits until all earlier ones are processed, or until the gap timeout.
  We wait 1 s longer than the timeout, counted from the latest arrival and capped at 4 s, so a slow event is not taken for a lost one.
- **Concurrency:** one event loop processes a night's events one at a time, without awaiting in between.
- **Undefined phrases** become missing facts, as Rule Language 1.6 item 5 requires.

### Organizers' clarifications

Given on Discord on 10 December 2026:

- **Several matched rules:** the strictest decision wins (DECLINE, then HOLD, then APPROVE). `reason_codes` holds
  only the reasons of matched rules with that decision; we list each once, in evaluation order.
  `matched_rules` still lists every matched rule. See `combine` in `app/engine.py`.
- **Duplicates:** the same event may come again with another `received_at`; it gets the first answer again.
  See `fingerprint` in `app/validation.py`. Fields the contract does not list are ignored here too.

## Tech stack and credits

Python 3.12, [FastAPI](https://fastapi.tiangolo.com) and [Uvicorn](https://www.uvicorn.org).
Tests use [pytest](https://pytest.org) and [HTTPX](https://www.python-httpx.org).

## AI tools used

Claude Code (Anthropic) was used as a coding assistant to write the code and the tests.
