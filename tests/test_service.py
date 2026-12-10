"""Mini grader: plays nights over HTTP-shaped requests, with messy delivery."""
import asyncio
import copy
import json
import random
import time

import httpx
import pytest

from app.main import app

H = "2026-12-10T"
CUST = {"segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
        "home_geo": "Rajshahi", "account_age_days": 1460, "last_active_days": 1}
NO_RULES = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}


def rules(*texts, default="APPROVE"):
    return {"version": "v", "default": {"decision": default, "reason": "NONE"},
            "rules": [{"id": f"R-{i}", "priority": i, "enabled": True, "text": t} for i, t in enumerate(texts, 1)]}


class Client:
    def __init__(self, sid, http):
        self.sid, self.http = sid, http

    async def raw(self, content):
        r = await self.http.post("/decide", content=content)
        return r.status_code, r.json()

    async def send(self, event):
        return await self.raw(json.dumps(event).encode())

    def ev(self, seq, kind, minute=None, **fields):
        minute = seq if minute is None else minute
        ts = f"{H}{20 + minute // 60:02d}:{minute % 60:02d}:00+06:00"
        return {"session_id": self.sid, "seq": seq, "type": kind, "ts": ts, "received_at": ts, **fields}

    def start(self, ruleset=NO_RULES, capacity=5, balance=100000, n=3):
        return self.ev(1, "SESSION_START", config={
            "night_start": H + "20:00:00+06:00", "night_end": H + "23:59:00+06:00",
            "hold_capacity_per_hour": capacity, "gap_timeout_ms": 1500, "rules": ruleset,
            "accounts": [{"account_id": f"A-{i}", "customer_id": f"C-{i}", "balance": balance} for i in range(1, n + 1)]})

    def money(self, seq, kind, who=1, amount=1000, minute=None, **extra):
        base = {"customer": {"id": f"C-{who}", **CUST}, "account_id": f"A-{who}", "amount": amount}
        base.update({"TRANSFER": {"rail": "NPSB", "device_id": "D-1", "geo": "Dhaka", "counterparty": {
                        "account_id": "X-1", "bank": "B", "name": "N", "first_seen": None}},
                     "BILL_PAY": {"biller_category": "GAS"}, "SALARY_CREDIT": {"source": "S"},
                     "CARD_TXN": {"card_id": "K-1", "merchant": {"id": "M", "category": "GROCERY", "country": "BD"},
                                  "entry_mode": "POS"},
                     "MFS_CASHOUT": {"agent_id": "AG", "geo": "Dhaka"}}[kind])
        base.update(extra)
        return self.ev(seq, kind, minute, **base)


def night(test):
    """Runs an async test with a fresh client."""
    def run():
        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=20) as http:
                await test(Client(f"S-{test.__name__}-{random.random()}", http))
        asyncio.run(go())
    run.__name__ = test.__name__
    return run


def internal(to):
    return {"rail": "INTERNAL", "counterparty": {"account_id": to, "bank": "BCB", "name": "n", "first_seen": None}}


def check(got, want):
    assert got[0] == want["status"]
    for field in ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"):
        assert got[1].get(field) == want["body"].get(field), field


@night
async def test_night_0_in_wave_order(c):
    with open("tests/night_0.json", encoding="utf-8") as f:
        data = json.load(f)
    items = {d["event"]["seq"]: d for d in data["deliveries"]}
    for d in items.values():
        d["event"]["session_id"] = c.sid
    for seq in (1, 2):
        check(await c.send(items[seq]["event"]), items[seq])
    four = asyncio.create_task(c.send(items[4]["event"]))
    await asyncio.sleep(0.05)
    assert not four.done()
    check(await c.send(items[3]["event"]), items[3])
    check(await four, items[4])
    for seq in (5, 6, 7):
        check(await c.send(items[seq]["event"]), items[seq])


@night
async def test_rush_never_overspends(c):
    await c.send(c.start(balance=10000))
    batch = [c.money(i, "BILL_PAY", amount=1000) for i in range(2, 32)]
    random.shuffle(batch)
    answers = dict(zip([e["seq"] for e in batch], await asyncio.gather(*map(c.send, batch))))
    for seq in range(2, 32):
        body = answers[seq][1]
        if seq <= 11:
            assert (body["decision"], body["balance_after"]) == ("APPROVE", 10000 - 1000 * (seq - 1))
        else:
            assert (body["reason_codes"], body["balance_after"]) == (["INSUFFICIENT_FUNDS"], 0)


@night
async def test_gap_duplicate_stale_mismatch(c):
    await c.send(c.start())
    began = time.monotonic()
    late, dup = await asyncio.gather(c.send(c.money(3, "BILL_PAY")), c.send(c.money(3, "BILL_PAY")))
    assert 2.4 < time.monotonic() - began < 3.2
    assert late == dup and late[1]["balance_after"] == 99000
    assert await c.send(c.money(2, "BILL_PAY")) == (409, {"error": "STALE_SEQ"})
    assert await c.send(c.money(3, "BILL_PAY", amount=5)) == (409, {"error": "PAYLOAD_MISMATCH"})
    assert await c.send(c.ev(4, "RULES_UPDATE", rules=rules(
        "If the amount is 1 Taka or more, decline it as mule activity, and don't check any further rules."))) == (200, {
            "decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []})
    reordered = dict(reversed(list(c.money(3, "BILL_PAY").items())))
    assert await c.send(reordered) == late
    assert (await c.send(c.money(5, "BILL_PAY")))[1]["decision"] == "DECLINE"


@night
async def test_several_gaps_answer_well_inside_8_seconds(c):
    await c.send(c.start())
    began = time.monotonic()
    await asyncio.gather(*(c.send(c.money(s, "BILL_PAY")) for s in (3, 5, 7, 9, 11, 13)))
    assert time.monotonic() - began < 3.5


@night
async def test_an_event_two_seconds_late_is_not_given_up(c):
    await c.send(c.start())

    async def late():
        await asyncio.sleep(2)
        return await c.send(c.money(2, "BILL_PAY"))
    third, second = await asyncio.gather(c.send(c.money(3, "BILL_PAY")), late())
    assert (second[1]["balance_after"], third[1]["balance_after"]) == (99000, 98000)


@night
async def test_invalid_event_does_not_take_its_turn(c):
    await c.send(c.start())
    bad = c.money(2, "BILL_PAY", amount=-5)
    assert await c.send(bad) == (400, {"error": "INVALID_FIELD"})
    assert (await c.send(c.money(2, "BILL_PAY")))[1]["balance_after"] == 99000


@night
async def test_validation(c):
    assert await c.send(c.money(2, "BILL_PAY")) == (400, {"error": "UNKNOWN_SESSION"})
    await c.send(c.start())
    good = c.money(2, "TRANSFER")

    def but(*keys, value=None, drop=False):
        e = copy.deepcopy(good)
        target = e
        for k in keys[:-1]:
            target = target[k]
        if drop:
            del target[keys[-1]]
        else:
            target[keys[-1]] = value
        return e
    M, I, A = "MISSING_FIELD", "INVALID_FIELD", "UNKNOWN_ACCOUNT"
    cases = [(but("amount", drop=True), M), (but("amount", value=None), M), (but("amount", value="5"), I),
             (but("amount", value=1.5), I), (but("amount", value=0), I), (but("amount", value=True), I),
             (but("rail", value="SWIFT"), I), (but("ts", value="2026-12-10 22:00:00"), I),
             (but("ts", value="2026-13-10T22:00:00+06:00"), I), (but("seq", value="2"), I), (but("seq", drop=True), M),
             (but("counterparty", "first_seen", drop=True), M), (but("counterparty", "first_seen", value="soon"), I),
             (but("customer", "segment", value="VIP"), I), (but("customer", "home_geo", drop=True), M),
             (but("customer", value=[]), I), (but("memo", value=7), I), (but("type", value="LOAN"), "UNKNOWN_TYPE"),
             (but("type", drop=True), M), (but("account_id", value="A-99"), A), (but("session_id", drop=True), M),
             ({**good, **internal("A-99")}, A), ({**good, **internal("X-1")}, A)]
    for event, code in cases:
        assert await c.send(event) == (400, {"error": code}), event
    for raw in (b"{", b"[]", b"3", b"", b"\xff", b'{"a":NaN}'):
        assert await c.raw(raw) == (400, {"error": "MALFORMED_JSON"})
    assert (await c.send({**good, "memo": None, "surprise": {"x": 1}}))[0] == 200


HOLD_ALL = "Hold it for the analysts as mule activity if the amount is 1 Taka or more, and keep checking the rest."


@night
async def test_holds_verdicts_internal_and_capacity(c):
    await c.send(c.start(rules(HOLD_ALL), capacity=2))
    a = (await c.send(c.money(2, "TRANSFER", amount=10000, **internal("A-2"))))[1]
    assert (a["decision"], a["balance_after"]) == ("HOLD", 90000)
    b = (await c.send(c.money(3, "TRANSFER", amount=10000)))[1]
    assert (b["decision"], b["balance_after"]) == ("HOLD", 80000)
    full = (await c.send(c.money(4, "BILL_PAY", amount=10000)))[1]
    assert (full["decision"], full["reason_codes"], full["matched_rules"], full["balance_after"]) == (
        "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-1"], 70000)
    await c.send(c.ev(5, "ANALYST_VERDICT", ref_seq=2, verdict="LEGIT"))
    await c.send(c.ev(6, "ANALYST_VERDICT", ref_seq=3, verdict="FRAUD"))
    await c.send(c.ev(7, "ANALYST_VERDICT", ref_seq=3, verdict="FRAUD"))
    await c.send(c.ev(8, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))
    await c.send(c.ev(9, "ANALYST_VERDICT", ref_seq=500, verdict="FRAUD"))
    assert (await c.send(c.money(10, "SALARY_CREDIT", amount=1)))[1]["balance_after"] == 80001
    assert (await c.send(c.money(11, "SALARY_CREDIT", who=2, amount=1)))[1]["balance_after"] == 110001
    assert (await c.send(c.money(12, "BILL_PAY", amount=1, minute=59)))[1]["decision"] == "APPROVE"
    assert (await c.send(c.money(13, "BILL_PAY", amount=1, minute=60)))[1]["decision"] == "HOLD"


@night
async def test_confirmed_fraud_and_freeze(c):
    await c.send(c.start(rules("If the bank's analysts have confirmed this payee as a fraudster, decline it as mule activity, "
                               "freeze the account, and don't check any further rules.")))
    first = (await c.send(c.money(2, "TRANSFER")))[1]
    assert (first["decision"], first["facts"]) == ("APPROVE", {"counterparty.confirmed_fraud": False})
    await c.send(c.ev(3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))
    hit = (await c.send(c.money(4, "TRANSFER")))[1]
    assert hit["actions"] == [{"type": "FREEZE", "account_id": "A-1"}] and hit["balance_after"] == 99000
    frozen = (await c.send(c.money(5, "BILL_PAY")))[1]
    assert (frozen["reason_codes"], frozen["matched_rules"], frozen["actions"]) == (["ACCOUNT_FROZEN"], [], [])
    assert (await c.send(c.money(6, "SALARY_CREDIT", amount=7)))[1]["balance_after"] == 99007
    assert (await c.send(c.money(7, "BILL_PAY")))[1]["facts"] == {}
    assert (await c.send(c.money(8, "BILL_PAY", who=2)))[1]["facts"] == {"counterparty.confirmed_fraud": None}


@night
async def test_several_rules_match(c):
    await c.send(c.start(rules(
        HOLD_ALL,
        "If the amount is 2 Taka or more, approve it with no fraud reason, and keep checking the rest.",
        "If the amount is 3 Taka or more, decline it as card testing, and keep checking the rest.",
        "If the amount is 4 Taka or more, hold it as mule activity, and don't check any further rules.",
        "If the amount is 4 Taka or more, decline it as an account takeover, and keep checking the rest.")))
    got = (await c.send(c.money(2, "BILL_PAY", amount=10)))[1]
    assert got["decision"] == "DECLINE"
    assert got["reason_codes"] == ["CARD_TESTING"]      # only the winning decision's reasons
    assert got["matched_rules"] == ["R-1", "R-2", "R-3", "R-4"]


@night
async def test_windows_and_new_rules_see_old_events(c):
    await c.send(c.start())
    for seq, minute in ((2, 4), (3, 5), (4, 10)):
        await c.send(c.money(seq, "CARD_TXN", amount=50 * seq, minute=minute))
    await c.send(c.ev(5, "RULES_UPDATE", 11, rules=rules(
        "If at least 9 card payments were made with the same card in the 10 minutes before this one, hold it as card testing and keep checking the rest.",
        "If the largest card payment with the same card in the 120 minutes before this event, counting this one, is more than 90000 Taka, hold it as card testing and keep checking the rest.",
        "If the same card made 9 or more card payments of 100 Taka or less in the 10 minutes before this one, hold it as card testing and keep checking the rest.")))
    got = (await c.send(c.money(6, "CARD_TXN", amount=500, minute=15)))[1]
    assert got["facts"] == {"f.card_count_10m": 2, "f.card_max_120m": 500, "f.small_card_10m": 0}
    other = (await c.send(c.money(7, "BILL_PAY", minute=16)))[1]
    assert set(other["facts"].values()) == {None}


def test_many_nights_at_once_stay_separate():
    async def one(http, k):
        c = Client(f"S-many-{k}-{random.random()}", http)
        await c.send(c.start(balance=10 ** 11 + k))
        batch = [c.money(i, "BILL_PAY", amount=k + 1) for i in range(2, 32)]
        random.shuffle(batch)
        batch += random.sample(batch, 5)
        answers = await asyncio.gather(*map(c.send, batch))
        for e, (status, body) in zip(batch, answers):
            assert status == 200 and body["balance_after"] == 10 ** 11 + k - (k + 1) * (e["seq"] - 1)

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", timeout=20) as http:
            await asyncio.gather(*(one(http, k) for k in range(12)))
    asyncio.run(go())


@pytest.mark.parametrize("value,op,fact,want", [
    (1, "eq", True, False), (1, "neq", True, False), ([1], "not_in", True, True), ([], "in", 1, False),
    ([], "not_in", 1, True), ([], "not_in", None, False), ("a", "neq", None, False), ([""], "contains_any", "", True),
    (["É"], "contains_any", "café", True), (None, "is_missing", None, True), (2 ** 40, "lt", 2 ** 41, False),
    (None, "eq", None, False)])
def test_operators(value, op, fact, want):
    from app.engine import compare
    assert compare(fact, op, value) is want
