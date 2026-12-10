"""Rules written to break the reader: several facts in one breath, closing sentences, ranges, odd word order."""
import json
from pathlib import Path

import pytest

from app.rule_reader import read_rule

CASES = json.loads((Path(__file__).parent / "attack_rules.json").read_text(encoding="utf-8"))


def same_meaning(cond):
    """Nested all / any flattened and unordered, so only the meaning is compared."""
    for kind in ("all", "any"):
        if kind in cond:
            flat = set()
            for child in map(same_meaning, cond[kind]):
                flat |= child[1] if child[0] == kind else {child}
            return next(iter(flat)) if len(flat) == 1 else (kind, frozenset(flat))
    if "not" in cond:
        return "not", same_meaning(cond["not"])
    value = None if cond["op"] == "is_missing" else json.dumps(cond.get("value"))
    return cond["fact"], cond["op"], value


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["text"][:80])
def test_attack(case):
    rule = read_rule(case["text"])
    assert same_meaning(rule["when"]) == same_meaning(case["when"])
    then = rule["then"]
    assert [then["decision"], then["reason"], then["freeze"], rule["stop"]] == case["then"]
