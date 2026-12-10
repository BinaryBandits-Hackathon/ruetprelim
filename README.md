# Night Watch

Real-time fraud rule engine for the BYTE CITY AI Hackathon (RUET CSE Fest 2K27), Mission 01.
It exposes `GET /health` and `POST /decide`.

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
  The timeout counts from the latest arrival, capped at 3 s.
- **Concurrency:** one event loop processes a night's events one at a time, without awaiting in between.
- **Undefined phrases** become missing facts, as Rule Language 1.6 item 5 requires.

### Our reading of an open point

The documents do not say how several matching rules combine. We use the strictest decision
(DECLINE, HOLD, APPROVE) and list each matched rule's reason once, in evaluation order.
This lives in one function: `combine` in `app/engine.py`.

## Tech stack and credits

Python 3.12, [FastAPI](https://fastapi.tiangolo.com) and [Uvicorn](https://www.uvicorn.org).
Tests use [pytest](https://pytest.org) and [HTTPX](https://www.python-httpx.org).

## AI tools used

Claude Code (Anthropic) was used as a coding assistant to write the code and the tests.
