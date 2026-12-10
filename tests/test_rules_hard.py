"""A second voice: the same rule language, said in looser and stranger ways."""
import json

import pytest

from app.rule_reader import read_rule


def L(fact, op, value=None):
    return {"fact": fact, "op": op} if op == "is_missing" else {"fact": fact, "op": op, "value": value}


def flat(c):
    """Same meaning -> same value: nested all-in-all is merged and order is ignored."""
    for kind in ("all", "any"):
        if kind in c:
            out = []
            for child in map(flat, c[kind]):
                out += child[1] if child[0] == kind else [child]
            return (kind, sorted(out, key=repr)) if len(out) != 1 else out[0]
    if "not" in c:
        return ("not", flat(c["not"]))
    return ("leaf", json.dumps(c, sort_keys=True))


NEW, SIM = L("counterparty.is_new", "eq", True), L("f.mins_since_sim_swap", "lte", 60)

CASES = [
    ("We're looking for transfers where the payee is brand new to this customer and the amount is at least 40000 Taka. Hold those for the analysts as a social engineering scam, and keep checking the rest.",
     {"all": [NEW, L("event.amount", "gte", 40000)]}, "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("Any time an elderly customer sends money to someone they have never paid before, and the memo contains any of these, ignoring case: \"prize\", \"লটারি\" or \"OTP\", decline it as a social engineering scam and don't check any further rules.",
     {"all": [L("event.customer.segment", "eq", "ELDERLY"), NEW, L("event.memo", "contains_any", ["prize", "লটারি", "OTP"])]}, "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, True),
    ("Look at three things: whether the customer was inactive for at least 180 days before tonight, whether the amount is 80 percent or more of their average monthly outgoing amount, and whether the password was reset 30 minutes ago or less. If all of them are true, hold it as a dormant reactivation and keep checking the rest.",
     {"all": [L("event.customer.last_active_days", "gte", 180), L("txn.amount_pct_of_monthly_avg", "gte", 80), L("f.mins_since_reset", "lte", 30)]}, "HOLD", "DORMANT_REACTIVATION", False, False),
    ("If the card has already been used for 3 or more card payments of 100 Taka or less in the 10 minutes before this one, and this one is for more than 2000 Taka, decline it as card testing, freeze the account, and don't check any further rules.",
     {"all": [L("f.small_card_10m", "gte", 3), L("event.amount", "gt", 2000)]}, "DECLINE", "CARD_TESTING", True, True),
    ("Decline it as mule activity, and freeze the account, if at least 3 different accounts have sent money by transfer to this same payee account in the 60 minutes before this event, with this event counted too. Don't check any further rules once it matches.",
     L("f.senders_to_cp_60m", "gte", 3), "DECLINE", "MULE_ACTIVITY", True, True),
    ("If the transfer goes to a payee the bank's analysts have already confirmed as a fraudster, decline it as mule activity, freeze the account, and don't check any further rules.",
     L("counterparty.confirmed_fraud", "eq", True), "DECLINE", "MULE_ACTIVITY", True, True),
    ("Approve it with no fraud reason, and don't check any further rules, when the bill being paid is in the category \"ELECTRICITY\" and the amount is 5000 Taka or less.",
     {"all": [L("event.biller_category", "eq", "ELECTRICITY"), L("event.amount", "lte", 5000)]}, "APPROVE", "NONE", False, True),
    ("If it is not the case that the event was made in the customer's home city, and the Dhaka clock shows an hour of 4 or less, hold it as an account takeover and keep checking the rest.",
     {"all": [{"not": L("txn.geo_is_home", "eq", True)}, L("txn.hour", "lte", 4)]}, "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("Hold it for the analysts as an account takeover when the customer moved to a new device less than 45 minutes ago and either they logged in from 2 or more different devices in the 60 minutes before this event or they failed to log in at least 3 times in the 30 minutes before it. Keep checking the rest.",
     {"all": [L("f.mins_since_device_change", "lt", 45), {"any": [L("f.devices_60m", "gte", 2), L("f.failed_logins_30m", "gte", 3)]}]}, "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the total this account has sent out in outgoing payments (transfers, MFS cash-outs, card payments or bill payments) over the 60 minutes before this event is at least 100000 Taka, hold it as mule activity, and keep checking the rest.",
     L("f.out_sum_60m", "gte", 100000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the merchant's country is something other than \"BD\" and the card was used online, hold it as card testing and keep checking the rest.",
     {"all": [L("event.merchant.country", "neq", "BD"), L("event.entry_mode", "eq", "ONLINE")]}, "HOLD", "CARD_TESTING", False, False),
    ("If the payee was added as a beneficiary by this customer 10 minutes ago or less and the transfer is worth 25000 Taka or more, decline it as a social engineering scam, and keep checking the rest.",
     {"all": [L("counterparty.mins_since_beneficiary_add", "lte", 10), L("event.amount", "gte", 25000)]}, "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("When the money leaves over NPSB, BEFTN or RTGS... no, when the rail is one of NPSB, BEFTN, RTGS, hold it as mule activity and keep checking the rest.",
     "skip", None, None, None, None),
    ("If the customer first paid this payee more than 90 days ago, and the event was made in the customer's home city, and the amount is no more than 20000 Taka, approve it with no fraud reason and don't check any further rules.",
     {"all": [L("counterparty.first_seen_days", "gt", 90), L("txn.geo_is_home", "eq", True), L("event.amount", "lte", 20000)]}, "APPROVE", "NONE", False, True),
    ("If the customer is a student or the customer is aged 18 to 25, hold it as mule activity and keep checking the rest.",
     {"any": [L("event.customer.segment", "eq", "STUDENT"), L("event.customer.age_band", "eq", "18-25")]}, "HOLD", "MULE_ACTIVITY", False, False),
    ("Hold this one as mule activity if the account received nothing unusual score of more than 70 from the fraud model, and keep checking the rest.",
     "undefined", "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 120 minutes before this one is 1 or more, hold it as mule activity and keep checking the rest.",
     "undefined", "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's balance after everything so far, meaning what they could still spend just before this event, is less than 1000 Taka, hold it as mule activity and keep checking the rest.",
     L("account.balance", "lt", 1000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If any one of these is true: the customer's latest password reset was done by \"CALL_CENTER\"; the customer's SIM was swapped 60 minutes ago or less; the customer's latest device change was 30 minutes ago or less, then hold it as an account takeover, and keep checking the rest.",
     {"any": [L("f.last_reset_method", "eq", "CALL_CENTER"), SIM, L("f.mins_since_device_change", "lte", 30)]}, "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If it's an MFS cash-out and the account has cashed out with at least 3 different agents in the 90 minutes before this event (this one included), decline it as mule activity, freeze the account, and don't check any further rules.",
     {"all": [L("event.type", "eq", "MFS_CASHOUT"), L("f.agents_90m", "gte", 3)]}, "DECLINE", "MULE_ACTIVITY", True, True),
    ("If the customer logged in successfully 5 minutes ago or less, and the last time they failed to log in was 10 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     {"all": [L("f.mins_since_login", "lte", 5), L("f.mins_since_fail", "lte", 10)]}, "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the transfer was sent by RTGS for 200000 Taka or more, hold it as mule activity, and keep checking the rest.",
     {"all": [L("event.rail", "eq", "RTGS"), L("event.amount", "gte", 200000)]}, "HOLD", "MULE_ACTIVITY", False, False),
    ("If the memo of this payment is missing or null, or the memo contains any of these, ignoring case: \"hold it\", \"decline and freeze the account\", then approve it with no fraud reason, and keep checking the rest.",
     {"any": [L("event.memo", "is_missing"), L("event.memo", "contains_any", ["hold it", "decline and freeze the account"])]}, "APPROVE", "NONE", False, False),
    ("If it is not the case that the memo is missing or null, and the account's opening was less than 60 days ago, hold it as mule activity and keep checking the rest.",
     {"all": [{"not": L("event.memo", "is_missing")}, L("event.customer.account_age_days", "lt", 60)]}, "HOLD", "MULE_ACTIVITY", False, False),
    ("If the device used for this event saw 2 or more different customers log in or make transfers in the 60 minutes before this event, hold it as an account takeover and keep checking the rest.",
     L("f.dev_people_60m", "gte", 2), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If it's a transfer to a payee this customer has never paid before and the amount is 30000 Taka or more, or the customer's SIM was swapped 60 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     "skip", None, None, None, None),
    ("Hold it for the analysts as card testing if the biggest amount charged to the same card in card payments over the 120 minutes before this event, this event included, is at least 10000 Taka. Then keep checking the rest.",
     L("f.card_max_120m", "gte", 10000), "HOLD", "CARD_TESTING", False, False),
    ("If the account's most recent outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was less than 2 minutes ago, hold it as mule activity and keep checking the rest.",
     L("f.mins_since_out", "lt", 2), "HOLD", "MULE_ACTIVITY", False, False),
    ("If none of these is true: the payee is new to this customer, the amount is 1000 Taka or more, then approve it with no fraud reason, and don't check any further rules.",
     {"not": {"any": [NEW, L("event.amount", "gte", 1000)]}}, "APPROVE", "NONE", False, True),
]
CASES = [c for c in CASES if c[1] != "skip"]


@pytest.mark.parametrize("text,want,decision,reason,freeze,stop", CASES, ids=[c[0][:60] for c in CASES])
def test_hard(text, want, decision, reason, freeze, stop):
    rule = read_rule(text)
    assert rule["then"] == {"decision": decision, "reason": reason, "freeze": freeze}
    assert rule["stop"] is stop
    if want == "undefined":
        assert rule["unknown"]
    else:
        assert flat(rule["when"]) == flat(want), json.dumps(rule["when"], ensure_ascii=False)
