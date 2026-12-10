"""The organizers' clarifications of 10 December 2026: several matched rules, and duplicate deliveries."""
import asyncio
import itertools

import pytest

from app.validation import fingerprint, validate
from tests.test_service import Client, internal, night, rules

APPROVE = "If the amount is 1 Taka or more, approve it with no fraud reason, and keep checking the rest."
APPROVE_MULE = "If the amount is 1 Taka or more, approve it as mule activity, and keep checking the rest."
HOLD_MULE = "If the amount is 1 Taka or more, hold it as mule activity, and keep checking the rest."
HOLD_ATO = "If the amount is 1 Taka or more, hold it as an account takeover, and keep checking the rest."
HOLD_STOP = "If the amount is 1 Taka or more, hold it as mule activity, and don't check any further rules."
DECLINE_CARD = "If the amount is 1 Taka or more, decline it as card testing, and keep checking the rest."
DECLINE_MULE = "If the amount is 1 Taka or more, decline it as mule activity, and keep checking the rest."
DECLINE_NONE = "If the amount is 1 Taka or more, decline it with no fraud reason, and keep checking the rest."
DECLINE_FREEZE = "If the amount is 1 Taka or more, decline it as card testing, freeze the account, and keep checking the rest."


async def decide(c, *texts, **start):
    await c.send(c.start(rules(*texts), **start))
    status, got = await c.send(c.money(2, "BILL_PAY"))
    assert status == 200
    return got


@pytest.mark.parametrize("texts,decision,reasons", [
    ((HOLD_MULE, DECLINE_CARD), "DECLINE", ["CARD_TESTING"]),
    ((DECLINE_CARD, HOLD_MULE), "DECLINE", ["CARD_TESTING"]),
    ((APPROVE_MULE, HOLD_ATO), "HOLD", ["ACCOUNT_TAKEOVER"]),
    ((HOLD_ATO, APPROVE_MULE), "HOLD", ["ACCOUNT_TAKEOVER"]),
    ((APPROVE_MULE, HOLD_ATO, DECLINE_CARD), "DECLINE", ["CARD_TESTING"]),
    ((HOLD_ATO, HOLD_MULE), "HOLD", ["ACCOUNT_TAKEOVER", "MULE_ACTIVITY"]),
    ((HOLD_MULE, HOLD_ATO), "HOLD", ["MULE_ACTIVITY", "ACCOUNT_TAKEOVER"]),
    ((DECLINE_MULE, HOLD_ATO, DECLINE_CARD), "DECLINE", ["MULE_ACTIVITY", "CARD_TESTING"]),
    ((HOLD_MULE, HOLD_MULE), "HOLD", ["MULE_ACTIVITY"]),
    ((HOLD_MULE, DECLINE_MULE), "DECLINE", ["MULE_ACTIVITY"]),
    ((HOLD_MULE, DECLINE_NONE), "DECLINE", ["NONE"]),                  # the losing rule's reason is not borrowed
    ((DECLINE_NONE, DECLINE_CARD), "DECLINE", ["CARD_TESTING"]),
    ((APPROVE, HOLD_MULE), "HOLD", ["MULE_ACTIVITY"]),
    ((APPROVE_MULE, APPROVE), "APPROVE", ["MULE_ACTIVITY"]),
    ((APPROVE, APPROVE), "APPROVE", ["NONE"]),
])
def test_only_the_winning_decision_gives_reasons(texts, decision, reasons):
    @night
    async def run(c):
        got = await decide(c, *texts)
        assert (got["decision"], got["reason_codes"]) == (decision, reasons)
        assert got["matched_rules"] == [f"R-{i}" for i in range(1, len(texts) + 1)]      # every match, winner or not
        assert got["balance_after"] == (100000 if decision == "DECLINE" else 99000)
    run()


def test_the_decision_does_not_depend_on_rule_order():
    for texts in itertools.permutations((APPROVE_MULE, HOLD_ATO, DECLINE_CARD)):
        test_only_the_winning_decision_gives_reasons(texts, "DECLINE", ["CARD_TESTING"])


@night
async def test_a_stop_rule_hides_a_stricter_later_rule(c):
    got = await decide(c, HOLD_STOP, DECLINE_CARD)
    assert (got["decision"], got["reason_codes"], got["matched_rules"]) == ("HOLD", ["MULE_ACTIVITY"], ["R-1"])


@night
async def test_freeze_with_a_losing_hold_rule(c):
    got = await decide(c, HOLD_MULE, DECLINE_MULE, DECLINE_FREEZE)
    assert (got["decision"], got["reason_codes"]) == ("DECLINE", ["MULE_ACTIVITY", "CARD_TESTING"])
    assert got["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    assert (await c.send(c.money(3, "BILL_PAY")))[1]["reason_codes"] == ["ACCOUNT_FROZEN"]


@night
async def test_full_capacity_keeps_every_matched_rule(c):
    got = await decide(c, APPROVE, HOLD_MULE, HOLD_ATO, capacity=0)
    assert (got["decision"], got["reason_codes"]) == ("APPROVE", ["HOLD_CAPACITY_EXCEEDED"])
    assert got["matched_rules"] == ["R-1", "R-2", "R-3"]


def again(event, received="2026-12-10T23:58:59+06:00", **changes):
    return {**event, "received_at": received, **changes}


@night
async def test_a_duplicate_may_have_another_received_at(c):
    start = c.start(rules(HOLD_MULE))
    ack = await c.send(start)
    assert await c.send(again(start)) == ack
    event = c.money(2, "TRANSFER", **internal("A-2"))
    first = await c.send(event)
    assert first[1]["decision"] == "HOLD"
    update = c.ev(3, "RULES_UPDATE", rules=rules(DECLINE_CARD))
    assert (await c.send(update))[0] == (await c.send(again(update)))[0] == 200
    assert await c.send(again(event)) == first                                  # the new rules do not matter
    assert (await c.send(c.money(4, "BILL_PAY")))[1]["balance_after"] == 99000  # and the money moved once


@night
async def test_a_duplicate_with_another_received_at_while_waiting_for_a_gap(c):
    await c.send(c.start())
    event = c.money(3, "BILL_PAY")
    third, copy, second = await asyncio.gather(c.send(event), c.send(again(event)), c.send(c.money(2, "BILL_PAY")))
    assert third == copy and (second[1]["balance_after"], third[1]["balance_after"]) == (99000, 98000)


@night
async def test_any_other_change_is_still_a_mismatch(c):
    await c.send(c.start())
    event = c.money(2, "TRANSFER", memo="rent")
    first = await c.send(event)
    payee = event["counterparty"]
    for changes in ({"amount": 1001}, {"ts": "2026-12-10T20:02:01+06:00"}, {"memo": "Rent"}, {"memo": None}, {"geo": "Khulna"},
                    {"rail": "RTGS"}, {"device_id": "D-2"}, {"customer": {**event["customer"], "last_active_days": 2}},
                    {"counterparty": {**payee, "name": "M"}}, {"counterparty": {**payee, "first_seen": "2026-12-01"}}):
        for received in (event["received_at"], "2026-12-10T23:58:59+06:00"):
            assert await c.send(again(event, received, **changes)) == (409, {"error": "PAYLOAD_MISMATCH"}), changes
    assert await c.send(event) == first


@night
async def test_unlisted_fields_do_not_make_a_mismatch(c):
    await c.send(c.start())
    event = c.money(2, "BILL_PAY")
    first = await c.send(event)
    assert await c.send(again(event, delivery_attempt=2, customer={**event["customer"], "note": "x"})) == first


@night
async def test_a_broken_received_at_is_still_invalid(c):
    await c.send(c.start())
    event = c.money(2, "BILL_PAY")
    await c.send(event)
    assert await c.send(again(event, "yesterday")) == (400, {"error": "INVALID_FIELD"})
    assert await c.send(again(event, None)) == (400, {"error": "MISSING_FIELD"})


def test_fingerprint_sees_every_listed_field_but_received_at():
    event = validate(Client("S", None).money(2, "CARD_TXN"))
    assert all((fingerprint({**event, name: "changed"}) == fingerprint(event)) == (name == "received_at") for name in event)
