"""Step 1 of every request: is the event well formed? (Problem Statement 7 and 8.4)

`validate` returns a clean copy of the event that holds ONLY the fields the
contract lists for its type. Unlisted fields are dropped, so they can never
leak into a rule or a feature.
"""
import json
import re
from datetime import date, datetime


class ApiError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00", re.ASCII)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)


def missing():
    return ApiError(400, "MISSING_FIELD")


def invalid():
    return ApiError(400, "INVALID_FIELD")


# --- checks for a single value; each returns the value or raises -----------
def string(v):
    if not isinstance(v, str):
        raise invalid()
    return v


def ident(v):
    if not isinstance(v, str) or not v:
        raise invalid()
    return v


def boolean(v):
    if not isinstance(v, bool):
        raise invalid()
    return v


def integer(minimum=None):
    def check(v):
        # In Python True is an int, so booleans must be refused explicitly.
        if isinstance(v, bool) or not isinstance(v, int):
            raise invalid()
        if minimum is not None and v < minimum:
            raise invalid()
        return v
    return check


def enum(*allowed):
    def check(v):
        if not isinstance(v, str) or v not in allowed:
            raise invalid()
        return v
    return check


def timestamp(v):
    if not isinstance(v, str) or not TS_RE.fullmatch(v):
        raise invalid()
    try:
        datetime.fromisoformat(v)
    except ValueError:
        raise invalid()
    return v


def calendar_date(v):
    if not isinstance(v, str) or not DATE_RE.fullmatch(v):
        raise invalid()
    try:
        date.fromisoformat(v)
    except ValueError:
        raise invalid()
    return v


def block(fields, nullable=()):
    """An object with required `fields`. Keys in `nullable` must exist but may be null."""
    def check(v):
        if not isinstance(v, dict):
            raise invalid()
        out = {}
        for name, rule in fields.items():
            if name not in v:
                raise missing()
            if v[name] is None:
                if name in nullable:
                    out[name] = None
                    continue
                raise missing()
            out[name] = rule(v[name])
        return out
    return check


def list_of(rule):
    def check(v):
        if not isinstance(v, list):
            raise invalid()
        return [rule(x) for x in v]
    return check


DECISION = enum("APPROVE", "HOLD", "DECLINE")
REASON = enum("ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM",
              "CARD_TESTING", "DORMANT_REACTIVATION", "NONE")

RULESET = block({
    "version": string,
    "default": block({"decision": DECISION, "reason": REASON}),
    "rules": list_of(block({"id": string, "priority": integer(),
                            "enabled": boolean, "text": string})),
})

CUSTOMER = block({
    "id": ident,
    "segment": enum("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
    "age_band": enum("18-25", "26-35", "36-45", "46-59", "60+"),
    "account_age_days": integer(0),
    "last_active_days": integer(0),
    "avg_monthly_out": integer(0),
    "home_geo": string,
})

COUNTERPARTY = block({"account_id": ident, "bank": string, "name": string,
                      "first_seen": calendar_date}, nullable=("first_seen",))

CONFIG = block({
    "night_start": timestamp,
    "night_end": timestamp,
    "hold_capacity_per_hour": integer(0),
    "gap_timeout_ms": integer(0),
    "accounts": list_of(block({"account_id": ident, "customer_id": ident,
                               "balance": integer(0)})),
    "rules": RULESET,
})

AMOUNT = integer(1)
MONEY = {"customer": CUSTOMER, "account_id": ident, "amount": AMOUNT}

TYPES = {
    "ANALYST_VERDICT": {"ref_seq": integer(1), "verdict": enum("FRAUD", "LEGIT")},
    "BENEFICIARY_ADD": {"customer": CUSTOMER,
                        "beneficiary": block({"account_id": ident, "bank": string, "name": string})},
    "BILL_PAY": {**MONEY, "biller_category": string},
    "CARD_TXN": {**MONEY, "card_id": ident,
                 "merchant": block({"id": string, "category": string, "country": string}),
                 "entry_mode": enum("ONLINE", "POS")},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": string, "new_device_id": string},
    "LOGIN": {"customer": CUSTOMER, "device_id": string, "geo": string, "success": boolean},
    "MFS_CASHOUT": {**MONEY, "agent_id": string, "geo": string, "memo": string},
    "PASSWORD_RESET": {"customer": CUSTOMER, "device_id": string, "method": string},
    "REMITTANCE_IN": {**MONEY, "source_country": string},
    "RULES_UPDATE": {"rules": RULESET},
    "SALARY_CREDIT": {**MONEY, "source": string},
    "SESSION_END": {},
    "SESSION_START": {"config": CONFIG},
    "SIM_SWAP": {"customer": CUSTOMER},
    "TRANSFER": {**MONEY, "rail": enum("NPSB", "BEFTN", "RTGS", "INTERNAL"),
                 "device_id": string, "geo": string, "counterparty": COUNTERPARTY,
                 "memo": string},
}

MONEY_IN = {"SALARY_CREDIT", "REMITTANCE_IN"}
MONEY_OUT = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
ENVELOPE = {"session_id": ident, "seq": integer(1), "type": string,
            "ts": timestamp, "received_at": timestamp}


def _no_constants(_):
    raise ValueError("NaN and Infinity are not JSON")


def parse_body(raw):
    try:
        body = json.loads(raw.decode("utf-8"), parse_constant=_no_constants)
    except (ValueError, RecursionError):
        raise ApiError(400, "MALFORMED_JSON")
    if not isinstance(body, dict):
        raise ApiError(400, "MALFORMED_JSON")
    return body


def validate(body):
    """Checks everything that does not need the night's state."""
    event = {}
    for name, rule in ENVELOPE.items():
        if body.get(name) is None:
            raise missing()
        event[name] = rule(body[name])
    fields = TYPES.get(event["type"])
    if fields is None:
        raise ApiError(400, "UNKNOWN_TYPE")
    for name, rule in fields.items():
        if body.get(name) is None:
            if name == "memo":       # the only optional field
                continue
            raise missing()
        event[name] = rule(body[name])
    if event["type"] == "SESSION_START" and event["seq"] != 1:
        raise invalid()
    return event


def check_accounts(event, accounts):
    if event["type"] in MONEY_IN or event["type"] in MONEY_OUT:
        if event["account_id"] not in accounts:
            raise ApiError(400, "UNKNOWN_ACCOUNT")
        if event.get("rail") == "INTERNAL" and event["counterparty"]["account_id"] not in accounts:
            raise ApiError(400, "UNKNOWN_ACCOUNT")


def fingerprint(event):
    """Same payload <=> same fingerprint, whatever the key order. Takes the clean event from `validate`.

    Organizers' ruling (Discord, 10 December 2026): a duplicate may have another received_at.
    Unlisted fields are already gone, as they are to be ignored (Problem Statement 7.2).
    """
    payload = {name: value for name, value in event.items() if name != "received_at"}
    return json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
