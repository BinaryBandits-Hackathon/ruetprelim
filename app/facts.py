"""Every fact and feature of the keyword table (Rule Language, section 2).

Features are described as data, one row each, so a row can be compared with
the PDF at a glance. None always means "missing".
"""
from datetime import date

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")


def path(event, dotted):
    value = event
    for part in dotted.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def failed(e):
    return e.get("success") is False


def worked(e):
    return e.get("success") is True


def new_payee(e):
    return path(e, "counterparty.first_seen") is None


ACC, CUS, CARD, DEV, PAYEE = ("account_id", "customer.id", "card_id",
                              "device_id", "counterparty.account_id")

# name: (measure, event types, key, window minutes, filter, measured field, current event counts)
FEATURES = {
    "f.agents_90m": ("distinct", ("MFS_CASHOUT",), ACC, 90, None, "agent_id", True),
    "f.bills_20m": ("count", ("BILL_PAY",), ACC, 20, None, None, False),
    "f.card_30m": ("count", ("CARD_TXN",), CARD, 30, None, None, False),
    "f.card_cnt_5m": ("count", ("CARD_TXN",), CARD, 5, None, None, False),
    "f.card_count_10m": ("count", ("CARD_TXN",), CARD, 10, None, None, False),
    "f.card_max_120m": ("max", ("CARD_TXN",), CARD, 120, None, "amount", True),
    "f.card_max_30m": ("max", ("CARD_TXN",), CARD, 30, None, "amount", False),
    "f.card_txn_15m": ("count", ("CARD_TXN",), CARD, 15, None, None, False),
    "f.cash_count_60m": ("count", ("MFS_CASHOUT",), CUS, 60, None, None, False),
    "f.cash_max_45m": ("max", ("MFS_CASHOUT",), ACC, 45, None, "amount", False),
    "f.cashouts_10m": ("count", ("MFS_CASHOUT",), ACC, 10, None, None, False),
    "f.cp_senders_30m": ("distinct", ("TRANSFER",), PAYEE, 30, None, "account_id", True),
    "f.cust_amt_60m": ("sum", ("TRANSFER", "LOGIN"), CUS, 60, None, "amount", False),
    "f.dev_big_60m": ("count", ("TRANSFER", "MFS_CASHOUT"), DEV, 60,
                      lambda e: e["amount"] >= 10000, None, False),
    "f.dev_fail_30m": ("count", ("LOGIN",), DEV, 30, failed, None, False),
    "f.dev_people_60m": ("distinct", ("LOGIN", "TRANSFER"), DEV, 60, None, "customer.id", False),
    "f.devices_60m": ("distinct", ("LOGIN",), CUS, 60, None, "device_id", False),
    "f.failed_25m": ("count", ("LOGIN",), CUS, 25, failed, None, False),
    "f.last_memo": ("last", ("TRANSFER",), ACC, None, None, "memo", False),
    "f.last_out_memo": ("last", ("TRANSFER", "MFS_CASHOUT"), ACC, None, None, "memo", False),
    "f.last_reset_method": ("last", ("PASSWORD_RESET",), CUS, None, None, "method", False),
    "f.new_device": ("last", ("DEVICE_CHANGE",), CUS, None, None, "new_device_id", False),
    "f.mins_since_device_change": ("since", ("DEVICE_CHANGE",), CUS, None, None, None, False),
    "f.mins_since_fail": ("since", ("LOGIN",), CUS, None, failed, None, False),
    "f.mins_since_login": ("since", ("LOGIN",), CUS, None, worked, None, False),
    "f.mins_since_out": ("since", OUT, ACC, None, None, None, False),
    "f.mins_since_reset": ("since", ("PASSWORD_RESET",), CUS, None, None, None, False),
    "f.mins_since_sim_swap": ("since", ("SIM_SWAP",), CUS, None, None, None, False),
    "f.out_cnt_60m": ("count", OUT, ACC, 60, None, None, False),
    "f.out_new_sum_90m": ("sum", ("TRANSFER",), ACC, 90, new_payee, "amount", False),
    "f.out_sum_30m_inc": ("sum", OUT, ACC, 30, None, "amount", True),
    "f.payers_60m": ("distinct", ("TRANSFER",), PAYEE, 60, None, "account_id", False),
    "f.senders_15m": ("distinct", ("TRANSFER",), PAYEE, 15, None, "account_id", True),
    "f.senders_to_cp_60m": ("distinct", ("TRANSFER",), PAYEE, 60, None, "account_id", True),
    "f.small_card_10m": ("count", ("CARD_TXN",), CARD, 10,
                         lambda e: e["amount"] <= 100, None, False),
    "f.tr_max_60m": ("max", ("TRANSFER",), ACC, 60, None, "amount", False),
}
for _n in (20, 30, 45, 60):
    FEATURES[f"f.failed_logins_{_n}m"] = ("count", ("LOGIN",), CUS, _n, failed, None, False)
for _n in (10, 15, 20, 25, 30):
    FEATURES[f"f.out_count_{_n}m"] = ("count", OUT, ACC, _n, None, None, False)
for _n in (15, 30, 60, 90):
    FEATURES[f"f.out_sum_{_n}m"] = ("sum", OUT, ACC, _n, None, "amount", False)


def feature(name, event, history):
    """`history` holds earlier processed events in seq order; each has its epoch second in "_t"."""
    measure, types, key, window, keep, field, include_current = FEATURES[name]
    wanted = path(event, key)
    if wanted is None:
        return None

    def qualifies(e):
        return e["type"] in types and path(e, key) == wanted and (keep is None or keep(e))

    now = event["_t"]
    if measure in ("last", "since"):
        for e in reversed(history):
            if qualifies(e):
                return path(e, field) if measure == "last" else (now - e["_t"]) // 60
        return None

    hits = [e for e in history if now - window * 60 <= e["_t"] <= now and qualifies(e)]
    if include_current and qualifies(event):
        hits.append(event)
    if measure == "count":
        return len(hits)
    values = [v for v in (path(e, field) for e in hits) if v is not None]
    if measure == "sum":
        return sum(values)
    if measure == "distinct":
        return len(set(values))
    return max(values) if values else None


# --- built-in facts ----------------------------------------------------------
def _balance(e, night):
    return night.balances[e["account_id"]]


def _hour(e, night):
    return int(e["ts"][11:13])      # ts is always +06:00, which is Dhaka time


def _geo_is_home(e, night):
    return e["geo"] == e["customer"]["home_geo"] if "geo" in e else None


def _pct(e, night):
    return e["amount"] * 100 // max(1, e["customer"]["avg_monthly_out"])


def _is_new(e, night):
    return e["counterparty"]["first_seen"] is None if e["type"] == "TRANSFER" else None


def _first_seen_days(e, night):
    first = path(e, "counterparty.first_seen")
    if first is None:
        return None
    return (date.fromisoformat(e["ts"][:10]) - date.fromisoformat(first)).days


def _confirmed_fraud(e, night):
    if e["type"] != "TRANSFER":
        return None
    return e["counterparty"]["account_id"] in night.fraud_payees


def _mins_since_add(e, night):
    if e["type"] != "TRANSFER":
        return None
    for past in reversed(night.history):
        if (past["type"] == "BENEFICIARY_ADD"
                and past["customer"]["id"] == e["customer"]["id"]
                and past["beneficiary"]["account_id"] == e["counterparty"]["account_id"]):
            return (e["_t"] - past["_t"]) // 60
    return None


BUILTINS = {
    "account.balance": _balance,
    "txn.hour": _hour,
    "txn.geo_is_home": _geo_is_home,
    "txn.amount_pct_of_monthly_avg": _pct,
    "counterparty.is_new": _is_new,
    "counterparty.first_seen_days": _first_seen_days,
    "counterparty.confirmed_fraud": _confirmed_fraud,
    "counterparty.mins_since_beneficiary_add": _mins_since_add,
}


def fact_value(name, event, night):
    """Value of any keyword for this event. Unknown names are missing."""
    if name.startswith("event."):
        return path(event, name[6:])
    if name in BUILTINS:
        return BUILTINS[name](event, night)
    if name in FEATURES:
        return feature(name, event, night.history)
    return None
