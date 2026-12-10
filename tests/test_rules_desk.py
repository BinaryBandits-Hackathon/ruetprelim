"""Rules written by hand from the PDF alone, before looking at what the reader knew."""
import json
from pathlib import Path

import pytest

from app.rule_reader import read_rule

from .test_rules_hard import flat

CASES = json.loads((Path(__file__).parent / "desk_rules.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("text,when,decision,reason,freeze,stop", CASES)
def test_desk(text, when, decision, reason, freeze, stop):
    got = read_rule(text)
    assert got["then"] == {"decision": decision, "reason": reason, "freeze": freeze}
    assert got["stop"] is stop
    if when == "undef":
        assert got["unknown"]
    else:
        assert flat(got["when"]) == flat(when)


def test_a_lost_condition_never_matches_everything():
    got = read_rule("If hmm, decline it as mule activity, freeze the account, and don't check any further rules.")
    assert got["when"] != {"all": []}
