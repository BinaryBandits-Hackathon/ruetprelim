"""One simulated night: event order, ledger and the decision pipeline.

Everything runs on one asyncio event loop, and `_process` never awaits, so two
events of a night can never change its state at the same time.
"""
import asyncio
import logging
from datetime import datetime

from .engine import Ruleset
from .rule_reader import read_rule
from .validation import MONEY_IN, MONEY_OUT, ApiError, check_accounts

log = logging.getLogger("night_watch")
# We wait a little longer than the spec's gap timeout. Giving up on an event that is only late breaks the
# night, while waiting costs nothing: a late copy of a lost event comes at least 4 s after its slot was
# given up (Problem Statement 6.2), and an answer may take 8 s.
PATIENCE_S = 1.0     # added to the gap timeout
MAX_WAIT_S = 4.0     # never sit on an event longer than this for a gap
ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def compile_ruleset(ruleset):
    """A rule we cannot read is skipped: losing one rule beats losing the whole ruleset."""
    rules = []
    for raw in ruleset["rules"]:
        if not raw["enabled"]:
            continue
        try:
            compiled = read_rule(raw["text"])
        except Exception:
            log.exception("UNREADABLE RULE %s: %s", raw["id"], raw["text"])
            continue
        if compiled.pop("unknown"):
            log.warning("UNDEFINED PHRASE in %s: %s", raw["id"], raw["text"])
        rules.append({**compiled, "id": raw["id"], "priority": raw["priority"]})
    return Ruleset(ruleset["default"], rules)


class Night:
    def __init__(self, start):
        config = start["config"]
        self.gap = config["gap_timeout_ms"] / 1000
        self.capacity = config["hold_capacity_per_hour"]
        self.balances = {a["account_id"]: a["balance"] for a in config["accounts"]}
        self.ruleset = compile_ruleset(config["rules"])
        self.history = []
        self.by_seq = {}          # seq -> processed event
        self.open_holds = set()   # seqs whose money is still reserved
        self.holds_per_hour = {}
        self.frozen = set()
        self.fraud_payees = set()
        # ordering
        self.next_seq = 1
        self.received = {}        # seq -> (fingerprint, future with the answer)
        self.waiting = {}         # seq -> (event, arrival time)
        self.timer = None

    # --- ordering ----------------------------------------------------------
    async def submit(self, event, print_):
        seq = event["seq"]
        if seq in self.received:
            first_print, answer = self.received[seq]
            if first_print != print_:
                raise ApiError(409, "PAYLOAD_MISMATCH")
        else:
            check_accounts(event, self.balances)
            if seq < self.next_seq:
                raise ApiError(409, "STALE_SEQ")
            loop = asyncio.get_running_loop()
            answer = loop.create_future()
            self.received[seq] = (print_, answer)
            self.waiting[seq] = (event, loop.time())
            self._drain()
        # shield: one client hanging up must not cancel the answer for its duplicates
        return await asyncio.shield(answer)

    def _drain(self):
        """Process everything that is next in line, then set the clock for a gap, if any."""
        while self.next_seq in self.waiting:
            event, _ = self.waiting.pop(self.next_seq)
            self.next_seq += 1
            answer = self.received[event["seq"]][1]
            try:
                answer.set_result(self._process(event))
            except Exception as err:      # never leave a caller, or the night, hanging
                answer.set_exception(err)
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.waiting:
            # The gap timeout counts from the latest arrival: while a burst is still coming in
            # over a slow network, the missing event is probably on its way too.
            arrivals = [arrived for _, arrived in self.waiting.values()]
            wait = self.gap + PATIENCE_S
            deadline = min(max(arrivals) + wait, min(arrivals) + max(wait, MAX_WAIT_S))
            self.timer = asyncio.get_running_loop().call_at(deadline, self._give_up)

    def _give_up(self):
        """The missing events did not come in time: move on to the first one we have."""
        self.timer = None
        self.next_seq = min(self.waiting)
        self._drain()

    # --- processing --------------------------------------------------------
    def _process(self, event):
        event["_t"] = int(datetime.fromisoformat(event["ts"]).timestamp())
        kind = event["type"]
        if kind in MONEY_IN or kind in MONEY_OUT:
            response = self._money(event)
        else:
            response = ACK
            if kind == "RULES_UPDATE":
                self.ruleset = compile_ruleset(event["rules"])
            elif kind == "ANALYST_VERDICT":
                self._verdict(event)
        self.history.append(event)
        self.by_seq[event["seq"]] = event
        return response

    def _money(self, event):
        account, amount = event["account_id"], event["amount"]

        def answer(decision, reasons, why, matched=(), actions=(), facts=None):
            return {"decision": decision, "reason_codes": reasons, "matched_rules": list(matched),
                    "actions": list(actions), "balance_after": self.balances[account],
                    "facts": facts or {}, "explanation": why}

        # 1. money coming in
        if event["type"] in MONEY_IN:
            self.balances[account] += amount
            return answer("APPROVE", ["NONE"], f"{amount} Taka credited; incoming money is always accepted.")
        # 2. frozen account
        if account in self.frozen:
            return answer("DECLINE", ["ACCOUNT_FROZEN"], f"Declined: account {account} is frozen.")
        # 3. funds
        if self.balances[account] < amount:
            return answer("DECLINE", ["INSUFFICIENT_FUNDS"],
                          f"Declined: {amount} Taka requested, {self.balances[account]} Taka available.")
        # 4. rules
        decision, reasons, matched, freeze, facts = self.ruleset.evaluate(event, self)
        source = f"rule(s) {', '.join(matched)}" if matched else "the default, as no rule matched"
        why = f"{decision} by {source} ({', '.join(reasons)})"
        # 5. hold capacity, per Dhaka clock hour of the event
        if decision == "HOLD":
            hour = event["ts"][:13]
            used = self.holds_per_hour.get(hour, 0)
            if used >= self.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
                why += "; approved instead because the analysts' capacity for this hour is used up"
            else:
                self.holds_per_hour[hour] = used + 1
        # 6. freeze
        actions = []
        if decision == "DECLINE" and freeze:
            self.frozen.add(account)
            actions = [{"type": "FREEZE", "account_id": account}]
            why += "; account frozen"
        # 7. apply
        if decision != "DECLINE":
            self.balances[account] -= amount
            if decision == "HOLD":
                self.open_holds.add(event["seq"])
            else:
                self._credit_receiver(event)
        if facts:
            why += "; facts: " + ", ".join(f"{k}={v}" for k, v in facts.items())
        return answer(decision, reasons, why + ".", matched, actions, facts)

    def _credit_receiver(self, event):
        if event.get("rail") == "INTERNAL":
            self.balances[event["counterparty"]["account_id"]] += event["amount"]

    def _verdict(self, event):
        about = self.by_seq.get(event["ref_seq"])
        if about is None:            # lost, given up or still in the future
            return
        if about["seq"] in self.open_holds:
            self.open_holds.remove(about["seq"])
            if event["verdict"] == "FRAUD":
                self.balances[about["account_id"]] += about["amount"]
            else:
                self._credit_receiver(about)
        if event["verdict"] == "FRAUD" and about["type"] == "TRANSFER":
            self.fraud_payees.add(about["counterparty"]["account_id"])
