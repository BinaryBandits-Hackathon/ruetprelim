"""Run against a deployed service: python tools/live_check.py https://your-url [nights at once]"""
import asyncio
import json
import logging
import random
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_service import Client, check  # noqa: E402


async def night_0(http):
    data = json.loads((Path(__file__).parent.parent / "tests/night_0.json").read_text(encoding="utf-8"))
    sid = f"LIVE-{random.random()}"
    items = {d["event"]["seq"]: d for d in data["deliveries"]}
    for d in items.values():
        d["event"]["session_id"] = sid
    c = Client(sid, http)

    async def go(seq):
        check(await c.send(items[seq]["event"]), items[seq])
    for seq in (1, 2):
        await go(seq)
    later = asyncio.create_task(go(4))
    await asyncio.sleep(0.08)
    await go(3)
    await later
    for seq in (5, 6, 7):
        await go(seq)


async def rush(new_client, k):
    # A pool per night: httpx gets slow, and sends events late, when hundreds share one pool.
    async with new_client() as http:
        return await rush_with(http, k)


async def rush_with(http, k):
    c = Client(f"LIVE-{k}-{random.random()}", http)
    await c.send(c.start(balance=20000))
    batch = [c.money(i, "BILL_PAY", amount=1000) for i in range(2, 33) if i != 9]   # 9 is lost
    batch += random.sample(batch, 4)
    random.shuffle(batch)

    async def timed(e):
        await asyncio.sleep(random.random() / 10)
        began = time.monotonic()
        status, body = await c.send(e)
        return e["seq"], status, body, time.monotonic() - began
    slowest = 0
    for seq, status, body, took in await asyncio.gather(*map(timed, batch)):
        place = seq - 1 - (seq > 9)
        assert status == 200 and body["balance_after"] == max(0, 20000 - 1000 * place), (seq, body)
        slowest = max(slowest, took)
    assert await c.send(c.money(9, "BILL_PAY")) == (409, {"error": "STALE_SEQ"})
    return slowest


async def main(url, nights=4):
    logging.getLogger("httpx").setLevel(logging.WARNING)

    def new_client():
        return httpx.AsyncClient(base_url=url.rstrip("/"), timeout=90)
    async with new_client() as http:
        health = await http.get("/health")
        assert (health.status_code, health.json()) == (200, {"status": "ok"})
        print("health ok")
        await night_0(http)
        print("Night 0: every graded field matches")
        slowest = await asyncio.gather(*(rush(new_client, k) for k in range(nights)))
        print(f"{nights} nights at once, rush of 34 each, one lost event: ok, slowest answer {max(slowest):.2f}s (limit 8s)")


asyncio.run(main(sys.argv[1], *map(int, sys.argv[2:3])))
