"""Phrases from the second review: what the keyword table has, and what it does not have."""
import json
from pathlib import Path

import pytest

from app.rule_reader import read_rule

from .test_rules_hard import L, flat

DATA = json.loads((Path(__file__).parent / "review_phrases.json").read_text(encoding="utf-8"))
FRAMES = ["If {}, hold it as mule activity and keep checking the rest.",
          "Hold it as mule activity when {}. Either way, keep checking the rest.",
          "If {}, hold it as mule activity, and keep checking the rest in either case.",
          "For any payment where {}: hold it as mule activity, and keep checking the rest."]


@pytest.mark.parametrize("phrase,want", DATA["defined"])
def test_defined_phrase(phrase, want):
    for frame in FRAMES:
        assert flat(read_rule(frame.format(phrase))["when"]) == flat(want), frame


@pytest.mark.parametrize("phrase", DATA["undefined"])
def test_undefined_phrase_is_missing_not_a_near_match(phrase):
    for frame in FRAMES[:3]:
        assert read_rule(frame.format(phrase))["when"]["fact"].startswith("undefined."), frame


def test_groups_said_to_be_empty_are_kept():
    never = "If any one of an empty list of conditions is met, which is never true, hold it as mule activity and keep checking the rest."
    always = "If all of an empty list of conditions are met, which is always true, hold it as mule activity and keep checking the rest."
    assert read_rule(never)["when"] == {"any": []}
    assert read_rule(always)["when"] == {"all": []}


def test_several_conditions_before_a_colon():
    got = read_rule("For any payment where the amount is 50000 Taka or more and the customer's SIM was swapped 60 minutes ago or less: "
                    "decline it as an account takeover, freeze the account, and don't check any further rules.")
    assert flat(got["when"]) == flat({"all": [L("event.amount", "gte", 50000), L("f.mins_since_sim_swap", "lte", 60)]})
