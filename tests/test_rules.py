"""Spoken rules and the exact rule each one means. Every keyword of the table appears at least once."""
import json

import pytest

from app.facts import BUILTINS, FEATURES
from app.rule_reader import read_rule

END = ", then hold it for the analysts as mule activity, and keep checking the rest."


def leaf(fact, op, value=None):
    return {"fact": fact, "op": op} if op == "is_missing" else {"fact": fact, "op": op, "value": value}


OUT = "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"

LEAVES = [
    # features: counts
    (f"the number of {OUT} from the same account in the 10 minutes before this one is 3 or more", leaf("f.out_count_10m", "gte", 3)),
    ("the account has sent more than 4 outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this event", leaf("f.out_count_15m", "gt", 4)),
    ("this account already made at least 2 transfers, MFS cash-outs, card payments or bill payments in the 20 minutes before this one", leaf("f.out_count_20m", "gte", 2)),
    (f"there were no more than 2 {OUT} from this account in the 25 minutes before this one", leaf("f.out_count_25m", "lte", 2)),
    (f"less than 5 {OUT} left the account in the 30 minutes before this event", leaf("f.out_count_30m", "lt", 5)),
    (f"the account made 6 or more {OUT} in the 60 minutes before this one", leaf("f.out_cnt_60m", "gte", 6)),
    (f"the account made 6 or more {OUT} in the 45 minutes before this one", None),
    ("the same card was already used for 3 or more card payments in the 5 minutes before this one", leaf("f.card_cnt_5m", "gte", 3)),
    ("the number of earlier card payments with the same card in the 10 minutes before this event is at least 3", leaf("f.card_count_10m", "gte", 3)),
    ("this card has made more than 2 card payments in the 15 minutes before this one", leaf("f.card_txn_15m", "gt", 2)),
    ("at least 4 card payments were made with the same card in the 30 minutes before this one", leaf("f.card_30m", "gte", 4)),
    ("at least 4 card payments were made with the same card in the 45 minutes before this one", None),
    ("the same card has made 3 or more card payments of 100 Taka or less in the 10 minutes before this one", leaf("f.small_card_10m", "gte", 3)),
    ("the number of earlier card payments on the same card whose amount is at most 100 Taka, in the 10 minutes before this event, is at least 2", leaf("f.small_card_10m", "gte", 2)),
    ("the account paid 2 or more bills in the 20 minutes before this one", leaf("f.bills_20m", "gte", 2)),
    ("the number of bill payments from the same account in the 20 minutes before this event is more than 3", leaf("f.bills_20m", "gt", 3)),
    ("the customer made at least 2 MFS cash-outs in the 60 minutes before this one", leaf("f.cash_count_60m", "gte", 2)),
    ("the same account made 2 or more MFS cash-outs in the 10 minutes before this event", leaf("f.cashouts_10m", "gte", 2)),
    ("the customer has failed to log in 2 or more times in the 45 minutes before this event", leaf("f.failed_logins_45m", "gte", 2)),
    ("the customer had at least 3 failed logins in the 20 minutes before this one", leaf("f.failed_logins_20m", "gte", 3)),
    ("the number of failed logins by the same customer in the 30 minutes before this event is 2 or more", leaf("f.failed_logins_30m", "gte", 2)),
    ("there were more than 3 unsuccessful logins by this customer in the 60 minutes before this one", leaf("f.failed_logins_60m", "gt", 3)),
    ("the customer's failed logins in the 25 minutes before this one number at least 2", leaf("f.failed_25m", "gte", 2)),
    ("the customer has failed to log in 2 or more times in the 40 minutes before this event", None),
    ("there were 3 or more failed logins on the same device in the 30 minutes before this event", leaf("f.dev_fail_30m", "gte", 3)),
    ("the same device was used for 2 or more transfers or MFS cash-outs of at least 10000 Taka in the 60 minutes before this one", leaf("f.dev_big_60m", "gte", 2)),
    # features: distinct
    ("the account cashed out through 3 or more different MFS agents in the 90 minutes before this event, counting this one", leaf("f.agents_90m", "gte", 3)),
    ("the number of different agents used for MFS cash-outs by the same account in the 90 minutes before this event, including this event, is more than 2", leaf("f.agents_90m", "gt", 2)),
    ("at least 3 different accounts have sent transfers to the same payee account in the 30 minutes before this one, this one included", leaf("f.cp_senders_30m", "gte", 3)),
    ("at least 3 different accounts have sent transfers to this payee in the 15 minutes before this event, counting this one", leaf("f.senders_15m", "gte", 3)),
    ("4 or more different accounts have sent a transfer to this payee in the 60 minutes before this event, including this one", leaf("f.senders_to_cp_60m", "gte", 4)),
    ("4 or more different accounts have sent a transfer to this payee in the 60 minutes before this event, not counting this one", leaf("f.payers_60m", "gte", 4)),
    ("the number of different customers who logged in or made transfers on the same device in the 60 minutes before this one is 2 or more", leaf("f.dev_people_60m", "gte", 2)),
    ("the customer has logged in from at least 3 different devices in the 60 minutes before this event", leaf("f.devices_60m", "gte", 3)),
    # features: sums and maxima
    (f"the total amount of {OUT} from the same account in the 15 minutes before this one is more than 90000 Taka", leaf("f.out_sum_15m", "gt", 90000)),
    (f"the account's {OUT} in the 30 minutes before this one add up to at least 80000 Taka", leaf("f.out_sum_30m", "gte", 80000)),
    (f"the total of the account's {OUT} in the 30 minutes before this event, counting this one, is at least 80000 Taka", leaf("f.out_sum_30m_inc", "gte", 80000)),
    (f"the account sent a total of 70000 Taka or more in {OUT} in the 60 minutes before this one", leaf("f.out_sum_60m", "gte", 70000)),
    (f"the sum of all {OUT} from this account in the 90 minutes before this one is less than 1000 Taka", leaf("f.out_sum_90m", "lt", 1000)),
    (f"the sum of all {OUT} from this account in the 45 minutes before this one is at least 1000 Taka", None),
    ("the total amount this account sent in transfers to payees the customer had never paid before, in the 90 minutes before this one, is at least 60000 Taka", leaf("f.out_new_sum_90m", "gte", 60000)),
    ("the total amount of the same customer's transfers or logins in the 60 minutes before this event is more than 40000", leaf("f.cust_amt_60m", "gt", 40000)),
    ("the largest card payment with the same card in the 30 minutes before this one was 100 Taka or less", leaf("f.card_max_30m", "lte", 100)),
    ("the largest card payment on this card in the 120 minutes before this event, counting this one, is more than 5000 Taka", leaf("f.card_max_120m", "gt", 5000)),
    ("the account's largest MFS cash-out in the 45 minutes before this one is at least 20000 Taka", leaf("f.cash_max_45m", "gte", 20000)),
    ("the biggest transfer from the same account in the 60 minutes before this one is missing or null", leaf("f.tr_max_60m", "is_missing")),
    # features: latest
    ('the memo of the account\'s latest transfer contains any of these, ignoring case: "invest", "Bonus"', leaf("f.last_memo", "contains_any", ["invest", "Bonus"])),
    ('the memo on the account\'s latest earlier transfer or MFS cash-out contains any of these, ignoring case: "লটারি"', leaf("f.last_out_memo", "contains_any", ["লটারি"])),
    ('the method of the customer\'s latest password reset is "CALL_CENTER"', leaf("f.last_reset_method", "eq", "CALL_CENTER")),
    ('the customer\'s latest password reset was done by one of "SMS_OTP", "CALL_CENTER"', leaf("f.last_reset_method", "in", ["SMS_OTP", "CALL_CENTER"])),
    ('the new device from the customer\'s latest device change is "D-77"', leaf("f.new_device", "eq", "D-77")),
    ("the customer's latest device change was less than 30 minutes ago", leaf("f.mins_since_device_change", "lt", 30)),
    ("the customer's last failed login was 15 minutes ago or less", leaf("f.mins_since_fail", "lte", 15)),
    ("the customer's latest successful login was more than 120 minutes ago", leaf("f.mins_since_login", "gt", 120)),
    (f"at least 45 minutes have passed since the account's latest outgoing payment (transfer, MFS cash-out, card payment or bill payment)", leaf("f.mins_since_out", "gte", 45)),
    ("the customer's password was reset no more than 30 minutes ago", leaf("f.mins_since_reset", "lte", 30)),
    ("the customer's SIM was swapped 60 minutes ago or less", leaf("f.mins_since_sim_swap", "lte", 60)),
    ("the time since the customer's latest SIM swap is missing or null", leaf("f.mins_since_sim_swap", "is_missing")),
    # built-in facts
    ("the available balance just before this event is less than 5000 Taka", leaf("account.balance", "lt", 5000)),
    ("what the customer could still spend from the account just before this event is more than 100000 Taka", leaf("account.balance", "gt", 100000)),
    ("the hour on the clock in Dhaka is 23 or more", leaf("txn.hour", "gte", 23)),
    ("the hour on the Dhaka clock is one of 0, 1, 2 or 3", leaf("txn.hour", "in", [0, 1, 2, 3])),
    ("the event was made in the customer's home city", leaf("txn.geo_is_home", "eq", True)),
    ("whether it was made from the customer's usual city or district is false", leaf("txn.geo_is_home", "eq", False)),
    ("the amount is at least 300 percent of the customer's average monthly outgoing amount", leaf("txn.amount_pct_of_monthly_avg", "gte", 300)),
    ("it's a transfer to a payee this customer has never paid before", leaf("counterparty.is_new", "eq", True)),
    ("whether the payee is new equals the number 1", leaf("counterparty.is_new", "eq", 1)),
    ("whether this is a transfer to a payee the customer has never paid before is not equal to true", leaf("counterparty.is_new", "neq", True)),
    ("the customer first paid this payee 7 days ago or less", leaf("counterparty.first_seen_days", "lte", 7)),
    ("the bank's analysts have confirmed this payee as a fraudster", leaf("counterparty.confirmed_fraud", "eq", True)),
    ("the customer added this payee as a beneficiary less than 20 minutes ago", leaf("counterparty.mins_since_beneficiary_add", "lt", 20)),
    ("the minutes since the customer last saved this payee as a beneficiary are missing or null", leaf("counterparty.mins_since_beneficiary_add", "is_missing")),
    # event fields
    ("the amount is more than 50000 Taka", leaf("event.amount", "gt", 50000)),
    ('the amount equals the string "7000"', leaf("event.amount", "eq", "7000")),
    ("the amount is more than -5 Taka", leaf("event.amount", "gt", -5)),
    ("it is an MFS cash-out", leaf("event.type", "eq", "MFS_CASHOUT")),
    ("it's a card payment", leaf("event.type", "eq", "CARD_TXN")),
    ("the event is one of these: a transfer, an MFS cash-out", leaf("event.type", "in", ["TRANSFER", "MFS_CASHOUT"])),
    ("it was sent by RTGS", leaf("event.rail", "eq", "RTGS")),
    ("the transfer rail is none of these: NPSB, BEFTN", leaf("event.rail", "not_in", ["NPSB", "BEFTN"])),
    ("the customer is in the elderly segment", leaf("event.customer.segment", "eq", "ELDERLY")),
    ("the customer's segment is one of student or expat family", leaf("event.customer.segment", "in", ["STUDENT", "EXPAT_FAMILY"])),
    ("the customer's segment is something other than business", leaf("event.customer.segment", "neq", "BUSINESS")),
    ("the customer is aged 60 or more", leaf("event.customer.age_band", "eq", "60+")),
    ("the customer is aged 18 to 25", leaf("event.customer.age_band", "eq", "18-25")),
    ("the customer's age band is one of 46-59 or 60+", leaf("event.customer.age_band", "in", ["46-59", "60+"])),
    ("the customer's account was opened less than 30 days ago", leaf("event.customer.account_age_days", "lt", 30)),
    ("the customer was last active 180 days or more before tonight", leaf("event.customer.last_active_days", "gte", 180)),
    ("the customer's average monthly outgoing amount is less than 10000 Taka", leaf("event.customer.avg_monthly_out", "lt", 10000)),
    ('the customer\'s usual city is "Rajshahi"', leaf("event.customer.home_geo", "eq", "Rajshahi")),
    ('the event was made in "Dhaka"', leaf("event.geo", "eq", "Dhaka")),
    ('the memo contains any of these, ignoring case: "lottery", "লটারি", "prize, or gift"', leaf("event.memo", "contains_any", ["lottery", "লটারি", "prize, or gift"])),
    ("the memo is missing or null", leaf("event.memo", "is_missing")),
    ('the merchant\'s category is "GIFT_CARD"', leaf("event.merchant.category", "eq", "GIFT_CARD")),
    ('the merchant\'s country is none of these: "BD"', leaf("event.merchant.country", "not_in", ["BD"])),
    ('the merchant\'s country is not equal to "BD"', leaf("event.merchant.country", "neq", "BD")),
    ("the card was used online", leaf("event.entry_mode", "eq", "ONLINE")),
    ("the card was used at a point of sale", leaf("event.entry_mode", "eq", "POS")),
    ('the biller category is "ELECTRICITY"', leaf("event.biller_category", "eq", "ELECTRICITY")),
    ('the payee\'s bank is one of these: "Eastern Bank", "City Bank"', leaf("event.counterparty.bank", "in", ["Eastern Bank", "City Bank"])),
    ('the payee\'s name contains any of these, ignoring case: "traders"', leaf("event.counterparty.name", "contains_any", ["traders"])),
    ('the payee\'s account is "X-771"', leaf("event.counterparty.account_id", "eq", "X-771")),
    ("the date this customer first paid this payee is missing or null", leaf("event.counterparty.first_seen", "is_missing")),
    ('the MFS agent who paid the cash out is "AG-9"', leaf("event.agent_id", "eq", "AG-9")),
    ('the device used is "D-ff02"', leaf("event.device_id", "eq", "D-ff02")),
    # things the table does not define
    ("the device's risk score is more than 80", None),
    ("the merchant's rating is less than 3", None),
    ("the amount is one of an empty list of values, which is never true", leaf("event.amount", "in", [])),
]


def same(got, want):
    return json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True)


@pytest.mark.parametrize("phrase,want", LEAVES, ids=[p[:70] for p, _ in LEAVES])
def test_leaf(phrase, want):
    for text in (f"If {phrase}{END}",
                 f"Hold it for the analysts as mule activity when {phrase}. Keep checking the rest."):
        rule = read_rule(text)
        if want is None:
            assert rule["unknown"] and rule["when"]["fact"] not in {**FEATURES, **BUILTINS}, rule
            assert not rule["when"]["fact"].startswith(("event.", "f."))
        else:
            assert same(rule["when"], want), rule["when"]
        assert rule["then"] == {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}
        assert rule["stop"] is False


def test_every_feature_and_builtin_is_covered():
    covered = {w["fact"] for _, w in LEAVES if w}
    assert {**FEATURES, **BUILTINS}.keys() - covered == set()


NEW = leaf("counterparty.is_new", "eq", True)
BIG = leaf("event.amount", "gte", 50000)
SIM = leaf("f.mins_since_sim_swap", "lte", 60)
RTGS = leaf("event.rail", "eq", "RTGS")
OLD = leaf("event.customer.segment", "eq", "ELDERLY")
COUNT = leaf("f.out_count_10m", "gte", 1)
FAILS = leaf("f.failed_logins_45m", "gte", 2)
n, b, s, r, o = ("the payee is one this customer has never paid before", "the amount is 50000 Taka or more",
                 "the customer's SIM was swapped 60 minutes ago or less", "it was sent by RTGS", "the customer is elderly")

TREES = [
    (f"both {n} and {b}", {"all": [NEW, BIG]}),
    (f"either {n} or {b}", {"any": [NEW, BIG]}),
    (f"{s}, and either {n} or {b}", {"all": [SIM, {"any": [NEW, BIG]}]}),
    (f"either {n} or {b}, and {s}", {"all": [{"any": [NEW, BIG]}, SIM]}),
    (f"either both {n} and {b}, or {s}", {"any": [{"all": [NEW, BIG]}, SIM]}),
    (f"either {s}, or both {n} and {b}", {"any": [SIM, {"all": [NEW, BIG]}]}),
    (f"all of these are true: {n}; {b}; and {s}", {"all": [NEW, BIG, SIM]}),
    (f"any one of these is true: {n}, {b}, or {s}", {"any": [NEW, BIG, SIM]}),
    (f"at least one of these holds: {n}; {b}; {s}", {"any": [NEW, BIG, SIM]}),
    (f"three things are true: {n}, {b}, and either {s} or {r}", {"all": [NEW, BIG, {"any": [SIM, RTGS]}]}),
    (f"it is not the case that {n}", {"not": NEW}),
    (f"{s}, and it is not the case that {n}", {"all": [SIM, {"not": NEW}]}),
    (f"it is not the case that either {n} or {b}", {"not": {"any": [NEW, BIG]}}),
    (f"it is not the case that both {n} and {b}, and {s}", {"all": [{"not": {"all": [NEW, BIG]}}, SIM]}),
    (f"any one of these is true: both {n} and {b}; {s}; or {r}", {"any": [{"all": [NEW, BIG]}, SIM, RTGS]}),
    (f"{o}, and any one of these is true: {n}, {b}, or it is not the case that {r}",
     {"all": [OLD, {"any": [NEW, BIG, {"not": RTGS}]}]}),
    (f"all of these are true: {o}; either {n} or {b}; and it is not the case that all of these are true: {s}, {r}",
     {"all": [OLD, {"any": [NEW, BIG]}, {"not": {"all": [SIM, RTGS]}}]}),
    (f"either all of these are true: {n}, {b}, and {s}, or {r}", {"any": [{"all": [NEW, BIG, SIM]}, RTGS]}),
    ("all of an empty list of conditions are met, which is always true", {"all": []}),
    ("any one of an empty list of conditions is met, which is never true", {"any": []}),
    (f"{n}, {b} and {s}", {"all": [NEW, BIG, SIM]}),
    (f"(1) {n}, (2) {b}, and (3) {s}", {"all": [NEW, BIG, SIM]}),
    (f"{s} and ({n} or {b})", {"all": [SIM, {"any": [NEW, BIG]}]}),
]


@pytest.mark.parametrize("text,want", TREES, ids=[t[:80] for t, _ in TREES])
def test_tree(text, want):
    for full in (f"If {text}, decline it as an account takeover, freeze the account, and don't check any further rules.",
                 f"Decline it as an account takeover and freeze the account if {text}. Don't check any further rules after that.",
                 f"When {text}, the payment should be declined as an account takeover and the account frozen, and no further rules are checked."):
        rule = read_rule(full)
        assert same(rule["when"], want), json.dumps(rule["when"], indent=1)
        assert rule["then"] == {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}
        assert rule["stop"] is True


OUTCOMES = [
    ("Approve it with no fraud reason if X, and don't check any further rules.", ("APPROVE", "NONE", False, True)),
    ("If X, approve it with no fraud reason and keep checking the rest.", ("APPROVE", "NONE", False, False)),
    ("Hold it as a social engineering scam whenever X, then keep checking the rest of the rules.", ("HOLD", "SOCIAL_ENGINEERING_SCAM", False, False)),
    ("When X, this gets declined as card testing. Keep checking the rest.", ("DECLINE", "CARD_TESTING", False, False)),
    ("Whenever X, it should be held for the analysts as a dormant reactivation, without checking any further rules.", ("HOLD", "DORMANT_REACTIVATION", False, True)),
    ("Where X, decline the payment as mule activity, freezing the account, and do not check any further rules.", ("DECLINE", "MULE_ACTIVITY", True, True)),
]


@pytest.mark.parametrize("text,want", OUTCOMES)
def test_outcome(text, want):
    rule = read_rule(text.replace("X", b))
    assert (rule["then"]["decision"], rule["then"]["reason"], rule["then"]["freeze"], rule["stop"]) == want
    assert same(rule["when"], BIG), rule["when"]


def test_the_pdf_example():
    with open("tests/night_0.json", encoding="utf-8") as f:
        night = json.load(f)["deliveries"]
    first = read_rule(night[0]["event"]["config"]["rules"]["rules"][0]["text"])
    second, third = [read_rule(x["text"]) for x in night[4]["event"]["rules"]["rules"]]
    assert same(first["when"], {"all": [SIM, NEW, {"any": [BIG, COUNT]}]}), first
    assert same(second["when"], {"all": [SIM, NEW, {"any": [BIG, COUNT]}]}), second
    assert same(third["when"], {"all": [FAILS, SIM]}), third
    assert first["stop"] and second["stop"] and not third["stop"]
    assert first["then"]["freeze"] and second["then"]["freeze"] and not third["then"]["freeze"]
