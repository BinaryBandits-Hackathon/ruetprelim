"""Random rules, spoken in random ways that follow Rule Language 1.7, must come back unchanged."""
import random

import pytest

from app.facts import FEATURES
from app.rule_reader import read_rule
from tests.test_rules import LEAVES
from tests.test_rules_hard import flat

GOOD = [(p, w) for p, w in LEAVES if w]
SPOKEN = {"two": 2, "three": 3, "four": 4}


def make(rng, depth):
    roll = rng.random()
    if depth == 0 or roll < 0.35:
        return rng.choice(GOOD)
    if roll < 0.5:
        return ("not", make(rng, depth - 1))
    return (rng.choice(("all", "any")), [make(rng, depth - 1) for _ in range(rng.choice((2, 2, 3)))])


def meaning(node):
    if node[0] == "not":
        return {"not": meaning(node[1])}
    if node[0] in ("all", "any"):
        return {node[0]: [meaning(c) for c in node[1]]}
    return node[1]


def depth_of(node):
    if node[0] == "not":
        return depth_of(node[1])
    return 1 + max(map(depth_of, node[1])) if node[0] in ("all", "any") else 0


def say(node, rng, inner=False):
    if node[0] == "not":
        return rng.choice(("it is not the case that ", "it's not the case that ")) + say(node[1], rng, inner)
    if node[0] not in ("all", "any"):
        return node[0]
    kind, kids = node
    word = "and" if kind == "all" else "or"
    if len(kids) == 2 and (inner or rng.random() < 0.6):
        a, b = (say(k, rng, True) for k in kids)
        comma = "," if depth_of(node) > 1 else ""
        return f"{'both' if kind == 'all' else 'either'} {a}{comma} {word} {b}"
    n = {v: k for k, v in SPOKEN.items()}[len(kids)]
    head = rng.choice(("all of these are true:", "all of these:", f"all {n} of these hold:", f"{n} things are true:")
                      if kind == "all" else
                      ("any one of these is true:", "any one of these:", "at least one of these is true:", "any of these holds:"))
    sep = ";" if depth_of(node) > 1 else ","
    parts = [say(k, rng, True) for k in kids]
    return f"{head} " + f"{sep} ".join(parts[:-1]) + f"{sep} {word} {parts[-1]}"


FRAMES = ["If {c}, then hold it for the analysts as mule activity, and keep checking the rest.",
          "Hold it as mule activity if {c}. Keep checking the rest.",
          "Hold it for the analysts as mule activity, and keep checking the rest, when {c}.",
          "Whenever {c}, hold it as mule activity and keep checking the rest."]


def one(seed, depth):
    rng = random.Random(seed)
    node = make(rng, depth)
    text = rng.choice(FRAMES).format(c=say(node, rng))
    return text, flat(read_rule(text)["when"]), flat(meaning(node))


@pytest.mark.parametrize("depth", (1, 2, 3))
def test_random_rules(depth):
    wrong = []
    for seed in range(1500):
        text, got, want = one(seed, depth)
        if got != want:
            wrong.append(text)
    assert not wrong, f"{len(wrong)} of 1500 wrong, e.g.\n" + "\n".join(sorted(wrong, key=len)[:4])


# The table's own sentences (Rule Language, section 2), used as they stand.
KIND = {"TRANSFER": "transfers", "MFS_CASHOUT": "MFS cash-outs", "CARD_TXN": "card payments", "BILL_PAY": "bill payments", "LOGIN": "logins"}
KEY = {"account_id": "account", "customer.id": "customer", "card_id": "card", "device_id": "device", "counterparty.account_id": "payee account"}
VALUE = {"agent_id": "agents", "account_id": "accounts", "customer.id": "customers", "device_id": "devices"}


def definition(name):
    measure, types, key, window, _, field, current = FEATURES[name]
    if measure not in ("count", "sum", "max", "distinct"):
        return None
    names = [KIND[t] for t in types]
    kinds = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
    if len(types) == 4:
        kinds = f"outgoing payments ({kinds})"
    if "fail" in name:
        kinds = "failed logins"
    extra = {"f.dev_big_60m": " whose amount is at least 10000", "f.small_card_10m": " whose amount is at most 100",
             "f.out_new_sum_90m": " to payees this customer had never paid before"}.get(name, "")
    lead = {"count": f"number of earlier {kinds}", "sum": f"sum of the amounts of the earlier {kinds}",
            "max": f"largest amount among the earlier {kinds}",
            "distinct": f"number of different {VALUE.get(field)} among the earlier {kinds}"}[measure]
    same = {"card_id": "with", "device_id": "on", "counterparty.account_id": "to"}.get(key, "from")
    tail = rf", {'counting this event' if current else 'not counting this event'},"
    return f"the {lead} {same} the same {KEY[key]}{extra}, in the {window} minutes before this event{tail} is 7 or more"


@pytest.mark.parametrize("name", [n for n in FEATURES if definition(n)])
def test_table_wording(name):
    rule = read_rule(f"If {definition(name)}, hold it as mule activity and keep checking the rest.")
    assert rule["when"] == {"fact": name, "op": "gte", "value": 7}, definition(name)
