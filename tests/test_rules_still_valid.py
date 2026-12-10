"""Valid phrases that the "not in the keyword table" check must not throw away."""
import pytest

from app.rule_reader import read_rule

OUT = "(transfers, MFS cash-outs, card payments or bill payments)"


@pytest.mark.parametrize("phrase,fact,op,value", [
    ("the event was made in a city other than the customer's usual one", "txn.geo_is_home", "eq", False),
    (f"the account's tally of outgoing payments {OUT} in the 15 minutes before this one is at least 3", "f.out_count_15m", "gte", 3),
    ("the card's number of payments in the 10 minutes before this one is more than 3", "f.card_count_10m", "gt", 3),
    ("the customer's count of different login devices in the 60 minutes before this event is at least 2", "f.devices_60m", "gte", 2),
    ("the card's entry mode is online", "event.entry_mode", "eq", "ONLINE"),
    ("the card payment's entry mode is something other than POS", "event.entry_mode", "neq", "POS"),
    ("the device's number of failed logins in the 30 minutes before this event is 2 or more", "f.dev_fail_30m", "gte", 2),
    ("the customer's days of inactivity before tonight are 90 or more", "event.customer.last_active_days", "gte", 90),
    ("the payment's share of the customer's average monthly outgoing amount is 90 percent or more", "txn.amount_pct_of_monthly_avg", "gte", 90),
    ("the cash-out's agent is \"AG-1\"", "event.agent_id", "eq", "AG-1"),
    ("the bill payment's category is \"GAS\"", "event.biller_category", "eq", "GAS"),
    ('the merchant is based in "US"', "event.merchant.country", "eq", "US"),
    ('the shop sells one of "GAMING", "CRYPTO"', "event.merchant.category", "in", ["GAMING", "CRYPTO"]),
])
def test_still_valid(phrase, fact, op, value):
    got = read_rule(f"If {phrase}, hold it as mule activity, and keep checking the rest.")
    assert got["when"] == {"fact": fact, "op": op, "value": value} and not got["unknown"]


A, B, C, D = ({"fact": "event.rail", "op": "eq", "value": "INTERNAL"}, {"fact": "counterparty.is_new", "op": "eq", "value": False},
              {"fact": "event.entry_mode", "op": "eq", "value": "ONLINE"}, {"fact": "event.amount", "op": "gte", "value": 5000})
a, b, c, d = ("the rail is INTERNAL", "the customer has paid this payee before", "the card was used online", "the amount is 5000 Taka or more")

FAILED = {"fact": "f.dev_fail_30m", "op": "gte", "value": 3}
logins = "logins from this same device failed 3 or more times in the 30 minutes before this event"


@pytest.mark.parametrize("phrase,when", [
    # one kind of event and then a new condition about logins, or a list of kinds
    (f"it is a card payment and {logins}", {"all": [{"fact": "event.type", "op": "eq", "value": "CARD_TXN"}, FAILED]}),
    (f"either this is something other than a bill payment or {logins}",
     {"any": [{"fact": "event.type", "op": "neq", "value": "BILL_PAY"}, FAILED]}),
    ("the event is a transfer or an MFS cash-out", {"fact": "event.type", "op": "in", "value": ["MFS_CASHOUT", "TRANSFER"]}),
    # every "either" needs its own "or"
    (f"either it is not the case that either {a} or {b} or {c}", {"any": [{"not": {"any": [A, B]}}, C]}),
    (f"either both {d} and either {a} or {b} or {c}", {"any": [{"all": [D, {"any": [A, B]}]}, C]}),
    (f"either both {d} and either {a} or {b}, or {c}", {"any": [{"all": [D, {"any": [A, B]}]}, C]}),
    # nothing is taken from an "either" whose neighbours are complete, or that cannot be closed yet
    (f"it is not the case that either {a} or {b} or {c}", {"not": {"any": [A, B, C]}}),
    (f"either {d} or it is not the case that either {a} or {b} or {c}", {"any": [D, {"not": {"any": [A, B, C]}}]}),
    (f"both {d} and either {a} or {b} or {c}", {"all": [D, {"any": [A, B, C]}]}),
    (f"either both either {a} or {b} or {c} and {d} or {a}", {"any": [{"all": [{"any": [A, B, C]}, D]}, A]}),
])
def test_nested_either(phrase, when):
    got = read_rule(f"If {phrase}, hold it as mule activity, and keep checking the rest.")
    assert got["when"] == when and not got["unknown"]
