"""Pass 4 of the rule reader: one phrase -> one {"fact", "op", "value"}.

A phrase is recognised by what it talks about (which events, count or sum,
which window, the same card or device ...), never by a fixed sentence.
Anything the keyword table does not define becomes an "undefined" fact,
which is always missing, exactly as Rule Language 1.6 item 5 asks.
"""
import re

OUT4 = frozenset(("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"))
SQUASHED = {"TRANSFER": "TRANSFER", "MFSCASHOUT": "MFS_CASHOUT", "CARDTXN": "CARD_TXN",
            "BILLPAY": "BILL_PAY", "LOGIN": "LOGIN"}
LOGIN_RE = r"log(?:ged|ging|s)?[- ]?(?:in|ins|on)\b|sign(?:ed)?[- ]?in"
FAIL_RE = r"\bfail|unsuccessful|\bwrong|\bincorrect|(?:could|can|was|were|did)(?: not|n't) (?:able to |manage to )?(?:log|sign|get) ?(?:in|on)|without success|did(?: not|n't) (?:work|succeed)|not succeed"
LATEST_RE = r"\b(?:latest|last|previous|most recent|prior|earlier|most recently)\b"
EXCLUDE_RE = (r"(?:not|without|doesn't|isn't) (?:counting|including|count|included|counted|to include)|excluding|"
              r"leaving (?:this|the current)[\w ]* out|leaving out|excluded|aside from this|not itself|"
              r"apart from this|other than this (?:one|event|payment|transfer)|before counting|doesn't count|does not count")
THIS_ONE = r"(?:\b(?:this|the current|the present)\b(?! (?:account|payee|card(?! payment)|device|customer|same))|\bitself\b)"
INCLUDE_RE = (r"\b(?:including|counting|count|counts|counted|included|includes|include|together with|adding|with)\b(?: \w+){0,3}? " + THIS_ONE + "|"
              + THIS_ONE + r"(?: (?:one|event|payment|transaction|transfer|cash-?out))?(?: itself)?(?: is| also| too| being| as well)* (?:included|counts?|counted|including)\b|with this one|this one too")
NEW_RE = (r"\bnever[- ]before[- ](?:been[- ])?paid|\bnever (?:been )?(?:paid|sent|transferred|made)|not (?:yet )?(?:been )?paid|\bnever before (?:been )?paid|"
          r"hasn't (?:ever )?paid|haven't (?:ever )?paid|\bnew\b[\w' ]*\bpayee|"
          r"payee\b[\w' ]*\bnew\b|for the (?:very )?first time|first[- ]time payee|first(?:[- ]ever)? (?:payment|transfer) to|brand[- ]new|"
          r"(?:has|have|had|already|'ve)(?: \w+)? paid[\w' ]*\bbefore|already paid|paid before|(?:previously|once|earlier) paid|no (?:earlier|previous) payments? to")
SEGMENTS = [("STUDENT", r"\bstudents?\b"), ("SALARIED", r"\bsalaried\b"), ("BUSINESS", r"\bbusiness"),
            ("ELDERLY", r"\belderly\b"), ("EXPAT_FAMILY", r"\bexpat"), ("GENERAL", r"\bgeneral\b")]
RAILS = [("NPSB", r"\bnpsb\b"), ("BEFTN", r"\bbeftn\b"), ("RTGS", r"\brtgs\b"), ("INTERNAL", r"\binternal")]
MODES = [("ONLINE", r"\bonline\b"), ("POS", r"\bpos\b|point[- ]of[- ]sale|in person")]
BANDS = [("18-25", r"\b18\D+25\b"), ("26-35", r"\b26\D+35\b"), ("36-45", r"\b36\D+45\b"), ("46-59", r"\b46\D+59\b"),
         ("60+", r"60\+|zgte_60")]
TYPES = [("SALARY_CREDIT", r"salary credit"), ("REMITTANCE_IN", r"remittance"), ("SIM_SWAP", r"sim(?: card)? swap"),
         ("PASSWORD_RESET", r"password reset"), ("BENEFICIARY_ADD", r"beneficiary add"),
         ("DEVICE_CHANGE", r"device change"), ("ANALYST_VERDICT", r"analysts?'? verdict"),
         ("MFS_CASHOUT", r"cash[- ]?outs?\b"), ("CARD_TXN", r"card (?:payment|transaction|charge|purchase)"),
         ("BILL_PAY", r"bill payment|\bbill\b"), ("TRANSFER", r"\btransfers?\b"), ("LOGIN", LOGIN_RE)]
NEG_RE = r"not equal to|not equal|(?:something|anything|one|anyone|someone) other than|other than|differs? from|different from"

# "this payment is 5000 Taka or more" is a whole statement about the amount, not a stray piece
THIS_AMOUNT_RE = (r"^ *(?:(?:if|when|whenever|where) )?(?:this|the|the current) (?:payment|transaction|transfer|cash-?out|card payment|bill payment|one)"
                  r"(?: itself)? (?:is|was)(?: (?:for|of|worth))? z(?:gte|lte|gt|lt|eq|neq)_-?\d+(?: taka)? *$")
# "... and it happened 45 minutes ago or less": "it" is the event of the phrase before
IT_AGO_RE = (r"^ *(?:(?:it|that|this|which) )?(?:(?:was|is|has|had|came|took|happened|occurred|done|made|been|place) )+"
             r"z(?:gte|lte|gt|lt|eq|neq)_-?\d+ minutes? ago *$")

# "it's an MFS cash-out made away from home": the kind of event is a condition of its own
IT_IS_RE = re.compile(r"^ *(?:(?:if|when|whenever|where) )?(?:it's|it is|this is|(?:the|this) (?:event|payment|transaction) is) (an?) "
                      r"((?:mfs )?(?:transfer|cash[- ]?out)|card payment|bill payment)(?= )(.*\S.*)$")
# Facts that are not numbers: "more than" can never be about them.
NOT_A_NUMBER = re.compile(r"event\.(?!amount$|customer\.(?:account_age_days|last_active_days|avg_monthly_out)$|ref_seq$)|txn\.geo_is_home$|"
                          r"counterparty\.(?:is_new|confirmed_fraud)$|f\.(?:last_\w+|new_device)$")
# Facts that only one kind of event has, so that naming the kind adds nothing.
ONLY_ON = {"TRANSFER": re.compile(r"counterparty\.|event\.(?:counterparty\.|rail$)"), "MFS_CASHOUT": re.compile(r"event\.agent_id$"),
           "CARD_TXN": re.compile(r"event\.(?:merchant\.|entry_mode$|card_id$)"), "BILL_PAY": re.compile(r"event\.biller_category$")}
SUBJECT_RE = re.compile(r"\b(device|card|payee|account|customer)\b")

# --- things the keyword table does not have (Rule Language 1.6, item 5) ---
# Words for things no keyword measures. Quoted text is hidden before this point, so it never matches.
FOREIGN_RE = (r"\b(?:risk|scores?|scoring|trust\w*|ratings?|reputation|probability|likelihood|blacklist\w*|watch ?list\w*|velocity|"
              r"incomes?|salary(?! credit)|wages?|limits?|quota|distance|kilomet\w+|loans?|debts?|savings|overdraft|fees?|commission|"
              r"interest|refund\w*|chargebacks?|complain\w*|phone(?! sim)|e-?mail|ip|browser|nationality|occupation|profession|gender|"
              r"rate|latitude|longitude)\b")
# What "the customer's ..." can be. A phrase with none of these words is about something else.
_PAYMENTS = "payments? transfers? cash-?outs? outs? transactions? purchases? charges? bills? money total sum use uses usage count number tally"
OWNED = {name: re.compile("(?:" + "|".join(words.split()) + ")$") for name, words in {
    "customer": _PAYMENTS + " account account_id accounts amount amounts balance funds logins? log-?ins? in attempts? failures? devices? sim card cards "
                "swaps? changes? replacements? switch password resets? method segment group category type band age city cities district town place location "
                "region area home hometown average outgoings? spending monthly month memo memos note id payee payees beneficiary clock bank activity "
                "adds? additions? own name days inactivity",
    "payee": "number count accounts? account_id name names bank id banks add",
    "merchant": "country category id type kind business line",
    "device": "customers? people id logins? ins? " + _PAYMENTS,
    "agent": "id",
    "card": _PAYMENTS + " amount id entry mode",
    "account": _PAYMENTS + " amount amounts balance funds age opening memo memos note id devices? logins? customer owner",
    "bill": "category type kind biller amount",
    "event": "entry mode agent category share amount value size worth memo note rail payee type kind place city location device geo district account customer hour time id",
}.items()}
OWNERS = {"recipient": "payee", "beneficiary": "payee", "receiver": "payee", "counterparty": "payee", "transfer": "event", "payment": "event",
          "transaction": "event", "cash-out": "event", "cashout": "event", "shop": "merchant"}
OWNER_RE = re.compile(r"\b(customer|payee|recipient|beneficiary|receiver|counterparty|merchant|shop|device|agent|card|account|bill|event|"
                      r"transfer|payment|transaction|cash-?out)'s ((?:(?!(?:is|are|was|were|has|have|had|be|been|being|contains?|equals?|did|does|"
                      r"that|which|who|whose|in|on|of|from|to|at|by|with|before|during|over|for|and|or|as|than|when|while|made|sent|shows?|showed|"
                      r"came|comes|goes|went|adds?|reached|reaches|happened|took|z\w+)\b)[\w-]+(?:'s)? ?)+)")
TIME_WORDS = r"(?:ever|tonight|today|now|yet|so far|already|just|currently|usually|also|still|only|not|never|usual|last|latest|really|itself|alone|failed|worked|succeeded)"
# A filter or measure that no counting feature offers.
NO_SUCH_COUNT = (r"\b(?:declined|held|approved|rejected|blocked|reversed|pending|frozen|cancell?ed|disputed|suspicious|fraudulent|flagged|abroad|"
                 r"foreign|international|domestic|overseas|online|point[- ]of[- ]sale|pos|average|smallest|lowest|minimum|median|"
                 r"rtgs|npsb|beftn|internal)\b")
COUNT, SUM, MAX, DISTINCT = "count", "sum", "max", "distinct"


def pick(table, t):
    return [name for name, pattern in table if re.search(pattern, t)]


def join_all(parts):
    flat = []
    for part in parts:
        flat += part["all"] if "all" in part else [part]
    return flat[0] if len(flat) == 1 else {"all": flat}


class Reader:
    def __init__(self, protected):
        self.p = protected
        self.unknown = []
        self.previous = ""       # the phrase before this one, for "it happened ..."

    # --- what the keyword table does not define ---------------------------------
    def foreign(self, t):
        """Does the phrase speak of something no keyword means? Then it is missing, never a near match."""
        if re.search(FOREIGN_RE, t) and not re.search(r"\bwho paid\b|salary (?:was |is )?paid", t):
            return True
        if re.search(r"\b(?:payee|recipient|receiver|beneficiary|merchant|agent)(?:'s)?(?: own)? (?:account )?(?:(?:was|is|has been) )?"
                     r"(?:opened|z\w+_\d+ days old|balance|age|segment|log)", t):
            return True
        for owner, words in OWNER_RE.findall(t):
            owner = OWNERS.get(owner, owner)
            words = re.sub(r"(?: |^)" + TIME_WORDS + r"(?= |$)", "", words.strip()).strip()
            if "'s " in words:                      # "the customer's payee's name": the last owner decides
                continue
            if words == "one":                      # "a city other than the customer's usual one"
                continue
            if words and not any(OWNED[owner].match(word) for word in words.split()):
                return True
            if re.search(r"\bchange", words) and not re.search(r"device|sim|phone|password", words):
                return True
            if owner == "customer" and words.endswith("name") :
                return True
        return False

    # --- helpers used by the structure pass ------------------------------------
    def is_fragment(self, text):
        t = " " + text + " "
        if re.search(THIS_AMOUNT_RE, t):
            return False
        if re.search(EXCLUDE_RE, t) and not re.search(r"z(?:gte|lte|gt|lt|eq|neq|in|notin|contains)", t):
            return True
        if re.search(INCLUDE_RE, t) and not re.search(r"z(?:gte|lte|gt|lt|eq|neq|in|notin|contains)", t):
            return True
        bare = re.sub(r"zw_\d+|z(?:gte|lte|gt|lt|eq|neq)_-?\d+|\b(?:if|when|whenever|where|each|is|was|are|in|it|the|taka|minutes?|times?|days?|total|of|"
                      r"before|this|one|event|payment|that|comes? to|percent|ago|so far|tonight|zmissing|true|false)\b|[^\w]", "", t)
        if not bare:
            return True
        if re.match(r" (?:whose|counted|measured|from the same|by the same|on the same|for the same|of the same|to the same|"
                    r"(?:(?:were|was|have been|has been|had been) )?(?:made|sent)|coming|regardless|whatever|no matter|as (?:shown|seen|counted|measured|said)|according|based|"
                    r"leading|ending|on a|on the dhaka|in dhaka|dhaka|across|among|taken)\b", t):
            return True
        # no comparison, no verb and nothing the table knows: a stray piece of the neighbouring phrase
        if not re.search(r"\bz(?:gte|lte|gt|lt|eq|neq|in|notin|contains|k|w|q|always|never)|\b(?:is|are|was|were|has|have|had|"
                         r"it's|made|paid|used|sent|true|false|did|does|goes|came|comes|shows?)\b", t):
            before = len(self.unknown)
            self.plain(t)
            if len(self.unknown) > before:
                del self.unknown[before:]
                return True
        return False

    def quotes_in(self, t):
        return [self.p.quotes[int(i)] for i in re.findall(r"zq(\d+)", t)]

    def op_value(self, t):
        """The comparison said in the phrase, or None."""
        if "zmissing" in t:
            return "is_missing", None
        m = re.search(r"z(in|notin|contains) +zl(\d+)", t)
        if m:
            return ({"in": "in", "notin": "not_in", "contains": "contains_any"}[m.group(1)],
                    self.p.lists[int(m.group(2))])
        m = re.search(r"z(gte|lte|gt|lt|eq|neq)_(-?\d+)", t)
        if m:
            return m.group(1), int(m.group(2))
        negative = bool(re.search(NEG_RE, t))
        op = "neq" if negative else "eq"
        quotes = self.quotes_in(t)
        if quotes:
            if not negative and re.search(r"(?:is|are|was|were|does|do)(?: not|n't) ", t):
                op = "neq"
            return op, quotes[-1]
        m = re.search(r"\b(true|false|null)\b", t)
        if m:
            return op, {"true": True, "false": False, "null": None}[m.group(1)]
        m = re.search(r"(?:is|was|equals?|equal to|than|=|of|showed|shows|the number|hour) (-?\d+)(?!\w)", t)
        if m:
            return op, int(m.group(1))
        return None

    def make(self, name, t, implied=None):
        ov = self.op_value(t)
        if ov is None:
            if implied is None:
                return self.undefined(t)
            ov = implied
        op, value = ov
        cond = {"fact": name, "op": op}
        if op != "is_missing":
            cond["value"] = value
        return cond

    def undefined(self, t):
        self.unknown.append(t.strip())
        ov = self.op_value(t) or ("eq", True)
        return {"fact": "undefined." + re.sub(r"\W+", "_", t.strip())[:60], "op": ov[0], "value": ov[1]}

    def enum_leaf(self, name, table, t):
        """Values said in plain words: 'sent by RTGS', 'elderly customers'."""
        if re.search(r"zmissing|zl\d|zq\d|\btrue\b|\bfalse\b", t) and self.op_value(t):
            return self.make(name, t)
        found = pick(table, t)
        if not found:
            return self.make(name, t)
        negative = re.search(NEG_RE + r"|\b(?:is|are|was|were)(?: not|n't)\b", t)
        if len(found) > 1:
            return {"fact": name, "op": "not_in" if negative else "in", "value": found}
        return {"fact": name, "op": "neq" if negative else "eq", "value": found[0]}

    def bool_leaf(self, name, t, value):
        return self.make(name, t, ("eq", value))

    # --- the phrase itself ---------------------------------------------------------
    def leaf(self, text):
        t = " " + text + " "
        if re.search(r"\bzalways\b", t):
            return {"all": []}
        if re.search(r"\bznever\b", t):
            return {"any": []}
        # "a cash-out that comes zlte_10 minutes after the last failed login"
        after = re.match(r"(.*?)(z(?:gte|lte|gt|lt|eq|neq)_-?\d+) minutes? after (?!this|the current|that)(.*)", t)
        if after and "zw_" not in t:
            head, number, anchor = after.groups()
            kind = pick(TYPES, head)
            return join_all(([{"fact": "event.type", "op": "eq", "value": kind[0]}] if kind else [])
                            + [self.plain(f" minutes since {anchor} {number} ")])
        # "more than 5000 Taka but no more than 10000 Taka": two limits for one fact
        unit = r"(?: (?:taka|days?|minutes?|percent|times?))?(?: ago)?"
        both = re.search(rf"(z(?:gte|lte|gt|lt)_-?\d+{unit}) *(z(?:gte|lte|gt|lt)_-?\d+{unit})(?= |$)", t)
        if both:
            first = self.known(self.leaf, t[:both.start(2)] + t[both.end(2):])
            second = first and self.known(self.leaf, t[:both.start(1)] + both.group(2) + t[both.end(2):])
            if second and first.get("fact") and first.get("fact") == second.get("fact"):
                return {"all": [first, second]}
        if len(re.findall(r"z(?:gte|lte|gt|lt|eq|neq)_", t)) > 1:
            return self.known(self.whole, t) if "zw_" in t and self.known(self.whole, t) else (self.split_two(t) or self.whole(t))
        it_is = IT_IS_RE.match(t)
        if it_is:
            rest = self.known(self.leaf, " " + it_is.group(3).strip())
            if rest and not self.merged(rest):
                facts = [c.get("fact", "") for c in rest.get("all", [rest])]
                if any(ONLY_ON.get(pick(TYPES, it_is.group(2))[0]).match(f) for f in facts):
                    return rest          # "it's a transfer to a new payee": only transfers have one (PDF example)
                return join_all([{"fact": "event.type", "op": "eq", "value": pick(TYPES, it_is.group(2))[0]}, rest])
        # "the same device saw ... and was used by ...": the second half borrows its subject
        if re.match(r" *(?:also |already )?(?:was|were|has|have|had|got|made|sent|received|saw)\b", t):
            owner = SUBJECT_RE.search(self.previous)
            if owner and self.known(self.whole, t) is None:
                got = self.known(self.whole, f" the same {owner.group(1)} {t.strip()} ")
                if got and not self.merged(got):
                    return got
        return self.whole(t)

    @staticmethod
    def merged(cond):
        """Did two facts end up in one comparison, like "the merchant's country is more than 10000"?"""
        return any(NOT_A_NUMBER.match(c.get("fact", "")) and c["op"] in ("gt", "gte", "lt", "lte") for c in cond.get("all", [cond]))

    def mentions(self, t):
        """Several facts in one breath: "a customer aged 60+ sends 20000 Taka or more to a payee they never paid"."""
        parts, rest = [], t

        def take(pattern, build):
            nonlocal rest
            m = re.search(pattern, rest)
            if m:
                parts.append(build(" " + m.group().strip() + " "))
                rest = rest[:m.start()] + " " + rest[m.end():]
            return m
        noun = r"\b(?:merchant|payee|bill|memo|agent|device|card|bank|city|place|made|segment|rail)\b"
        kind = re.search(r"\b(?:an?|any|every|each)(?: \w+)? (?:mfs )?(?:transfer|cash[- ]?out|card payment|bill payment)\b(?!s)", rest)
        if kind:
            parts.append({"fact": "event.type", "op": "eq", "value": pick(TYPES, kind.group())[0]})
            rest = rest[:kind.start()] + " " + rest[kind.end():]
        take(r"age band +zq\d+", lambda s: self.plain(" customer's " + s))
        number = r"z(?:gte|lte|gt|lt|eq|neq)_-?\d+(?!\d)"
        take(number + " taka", lambda s: self.plain(" the amount is " + s))
        while take(rf"{noun}(?:(?!{noun}|\bz[a-z]).)*(?:\bz(?:in|notin|contains) +zl\d+|\bzq\d+)", self.plain):
            pass
        if kind and "bill" in kind.group():
            take(r"\bfor +(?:an? |the )?zq\d+", lambda s: self.plain(" the kind of bill is " + s))
        take(r"\b(?:to|for|with)\b(?:(?!\bz[a-z]).)*\b(?:never|new|first[- ]time)\b(?:(?!\bz[a-z]).)*?(?:before|payee|paid|$)", self.plain)
        take(r"\b(?:by|over|through|via|on|using|an?)(?: the)? (?:npsb|beftn|rtgs|internal)\b", self.plain)
        take(r"\b(?:elderly|salaried|student|business|expat[- ]family) customer\b|\bstudent\b", self.plain)
        take(r"\bonline\b|\bpoint of sale\b", lambda s: self.enum_leaf("event.entry_mode", MODES, s))
        take(r"\b(?:somewhere |anywhere )?(?:other than|outside|away from|in|from)(?: of)? (?:the customer's|their) (?:usual|home)\b[\w ]*", self.plain)
        if parts and len(re.findall(r"\bz(?:gte|lte|gt|lt|eq|neq)_", rest)) == 1:
            left = self.known(self.whole_as_said, rest)      # "opened 15 days ago or less", "the hour is 3 or less"
            if left and not self.merged(left):
                return join_all(parts + [left])
        if len(parts) < 2 or re.search(r"\bz(?!_)[a-z]+(?:_|\b| *zl)|\bz[ql]\d", rest):
            return None
        return join_all(parts)

    def whole(self, t):
        got = self.whole_as_said(t)
        lost = self.dropped(got, t)
        how = re.search(r"z(?:in|notin) +zl\d+|zq\d+", t)
        if lost and how and got.get("fact") == "f.mins_since_reset":     # "was reset 15 minutes ago or less through X"
            return {"all": [got, self.make("f.last_reset_method", f" is {how.group()} ")]}
        if lost or self.merged(got):
            better = self.known(self.mentions, t)
            if better and not self.merged(better) and self.dropped(better, t) < max(lost, 1):
                return better
        return got

    def dropped(self, cond, t):
        """How many values said in the phrase are not in what was read from it?"""
        if "zw_" in t:
            return 0             # "of 100 Taka or less" is part of the feature there
        used = []

        def walk(c):
            for child in c.get("all", c.get("any", ())):
                walk(child)
            if "fact" in c:
                value = c.get("value")
                used.append(value)
                used.extend(value if isinstance(value, list) else ())
        walk(cond)
        said = [int(n) for n in re.findall(r"z(?:gte|lte|gt|lt|eq|neq)_(-?\d+)", t)] + self.quotes_in(t)
        said += pick(RAILS, t) + pick(MODES, t)
        return sum(value not in used for value in said)

    def whole_as_said(self, t):
        """The phrase taken as one statement (or a few said in one breath)."""
        window = re.search(r"zw_(\d+)", t)
        if window:
            return self.windowed(t, int(window.group(1)))
        parts = self.split_composite(t)
        if parts:
            return {"all": parts}
        return self.plain(t)

    def known(self, read, t):
        """What `read` makes of the phrase, or None if any of it is not in the keyword table."""
        before = len(self.unknown)
        got = read(t)
        if len(self.unknown) > before:
            del self.unknown[before:]
            return None
        return got

    def split_two(self, t):
        """Two comparisons in one phrase: "RTGS for zgte_100000 taka to a payee first paid zlte_10 days ago"."""
        marks = list(re.finditer(r"z(?:gte|lte|gt|lt|eq|neq)_-?\d+(?: (?:taka|days?|minutes?|percent|times?))?(?: ago)?", t))
        for cut in re.finditer(r" (?=(?:to|from|by|with|for|made|sent|on|at|that|which|whose|who|where|when|a|an|the)\b)", t):
            if marks[0].end() <= cut.start() <= marks[1].start():
                left = self.known(self.whole, t[:cut.start()] + " ")
                right = left and self.known(self.leaf, t[cut.start():])
                if right and left.get("fact") != right.get("fact", 0):
                    return join_all([left, right])
        return None

    def kinds(self, t):
        found = set()
        for group in re.findall(r"zk_([A-Z_]+)", t):
            found |= {SQUASHED[k] for k in group.split("_")}
        rest = re.sub(r"zk_[A-Z_]+", " ", t)
        if re.search(r"\btransfer", rest):
            found.add("TRANSFER")
        if re.search(r"cash(?:ed|ing)?[- ]?outs?\b|\b(?:took|taken|take|taking) (?:out )?cash\b|\bcash (?:was |has been |had been )?(?:taken|withdrawn|withdrawals?|paid out)|withdr[ae]wn? cash|\bmfs withdrawals?", rest):
            found.add("MFS_CASHOUT")
        if re.search(r"card (?:payment|transaction|charge|purchase|was used|has been used)|card\b.*\b(?:used|charged|charges?|payments?|paid|purchases?)\b|paid (?:by|with) card|\b(?:used|charged?|charges|payments?|paid|purchases?|spent|transactions?)\b.*\bcard\b", rest) and not found:
            found.add("CARD_TXN")
        if re.search(r"\bbills?\b", rest):
            found.add("BILL_PAY")
        if re.search(LOGIN_RE, rest):
            found.add("LOGIN")
        if not found and re.search(r"outgoing|sent out|going out|moved out|spent", rest):
            found |= OUT4
        return frozenset(found)

    def windowed(self, t, w):
        """Counts, sums, maxima and distinct counts over the last w minutes."""
        if self.foreign(t) or (re.search(NO_SUCH_COUNT, t) and not re.search(r"whatever|regardless|whether|no matter", t)):
            return self.undefined(t)
        if re.search(r"zq\d", t) and re.search(r"z(?:gte|lte|gt|lt|eq|neq)_", t):
            return self.undefined(t)     # a quoted filter, such as a merchant category: no such feature
        without = bool(re.search(EXCLUDE_RE, t))
        with_this = not without and bool(re.search(INCLUDE_RE, t))
        t = re.sub(EXCLUDE_RE + "|" + INCLUDE_RE, " ", t)
        # "the device this transfer was made on" speaks of this event, not of what is counted
        t = re.sub(r"\b(?:(?:used |chosen )?(?:for|in|of|behind|by|on) )?(?:this|the current) (?:transfer|cash-?out|card payment|bill payment|login|payment)"
                   r"(?: (?:is|was|being|is being|goes|went|came|comes)(?: (?:made|sent|paid|going|coming))?(?: (?:on|from|with|to|through|by))?)?(?!\w)", " ", t)
        kinds = self.kinds(t)
        device = bool(re.search(r"\b(?:same|this|that|the|one) device\b|\bdevice (?:used|has|was|had)\b|\bby device\b", t))
        fail = bool(re.search(FAIL_RE, t))

        # an amount filter inside the count: "card payments of 100 Taka or less"
        comparisons = re.findall(r"z(gte|lte|gt|lt|eq|neq)_(-?\d+)", t)
        has_op = len(comparisons) + len(re.findall(r"zmissing|zl\d+", t))
        big = small = False
        if has_op > 1 and ("gte", "10000") in comparisons and not kinds - {"TRANSFER", "MFS_CASHOUT"}:
            big, t = True, t.replace("zgte_10000", " ", 1)
        elif has_op > 1 and ("lte", "100") in comparisons and kinds == {"CARD_TXN"}:
            small = True
            # drop the one that speaks of money
            money = re.search(r"zlte_100(?= taka)|(?<=amount is )zlte_100|(?<= of )zlte_100", t)
            at = money.start() if money else t.index("zlte_100")
            t = t[:at] + " " + t[at + len("zlte_100"):]
        elif len(comparisons) > 1:
            return self.undefined(t)
        if len(re.findall(r"z(?:gte|lte|gt|lt|eq|neq)_-?\d+", t)) > 1:
            return self.undefined(t)     # never drop a comparison silently

        if re.search(r"\b(?:different|distinct|separate|unique)\b", t):
            name = self.distinct(t, w, with_this, without, device, kinds)
        elif re.search(r"\b(?:largest|biggest|highest|maximum|greatest|max)\b", t):
            name = {(frozenset({"CARD_TXN"}), 30): "f.card_max_30m",
                    (frozenset({"CARD_TXN"}), 120): "f.card_max_120m",
                    (frozenset({"MFS_CASHOUT"}), 45): "f.cash_max_45m",
                    (frozenset({"TRANSFER"}), 60): "f.tr_max_60m"}.get((kinds, w))
            if (name == "f.card_max_120m" and without) or (name != "f.card_max_120m" and with_this):
                name = None
        elif fail:
            if kinds != {"LOGIN"}:
                name = None
            elif device:
                name = "f.dev_fail_30m" if w == 30 else None
            else:
                name = ("f.failed_25m" if w == 25 else
                        f"f.failed_logins_{w}m" if w in (20, 30, 45, 60) else None)
        elif re.search(r"\b(?:total|sum|sums|altogether|combined|add(?:s|ed)? up|worth|taka|amount|amounts|money)\b", t) and not big and not small:
            if kinds == {"TRANSFER"} and re.search(NEW_RE + r"|first (?:paid|seen|payment)|\bnew payees?", t):
                name = "f.out_new_sum_90m" if w == 90 else None
            elif kinds == {"TRANSFER", "LOGIN"}:
                name = "f.cust_amt_60m" if w == 60 else None
            elif kinds == OUT4:
                name = f"f.out_sum_{w}m" if w in (15, 30, 60, 90) else None
                if with_this:
                    name = "f.out_sum_30m_inc" if w == 30 else None
            else:
                name = None
            if with_this and name != "f.out_sum_30m_inc":
                name = None
        else:
            name = self.count(t, w, kinds, device, big, small)
            if name is None and self.op_value(t) is None:
                # "the SIM was swapped in the 60 minutes before this": no such count, but an age exists
                since = self.since(t + " minutes ago ")
                if since:
                    return {"fact": since, "op": "lte", "value": w}
            if with_this:
                name = None
        if name is None:
            return self.undefined(t)
        return self.make(name, t, ("gte", 1) if re.search(r"\b(?:any|an?|at all)\b", t) else None)

    def count(self, t, w, kinds, device, big, small):
        if big:
            return "f.dev_big_60m" if device and w == 60 else None
        if small:
            return "f.small_card_10m" if w == 10 else None
        if device:
            return None                  # no count of payments per device, except the big ones
        if kinds == {"CARD_TXN"} and re.search(r"\bsame (?:customer|account)\b", t) and not re.search(r"\b(?:same|this|that|the) card\b(?! (?:pay|trans|charge|purch))", t):
            return None                  # card payments are only counted per card
        if kinds == OUT4:
            return "f.out_cnt_60m" if w == 60 else f"f.out_count_{w}m" if w in (10, 15, 20, 25, 30) else None
        if kinds == {"CARD_TXN"}:
            return {5: "f.card_cnt_5m", 10: "f.card_count_10m", 15: "f.card_txn_15m", 30: "f.card_30m"}.get(w)
        if kinds == {"BILL_PAY"}:
            return "f.bills_20m" if w == 20 else None
        if kinds == {"MFS_CASHOUT"}:
            return {60: "f.cash_count_60m", 10: "f.cashouts_10m"}.get(w)
        return None

    def distinct(self, t, w, with_this, without, device, kinds):
        noun = re.search(r"\b(?:different|distinct|separate|unique)\b((?: [\w'-]+){1,4})", t)
        what = noun.group(1) if noun else t
        # the first noun says what is counted: "different customers used this device"
        head = re.search(r"agent|device|customer|people|person|user|account|sender|payer", what)
        what = head.group() if head else what
        if "agent" in what:
            return "f.agents_90m" if w == 90 and not without else None
        if "device" in what:
            return "f.devices_60m" if w == 60 and not with_this else None
        if re.search(r"customer|people|person|user", what) and device:
            return "f.dev_people_60m" if w == 60 and not with_this else None
        if (re.search(r"account|sender|payer|customer|people|source", what)
                and re.search(r"payee|receiv|recipient|counterparty|beneficiary|paid|sent|sender", t)):
            if w == 60:
                return "f.senders_to_cp_60m" if with_this else "f.payers_60m"
            if not without:
                return {15: "f.senders_15m", 30: "f.cp_senders_30m"}.get(w)
        return None

    def since(self, t):
        """'minutes since the latest ...' features."""
        kinds = self.kinds(t)
        if re.search(r"\b(?:add(?:ed|s|ing)?|saved?|saving|beneficiary)\b", t) and re.search(r"payee|beneficiary|recipient", t):
            return "counterparty.mins_since_beneficiary_add"
        if re.search(r"\bsim\b", t):
            return "f.mins_since_sim_swap"
        if "password" in t or re.search(r"\breset", t):
            return "f.mins_since_reset"
        if "device" in t and re.search(r"chang|switch|moved|new device|replac", t):
            return "f.mins_since_device_change"
        if "LOGIN" in kinds and kinds == {"LOGIN"}:
            return "f.mins_since_fail" if re.search(FAIL_RE, t) else "f.mins_since_login"
        if kinds == OUT4:
            return "f.mins_since_out"
        return None

    def split_composite(self, t):
        """'it's a transfer of 50000 Taka or more sent by RTGS' says several things in one breath."""
        compares = re.search(r"z(?:gte|lte|gt|lt|eq|neq)_", t)
        if re.search(r"zq\d|\btrue\b|\bfalse\b|zmissing|zl\d|\bwhether\b|\bago\b|\bsince\b", t):
            return None
        parts, rest = [], t
        for pattern, build in (
            (NEW_RE, lambda s: {"fact": "counterparty.is_new", "op": "eq", "value": self.is_new(s)}),
            (r"\b(?:by|over|through|via|on|using|an?)(?: the)? (?:npsb|beftn|rtgs|internal)\b(?: rail)?",
             lambda s: self.enum_leaf("event.rail", RAILS, s)),
            (r"\b(?:an? |the )?(?:elderly|salaried|student|business|expat[- ]family) customers?\b|customer is (?:an? )?(?:elderly|salaried|student|business)\b",
             lambda s: self.enum_leaf("event.customer.segment", SEGMENTS, s)),
            (r"(?:(?:it's|it is|this is|event is|payment is|transaction is) (?:an? )?|\b(?:an?|any) )(?:mfs )?(?:transfer|cash[- ]?out|card payment|bill payment)\b",
             lambda s: self.enum_leaf("event.type", TYPES, s)),
        ):
            m = re.search(pattern, rest)
            if m:
                parts.append(build(" " + m.group() + " "))
                rest = rest[:m.start()] + " " + rest[m.end():]
        if not compares:
            # nothing left to compare: useful only if the phrase really said two things
            said = [p for p in parts if p["fact"] != "event.type"]
            return said if len(said) > 1 else None
        if not parts:
            return None
        return parts + [self.plain(rest + (" amount " if re.search(r"taka| of z", rest) else ""))]

    def is_new(self, t):
        if re.search(r"\bnot (?:a )?(?:brand[- ])?new\b|isn't (?:a )?new", t):
            return False
        return not (re.search(r"(?:has|have|had|already|'ve)(?: \w+)? paid|already paid|paid before", t)
                    and not re.search(r"\bnever\b|\bnot\b|n't|first time", t))

    def plain(self, t):
        """Facts that need no window."""
        has = lambda pattern: re.search(pattern, t)
        valued = has(r"zq\d|zl\d")
        minutes = has(r"minutes?\b|\bago\b|\bsince\b") and not has(r"\bdays?\b")

        # "over one of these rails: NPSB, BEFTN": the values themselves say which field is meant
        said = self.op_value(t)
        if said and said[0] in ("in", "not_in") and said[1] and not has(r"memo|note|bank|merchant|bill|name|agent"):
            for name, table in (("event.rail", RAILS), ("event.customer.age_band", BANDS)):
                if all(v in [n for n, _ in table] for v in said[1]):
                    return self.make(name, t)
        if has(r"\bmemo\b|\bnote\b"):
            if has(LATEST_RE):
                return self.make("f.last_out_memo" if "MFS_CASHOUT" in self.kinds(t) else "f.last_memo", t)
            return self.make("event.memo", t)
        if (has("zmissing") and has(LATEST_RE + r"|how long|time since") and not has(r"method|\bway\b|moved to|switched to|changed to|new device|paid|payee")
                and self.since(t)):
            return self.make(self.since(t), t)       # "the latest SIM swap is missing or null"
        if has(r"\brisk\b|\bscore\b|probability|reputation|blacklist|watch ?list|velocity"):
            return self.undefined(t)
        if self.foreign(t):
            return self.undefined(t)
        if has(r"\b(?:largest|biggest|highest|smallest|lowest|greatest)\b"):
            return self.undefined(t)                 # always said with a window
        if has(r"per ?cent|%|\bpct\b"):
            return self.make("txn.amount_pct_of_monthly_avg", t)
        if minutes:
            name = self.since(t) or (self.since(self.previous) if re.search(IT_AGO_RE, t) else None)
            return self.make(name, t) if name else self.undefined(t)
        if has(r"confirmed|fraudster"):
            return self.bool_leaf("counterparty.confirmed_fraud", t, not has(r"\bnot\b|n't|\bnever"))
        if has(r"first (?:paid|payment|seen|transfer|time)|paid[\w' ]*first") and has(r"\bdays?\b"):
            return self.make("counterparty.first_seen_days", t)
        if has(r"\bdate\b") and has(r"first|paid"):
            return self.make("event.counterparty.first_seen", t)
        if has(NEW_RE):
            return self.bool_leaf("counterparty.is_new", t, self.is_new(t))
        if has(r"\bhour\b|\bclock\b"):
            return self.make("txn.hour", t)
        if has(r"\bbalance\b") and has(r"\baverage|\bmonthly"):
            return self.undefined(t)
        if has(r"average|monthly"):
            return self.make("event.customer.avg_monthly_out", t)
        if has(r"\bbalance\b|still spend|could spend|can spend|available|left in (?:the|their|this) account|left to spend|funds"):
            return self.make("account.balance", t)
        if has(r"\baccount (?:still |only |currently )?(?:holds?|held|has|had|contains?|contained) (?:just |only )?z(?:gte|lte|gt|lt|eq|neq)_-?\d+(?! days)"):
            return self.make("account.balance", t)
        if has(r"\bactiv|\binactiv|\bdormant|\bidle|\bquiet|\bsilent|\bunused|not (?:been )?used|\buntouched"):
            return self.make("event.customer.last_active_days", t)
        if has(r"\bopened\b|\bopening\b|days old|account'?s? (?:has existed|age)|age of (?:the|their|this) (?:customer's )?account|existed|account has been open|old(?:er)? (?:is )?the account"):
            return self.make("event.customer.account_age_days", t)
        if has(r"\breset"):
            return self.make("f.last_reset_method" if has(LATEST_RE) else "event.method", t)
        if has(r"merchant|shop|store"):
            if has(r"countr|\blocated\b|\bbased\b|\bregistered in\b|\bmerchant (?:is |comes )?(?:in|from)\b"):
                return self.make("event.merchant.country", t)
            if has(r"categor|sells|selling|deals|trades|kind|type|line of business"):
                return self.make("event.merchant.category", t)
            return self.make("event.merchant.id", t) if valued or has("zmissing") else self.undefined(t)
        if has(r"remittance") and has(r"came from|countr|from"):
            return self.make("event.source_country", t)
        if has(r"salary") and has(r"who paid|source|employer|paid by"):
            return self.make("event.source", t)
        if has(r"biller|bill (?:being|that is|that's|to be) paid|(?:kind|type|category|sort) of bill|\bbill'?s?\b(?: [\w']+)? (?:category|kind|type|is for)|bill[\w ]* zq|utility"):
            return self.make("event.biller_category", t)
        if has(r"\bagent") and (valued or has("zmissing")):
            return self.make("event.agent_id", t)
        if has(r"sav(?:ed|ing)|beneficiary|added") and has(r"payee|beneficiary|account") and (valued or has("zmissing")):
            part = "bank" if has(r"\bbank\b(?!'s)") else "name" if has(r"\bnames?\b|\bnamed\b") else "account_id"
            return self.make("event.beneficiary." + part, t)
        if has(r"payee|recipient|receiver|counterparty|receiving|\b(?:to|into|towards?) (?:the )?account\b") and (valued or has("zmissing")):
            part = "bank" if has(r"\bbank\b(?!'s)|\bbanks\b|\bheld\b|account is (?:with|at)\b") else "name" if has(r"\bnames?\b|\bnamed\b|\bcalled\b") else "account_id"
            return self.make("event.counterparty." + part, t)
        if has(r"customer (?:usually |normally )?(?:lives|resides|is based|is from)\b") and valued:
            return self.make("event.customer.home_geo", t)
        if has(r"\bhome\b|usual|hometown"):
            about_event = has(r"whether|made|event|happen|came|took place|away|outside|\btrue\b|\bfalse\b|transfer|cash|payment|transaction|place")
            said = self.op_value(t)
            about_event = about_event or (said and isinstance(said[1], list) and any(isinstance(v, bool) for v in said[1]))
            if about_event and said and isinstance(said[1], list) and not any(isinstance(v, str) for v in said[1]) and said[1]:
                return self.make("txn.geo_is_home", t)
            if (valued or has("zmissing")) and not ((has("zmissing") or has(r"\bwhether\b")) and about_event):
                return self.make("event.customer.home_geo", t)
            return self.bool_leaf("txn.geo_is_home", t,
                                  not has(r"other than|\bnot\b|n't|outside|away|different"))
        if has(r"\brail\b") or pick(RAILS, t):
            return self.enum_leaf("event.rail", RAILS, t)
        if has(r"age band|\baged\b|age group|years old"):
            return self.enum_leaf("event.customer.age_band", BANDS, t)
        if has(r"entry mode|card (?:was|is|being) (?:used|entered)|how the card") or pick(MODES, t):
            return self.enum_leaf("event.entry_mode", MODES, t)
        if has(r"segment") or pick(SEGMENTS, t):
            return self.enum_leaf("event.customer.segment", SEGMENTS, t)
        if has(r"\bdevice\b"):
            if has(r"chang|switch|moved|\bnew\b"):
                if has(r"before the change|\bold\b"):
                    return self.make("event.old_device_id", t)
                return self.make("f.new_device" if has(LATEST_RE + r"|switched|moved|changed") else "event.new_device_id", t)
            return self.make("event.device_id", t)
        if has(r"\bverdict\b"):
            return self.enum_leaf("event.verdict", [("FRAUD", r"\bfraud\b"), ("LEGIT", r"legit")], t)
        if has(LOGIN_RE) and has(r"work|succe|fail"):
            return self.bool_leaf("event.success", t, not has(FAIL_RE))
        if has(r"\bcard\b") and valued:
            return self.make("event.card_id", t)
        if has(r"\bcity\b|\bdistrict\b|\blocation\b|\bplace\b|\bwhere (?:this|the|it|that)\b.*\b(?:made|happened|happens|took place|came|occurred)\b|\bmade (?:in|from)\b|\bcame from\b") and not has(r"z(?:gte|lte|gt|lt)_"):
            return self.make("event.geo", t)
        values = (self.op_value(t) or (None, None))[1]
        if has(r"customer") and isinstance(values, list) and values:
            for name, table in (("segment", SEGMENTS), ("age_band", BANDS)):
                if all(v in [n for n, _ in table] for v in values):
                    return self.make("event.customer." + name, t)
        if has(r"customer") and valued and not has(r"account"):
            return self.make("event.customer.id", t)
        if has(r"\baccount\b") and valued:
            return self.make("event.account_id", t)
        if has(THIS_AMOUNT_RE) or has(r"\bamounts?\b|\btaka\b|\bworth\b|\bvalue\b|\bsize\b"):
            if not has(r"\bamounts?\b") and has(r"\btonight\b|\btoday\b|\bso far\b|\bsaved\b|\bowes?\b|\bhas received\b|\btax\b"):
                return self.undefined(t)             # a running total or a debt, not this payment
            return self.make("event.amount", t)
        if has(r"zcontains +zl"):                    # "the memo is missing or null or it contains any of ..."
            if re.search(r"\bmemo\b|\bnote\b|\bnames?\b", self.previous) and "zcontains" not in self.previous:
                before = self.known(self.plain, re.sub(r"\bzq\d+", "zmissing", self.previous))
                if before and before.get("fact"):
                    return self.make(before["fact"], t)
            return self.make("event.memo", t)
        if has("zl\\d") and has(r"event|kind|type|\bit\b|payment|this"):
            return self.make("event.type", t)
        if "zk_" in t:
            values = sorted(self.kinds(t))
            negative = has(NEG_RE + r"|\bnot\b")
            return {"fact": "event.type", "op": "not_in" if negative else "in", "value": values}
        if pick(TYPES, t) and not has(r"z(?:gte|lte|gt|lt|eq|neq)_|zmissing"):
            found = pick(TYPES, t)[:1]
            negative = has(NEG_RE + r"|\bis not\b|\bisn't\b")
            return {"fact": "event.type", "op": "neq" if negative else "eq", "value": found[0]}
        if has("zmissing") and has(r"event type|type of (?:event|the event)"):
            return self.make("event.type", t)
        return self.undefined(t)
