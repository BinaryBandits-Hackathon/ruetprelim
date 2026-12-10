"""Runs compiled rules exactly as Rule Language 1.2 - 1.5 describes."""
import unicodedata

from .facts import BUILTINS, FEATURES, fact_value

STRICTNESS = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def _is_number(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _same(a, b):
    """Equality with strict JSON types: true is not 1, and 1 is not "1"."""
    return type(a) is type(b) and a == b


def _fold(s):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).lower())


def compare(fact, op, value):
    if op == "is_missing":
        return fact is None
    if fact is None:
        return False
    if op in ("eq", "neq"):
        if type(fact) is not type(value):
            return False
        return (fact == value) == (op == "eq")
    if op in ("gt", "gte", "lt", "lte"):
        if not _is_number(fact) or not _is_number(value):
            return False
        return {"gt": fact > value, "gte": fact >= value,
                "lt": fact < value, "lte": fact <= value}[op]
    if op == "in":
        return any(_same(fact, v) for v in value)
    if op == "not_in":
        return not any(_same(fact, v) for v in value)
    if op == "contains_any":
        if not isinstance(fact, str):
            return False
        text = _fold(fact)
        return any(isinstance(v, str) and _fold(v) in text for v in value)
    return False


def holds(cond, get):
    if "all" in cond:
        return all(holds(c, get) for c in cond["all"])
    if "any" in cond:
        return any(holds(c, get) for c in cond["any"])
    if "not" in cond:
        return not holds(cond["not"], get)
    return compare(get(cond["fact"]), cond["op"], cond.get("value"))


def facts_read(cond, found):
    """Names of the features and built-in facts a condition reads, in order."""
    for group in ("all", "any"):
        for child in cond.get(group, ()):
            facts_read(child, found)
    if "not" in cond:
        facts_read(cond["not"], found)
    name = cond.get("fact")
    if name in BUILTINS or name in FEATURES:
        found.setdefault(name)
    return found


def combine(matched, default):
    """Several rules may match. This is the ONE place that decides what wins.

    Organizers' ruling (Discord, 10 December 2026): the strictest decision wins, DECLINE > HOLD > APPROVE,
    and only the matched rules with that decision give their reasons. They come in evaluation order, once each.
    """
    if not matched:
        return default["decision"], [default["reason"]]
    decision = max((r["then"]["decision"] for r in matched), key=STRICTNESS.get)
    reasons = list(dict.fromkeys(r["then"]["reason"] for r in matched
                                 if r["then"]["decision"] == decision and r["then"]["reason"] != "NONE"))
    return decision, reasons or ["NONE"]


class Ruleset:
    def __init__(self, default, rules):
        """`rules`: compiled rules, each also carrying its priority. Disabled ones are left out."""
        self.default = default
        self.rules = sorted(rules, key=lambda r: (r["priority"], r["id"]))
        self.reads = {}
        for rule in self.rules:
            facts_read(rule["when"], self.reads)

    def evaluate(self, event, night):
        cache = {}

        def get(name):
            if name not in cache:
                cache[name] = fact_value(name, event, night)
            return cache[name]

        facts = {name: get(name) for name in self.reads}
        matched = []
        for rule in self.rules:
            if holds(rule["when"], get):
                matched.append(rule)
                if rule["stop"]:
                    break
        decision, reasons = combine(matched, self.default)
        freeze = any(r["then"]["decision"] == "DECLINE" and r["then"]["freeze"] for r in matched)
        return decision, reasons, [r["id"] for r in matched], freeze, facts
