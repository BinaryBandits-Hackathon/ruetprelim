"""HTTP layer: GET /health and POST /decide. Run with ONE worker (state is in memory)."""
import logging
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .night import Night
from .validation import ApiError, fingerprint, parse_body, validate

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("night_watch")
app = FastAPI(title="Night Watch", docs_url=None, redoc_url=None, openapi_url=None)

NIGHT_LIFETIME_S = 6 * 3600
nights = {}      # session_id -> Night
last_used = {}   # session_id -> time of its last event


def forget_old_nights(now):
    for sid in [s for s, t in last_used.items() if now - t > NIGHT_LIFETIME_S]:
        nights.pop(sid, None)
        last_used.pop(sid, None)


@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    try:
        body = parse_body(await request.body())
        event = validate(body)
        sid = event["session_id"]
        night = nights.get(sid)
        now = time.monotonic()
        if night is None:
            if event["type"] != "SESSION_START":
                raise ApiError(400, "UNKNOWN_SESSION")
            forget_old_nights(now)
            night = nights[sid] = Night(event)
        last_used[sid] = now
        return JSONResponse(await night.submit(event, fingerprint(event)))
    except ApiError as err:
        return JSONResponse({"error": err.code}, status_code=err.status)
    except Exception:
        # Should never happen; answer at once so that only this event is lost.
        log.exception("unexpected error")
        return JSONResponse({"error": "INTERNAL"}, status_code=500)
