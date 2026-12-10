"""Vocabulary: many ways to name the same keyword."""
import pytest

from app.rule_reader import read_rule

O = "(transfers, MFS cash-outs, card payments or bill payments)"
W = {
    "f.out_count_10m": [f"3 or more outgoing payments {O} have already gone out of this account in the 10 minutes before this one",
                        f"in the 10 minutes before this event, the same account made 3 or more outgoing payments {O}",
                        f"the same account has 3 or more earlier outgoing payments {O} in the 10 minutes before this event",
                        "the count of transfers, MFS cash-outs, card payments and bill payments from this account during the 10 minutes before this one is at least 3",
                        f"the customer's account has been used for 3 or more outgoing payments {O} in the last 10 minutes before this one"],
    "f.out_sum_30m": [f"more than 3 Taka in total left this account through outgoing payments {O} in the 30 minutes before this one".replace("more than 3", "3 Taka or more").replace("3 Taka or more Taka", "3 Taka or more"),
                      f"outgoing payments {O} from the same account total 3 Taka or more in the 30 minutes before this one, not counting this one",
                      f"the account has already moved at least 3 Taka out in outgoing payments {O} in the 30 minutes before this one"],
    "f.out_sum_30m_inc": [f"outgoing payments {O} from the same account in the 30 minutes before this one, together with this one, total 3 Taka or more",
                          f"the combined amount of this event and the account's earlier outgoing payments {O} in the 30 minutes before it is at least 3 Taka",
                          f"the sum of the account's outgoing payments {O} in the 30 minutes before this event, this event included, is at least 3"],
    "f.out_new_sum_90m": ["the account's transfers to new payees in the 90 minutes before this one total at least 3 Taka",
                          "the account has sent 3 Taka or more in transfers to first-time payees in the 90 minutes before this one"],
    "f.senders_to_cp_60m": ["this payee account has received transfers from 3 or more different accounts in the 60 minutes before this event, counting the current one",
                            "the number of different accounts sending transfers to this payee in the 60 minutes before this event, this transfer included, is at least 3"],
    "f.payers_60m": ["this payee account has received transfers from 3 or more different accounts in the 60 minutes before this event, leaving this one out",
                     "at least 3 different senders have made transfers to this payee in the 60 minutes before this one, without counting this one"],
    "f.cp_senders_30m": ["the payee got transfers from at least 3 different sender accounts in the 30 minutes before this one, counting this one as well"],
    "f.agents_90m": ["the account used at least 3 different MFS agents for cash-outs in the 90 minutes before this event, the current one counted",
                     "MFS cash-outs from this account went through at least 3 different agents in the 90 minutes before this one, including this one"],
    "f.dev_people_60m": ["3 or more different customers have used this device for logins or transfers in the 60 minutes before this one",
                         "the same device was used by at least 3 different customers to log in or make transfers in the 60 minutes before this event"],
    "f.devices_60m": ["the customer used 3 or more different devices to log in during the 60 minutes before this one",
                      "the customer's logins in the 60 minutes before this event came from at least 3 different devices"],
    "f.dev_fail_30m": ["this device has seen 3 or more failed logins in the 30 minutes before this event",
                       "logins from the same device failed at least 3 times in the 30 minutes before this one"],
    "f.dev_big_60m": ["at least 3 transfers or MFS cash-outs of 10000 Taka or more were made from the same device in the 60 minutes before this one",
                      "this device already made 3 or more transfers or MFS cash-outs of at least 10000 Taka each in the 60 minutes before this event"],
    "f.failed_logins_30m": ["the customer's login attempts failed 3 or more times in the 30 minutes before this one",
                            "3 or more logins by the customer failed in the 30 minutes before this one",
                            "the customer tried and failed to log in at least 3 times in the 30 minutes before this event"],
    "f.card_count_10m": ["the card has been charged 3 or more times in card payments in the 10 minutes before this one",
                         "there have been at least 3 earlier card payments on the same card in the 10 minutes before this event"],
    "f.small_card_10m": ["at least 3 small card payments, each of 100 Taka or less, were made with the same card in the 10 minutes before this one",
                         "the same card had 3 or more card payments of no more than 100 Taka in the 10 minutes before this event"],
    "f.card_max_30m": ["the largest amount paid with the same card in card payments in the 30 minutes before this one is at least 3 Taka",
                       "the highest card payment on this card in the 30 minutes before this event, not counting this one, is 3 Taka or more"],
    "f.tr_max_60m": ["the largest transfer this account made in the 60 minutes before this one is at least 3 Taka"],
    "f.cash_max_45m": ["the largest amount this account cashed out through an MFS agent in the 45 minutes before this one is at least 3 Taka"],
    "f.cash_count_60m": ["the customer has cashed out through MFS agents 3 or more times in the 60 minutes before this one"],
    "f.cashouts_10m": ["there were at least 3 MFS cash-outs from the same account in the 10 minutes before this one"],
    "f.bills_20m": ["the account has paid at least 3 bills in the 20 minutes before this one"],
    "f.cust_amt_60m": ["the amounts of the customer's transfers and logins in the 60 minutes before this one add up to at least 3 Taka"],
    "f.mins_since_sim_swap": ["at least 3 minutes have gone by since the customer's SIM card was replaced", "the customer's most recent SIM swap happened 3 or more minutes ago",
                              "it has been 3 minutes or more since the customer's latest SIM swap", "the number of minutes since the customer's last SIM swap is at least 3"],
    "f.mins_since_reset": ["the customer's latest password reset was at least 3 minutes ago", "the customer last reset their password 3 or more minutes ago"],
    "f.mins_since_device_change": ["the customer changed devices 3 or more minutes ago", "the account was moved to a new device at least 3 minutes ago",
                                   "at least 3 minutes have passed since the customer last changed their device"],
    "f.mins_since_fail": ["the customer's most recent failed login was 3 or more minutes ago", "the customer last failed to log in 3 minutes ago or more"],
    "f.mins_since_login": ["the customer last logged in successfully at least 3 minutes ago", "the customer's last login that worked was 3 or more minutes ago"],
    "f.mins_since_out": [f"the account's previous outgoing payment (transfer, MFS cash-out, card payment or bill payment) was 3 minutes ago or more"],
    "counterparty.mins_since_beneficiary_add": ["the customer saved this payee as a beneficiary at least 3 minutes ago",
                                                "at least 3 minutes have passed since this customer last added this payee as a beneficiary"],
    "counterparty.first_seen_days": ["the customer's first payment to this payee was 3 or more days ago", "it has been at least 3 days since the customer first paid this payee",
                                     "the number of days since the customer first paid this payee is at least 3"],
    "event.customer.account_age_days": ["the customer's account is 3 days old or more", "the customer opened their account at least 3 days ago", "the account has been open for at least 3 days"],
    "event.customer.last_active_days": ["the customer had not been active for at least 3 days before tonight", "the customer's last activity before tonight was 3 or more days ago",
                                        "it has been at least 3 days since the customer was last active before tonight"],
    "event.customer.avg_monthly_out": ["the customer usually sends out at least 3 Taka a month on average", "on average the customer's monthly outgoing amount is 3 Taka or more"],
    "txn.hour": ["the event happened when a clock in Dhaka showed hour 3 or more", "the hour in Dhaka when it happened is at least 3", "the Dhaka hour is 3 or more"],
    "txn.amount_pct_of_monthly_avg": ["the amount as a percentage of the customer's average monthly outgoing amount is at least 3", "the amount comes to 3% or more of the customer's monthly average"],
    "account.balance": ["the account has at least 3 Taka available just before this event", "the customer could still spend at least 3 Taka from the account just before this event",
                        "the money left in the account just before this event is 3 Taka or more", "the account's balance before this payment is 3 Taka or more"],
    "event.amount": ["at least 3 Taka is being moved", "the payment is for 3 Taka or more", "this payment is worth at least 3 Taka", "it is for 3 Taka or more", "the sum being sent is at least 3 Taka"],
}

BOOLS = {
    ("counterparty.is_new", True): ["the customer has never sent money to this payee before", "this is the customer's first transfer to this payee", "the payee is new",
                                    "the customer is paying this payee for the first time", "it goes to a payee the customer has never paid before", "the customer hasn't paid this payee before",
                                    "whether it's a transfer to a payee this customer has never paid before is true"],
    ("counterparty.is_new", False): ["it's a transfer to a payee this customer has paid before", "whether the payee is new to the customer is false"],
    ("txn.geo_is_home", True): ["it was made from the customer's home city or district", "the event took place in the customer's usual city"],
    ("txn.geo_is_home", False): ["it was made outside the customer's home city", "the event was made somewhere other than the customer's usual city or district",
                                 "it was made away from the customer's home district", "the place it was made is not the customer's home city"],
    ("counterparty.confirmed_fraud", True): ["the payee is a confirmed fraudster", "the payee has been confirmed by the bank's analysts as a fraudster",
                                             "whether the analysts have confirmed this payee as a fraudster is true"],
    ("counterparty.confirmed_fraud", False): ["the payee has not been confirmed as a fraudster by the bank's analysts"],
    ("event.entry_mode", "ONLINE"): ["the card payment was made online", "it's an online card payment"],
    ("event.entry_mode", "POS"): ["the card payment was made at a point of sale"],
    ("event.rail", "INTERNAL"): ["it's an internal transfer", "the transfer stays inside the bank on the internal rail"],
    ("event.rail", "BEFTN"): ["the transfer goes over BEFTN", "the rail is BEFTN", "it's a BEFTN transfer"],
    ("event.customer.segment", "EXPAT_FAMILY"): ["the customer belongs to an expat family", "it's an expat family customer"],
    ("event.customer.segment", "GENERAL"): ["the customer is in the general segment"],
    ("event.customer.age_band", "60+"): ["the customer is 60 or older", "the customer's age band is 60+", "the customer is in the 60 or more age band"],
    ("event.customer.age_band", "46-59"): ["the customer is between 46 and 59 years old", "the customer is aged 46-59"],
    ("event.type", "BILL_PAY"): ["it's a bill payment", "the event is a bill payment", "this is a bill payment"],
    ("event.type", "TRANSFER"): ["it's a transfer", "the event type is transfer", "the payment is a transfer"],
}
END = ", hold it as mule activity and keep checking the rest."


@pytest.mark.parametrize("fact,phrase", [(f, p) for f, ps in W.items() for p in ps])
def test_numbers(fact, phrase):
    got = read_rule("If " + phrase + END)["when"]
    assert got == {"fact": fact, "op": "gte", "value": 3}, got


@pytest.mark.parametrize("fact,value,phrase", [(f, v, p) for (f, v), ps in BOOLS.items() for p in ps])
def test_plain_values(fact, value, phrase):
    got = read_rule("If " + phrase + END)["when"]
    if "all" in got:      # "an online card payment" may also name the type
        got = [c for c in got["all"] if c["fact"] == fact][0]
    assert got == {"fact": fact, "op": "eq", "value": value}, got
