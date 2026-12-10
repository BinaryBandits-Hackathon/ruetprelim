"""Wordings found by an outside review: each one was misread before."""
import pytest

from app.rule_reader import read_rule

AMOUNT = {"fact": "event.amount", "op": "gte", "value": 50000}


@pytest.mark.parametrize("text", [
    "If the amount is 50000 Taka or more, hold it for the analysts as mule activity. Either way, keep checking the rest.",
    "If the amount is 50000 Taka or more, hold it for the analysts as mule activity. Keep checking the rest either way.",
    "If the amount is 50000 Taka or more, hold it for the analysts as mule activity. In either case, keep checking the rest.",
    "For any payment where the amount is 50000 Taka or more: hold it for the analysts as mule activity, and keep checking the rest.",
])
def test_outcome_words_do_not_open_a_group(text):
    got = read_rule(text)
    assert got["when"] == AMOUNT and not got["unknown"]


def when(phrase):
    return read_rule(f"If {phrase}, hold it as mule activity, and keep checking the rest.")


@pytest.mark.parametrize("phrase,op,value", [
    ("the customer's age band is something other than 60+", "neq", "60+"),
    ("the customer's age band is not equal to 60+", "neq", "60+"),
    ("the customer's age band is something other than 18-25", "neq", "18-25"),
    ("the customer's age band is something other than 26 to 35", "neq", "26-35"),
    ("the customer's age band is equal to 60+", "eq", "60+"),
])
def test_age_band_not_equal(phrase, op, value):
    assert when(phrase)["when"] == {"fact": "event.customer.age_band", "op": op, "value": value}


@pytest.mark.parametrize("phrase,op", [("is one of these", "in"), ("is none of these", "not_in")])
def test_customer_is_one_of_some_segments(phrase, op):
    assert when(f"the customer {phrase}: students, elderly customers")["when"] == {
        "fact": "event.customer.segment", "op": op, "value": ["STUDENT", "ELDERLY"]}


@pytest.mark.parametrize("phrase", [
    "the device's trust level is missing or null", "the customer's income is more than 50000 Taka",
    "the payee's account age is less than 30 days", "the customer's daily transfer limit is less than 50000 Taka",
    "the distance from the customer's home city is more than 100", "the device's age in days is less than 5"])
def test_things_the_table_does_not_define(phrase):
    assert when(phrase)["unknown"]
