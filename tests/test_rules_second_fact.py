"""A second condition right after a complete one must never be swallowed or lost."""
import pytest

from app.rule_reader import read_rule

from .test_rules_hard import flat

W = "in the {} minutes before this one"
SMALL = ("the same card made 3 or more card payments of 100 Taka or less " + W.format(10), ("f.small_card_10m", "gte", 3))
FAILED = ("the customer failed to log in 3 or more times " + W.format(30), ("f.failed_logins_30m", "gte", 3))
CASH = ("this account made at least 2 MFS cash-outs " + W.format(10), ("f.cashouts_10m", "gte", 2))
OUT = ("the total of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account "
       "in the 30 minutes before this one, counting this one, is at least 80000 Taka", ("f.out_sum_30m_inc", "gte", 80000))
AMOUNT = [("this payment is 5000 Taka or more", ("event.amount", "gte", 5000)),
          ("this payment is more than 5000", ("event.amount", "gt", 5000)),
          ("this transfer is at least 5000 Taka", ("event.amount", "gte", 5000)),
          ("the payment is no more than 100 Taka", ("event.amount", "lte", 100))]
RESET = ('the customer\'s latest password reset was done by "CALL_CENTER"', ("f.last_reset_method", "eq", "CALL_CENTER"))
AGO = [(f"{it} {n}", ("f.mins_since_reset", op, 45))
       for it in ("it happened", "it was", "that was done", "it took place")
       for n, op in (("45 minutes ago or less", "lte"), ("no more than 45 minutes ago", "lte"), ("more than 45 minutes ago", "gt"))]
PAIRS = [(a, b) for a in (SMALL, FAILED, CASH, OUT) for b in AMOUNT] + [(RESET, b) for b in AGO]


def leaf(x):
    return dict(zip(("fact", "op", "value"), x))


@pytest.mark.parametrize("shape", ["If {}, and {}, hold it as card testing, and keep checking the rest.",
                                   "If {} and {}, hold it as card testing, and keep checking the rest.",
                                   "Hold it as card testing when both {} and {}. Keep checking the rest."])
@pytest.mark.parametrize("first,second", PAIRS)
def test_both_facts_survive(shape, first, second):
    got = read_rule(shape.format(first[0], second[0]))
    assert not got["unknown"]
    assert flat(got["when"]) == flat({"all": [leaf(first[1]), leaf(second[1])]})
