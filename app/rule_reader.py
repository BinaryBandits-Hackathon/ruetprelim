"""Turns one spoken rule into an exact rule (Rule Language 1.7). No AI, no network.

Four passes:
  1. protect  - quoted text, lists, numbers and "or more" style phrases become
                single words (zq0, zl0, zgte_60 ...), so every "and", "or" and
                comma that is left is real structure;
  2. outcome  - find and cut out the decision, reason, freeze and stop words;
  3. structure- build the all / any / not tree from what is left;
  4. leaf     - link each remaining phrase to one keyword, operator and value.
"""
import re

from .leaf import EXCLUDE_RE, FOREIGN_RE, INCLUDE_RE, IT_AGO_RE, Reader

NUM_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
NUM = r"(?:two|three|four|five|six|seven|eight|\d+)"

REASONS = [
    (r"account[- ]take[- ]?overs?", "ACCOUNT_TAKEOVER"),
    (r"mule[- ]activity", "MULE_ACTIVITY"),
    (r"social[- ]engineering(?: scams?)?", "SOCIAL_ENGINEERING_SCAM"),
    (r"card[- ]testing", "CARD_TESTING"),
    (r"dormant[- ](?:account )?reactivations?", "DORMANT_REACTIVATION"),
    (r"no fraud reason", "NONE"),
]
DECISIONS = [(r"approv(?:e|es|ed|ing|al)", "APPROVE"), (r"(?:hold|holds|held|holding)", "HOLD"),
             (r"declin(?:e|es|ed|ing)", "DECLINE")]

STOP_RE = (r"(?:(?:do not|don't|dont|never|without|no need to|stop|should not|shouldn't|must not) "
           r"(?:check|checking|look at|evaluate|evaluating)(?: for)?(?: any)?(?: of the)? "
           r"(?:further|more|other|later|remaining)(?: rules?)?"
           r"|no (?:further|more|other|later) rules? (?:(?:is|are|should be|need be|will be|get|gets|"
           r"must be|needs? to be) )?(?:to be )?checked"
           r"|any further rules (?:are|should) not (?:be )?checked)(?: (?:after|once) (?:that|this))?")
GO_ON_RE = (r"(?:keep(?:s|ing)?|kept|continue|carry on|go on)(?: on)? (?:with )?checking(?: (?:the|any|all))?"
            r"(?: (?:rest|remaining|other|others|further|later))?(?: of)?(?: the)?(?: other| remaining)?(?: rules?)?")


class Protected:
    """Pass 1. Keeps what each placeholder word stands for."""

    def __init__(self, text):
        self.quotes, self.lists = [], []
        text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
        text = re.sub(r'"([^"]*)"', self._quote, text)
        text = " " + re.sub(r"\s+", " ", text.lower()) + " "
        text = re.sub(r"\s*[—–]\s*| -- | - ", ", ", text)
        self.text = text

    def _quote(self, m):
        self.quotes.append(m.group(1))
        return f" zq{len(self.quotes) - 1} "

    def add_list(self, values):
        self.lists.append(values)
        return f" zl{len(self.lists) - 1} "


def read_outcome(t):
    """Pass 2. Returns (then, stop, text without the outcome)."""
    stop = None
    for pattern, value in ((STOP_RE, True), (GO_ON_RE, False)):
        if re.search(pattern, t):
            stop = value
            t = re.sub(pattern, " ", t)
            break

    freeze = False
    frz = r"(?:freez(?:e|es|ing)|frozen) (?:the|their|this|that|its) (?:customer's |sender's |source )?account|(?:the|their|this) account (?:is |gets |should be |must be |to be )?frozen|with the account frozen"
    if re.search(frz, t):
        freeze = True
        t = re.sub(frz, " ", t)

    reason = "NONE"
    for pattern, value in REASONS:
        full = (r"(?:,? ?(?:and )?(?:(?:record|mark|treat|report|label|log|classify|give|tag) (?:it |this |the reason )?)?"
                r"(?:as|with|for|under|citing|the reason (?:is|being)|reason:?) )?(?:an? |the (?:reason )?)?(?:suspected |case of )?" + pattern)
        if re.search(full, t):
            reason = value
            t = re.sub(full, " ", t)
            break

    decision = None
    obj = (r"(?: (?:it|this|that|them|(?:the|this|that|any|such|every|each)(?: such)? (?:event|payment|transaction|transfer|money|request|case|one)|"
           r"(?:a|an) (?:event|payment|transaction)(?= (?:if|when|whenever|where))))?")
    # "hold it" is an order; "the account holds 500 Taka" or "3 declined payments" is not. Look for orders first.
    for needs_object in (True, False):
        for pattern, value in DECISIONS:
            # "hold" also appears in "these conditions hold"; those are cleaned before this point.
            full = (r"(?:(?:it|this|the (?:event|payment|transaction)) )?(?:(?:should|must|is|gets|has|needs)(?: to)?(?: be)? )?(?:to be )?(?<![\w'])(?<!account )(?<!customer )"
                    + pattern + r"(?![\w'])" + (obj[:-1] if needs_object else obj)
                    + r"(?: for (?:the |our |an )?analysts?(?: to (?:review|check|look at))?| for (?:analyst )?review)?")
            m = re.search(full, t)
            if m:
                decision = value
                t = t[:m.start()] + " " + t[m.end():]
                break
        if decision:
            break
    if decision is None:
        raise ValueError("no decision found")
    if stop is None:
        raise ValueError("no stop / continue words found")
    t = re.sub(r"for the analysts", " ", t)
    return {"decision": decision, "reason": reason, "freeze": freeze and decision == "DECLINE"}, stop, t


# --- pass 1, continued: things that hide "and", "or" and commas ----------------
KIND = {
    "TRANSFER": r"(?:money )?transfers?",
    "MFS_CASHOUT": r"(?:mfs |mobile financial services? )?cash[- ]?outs?",
    "CARD_TXN": r"card (?:payments?|transactions?|charges?|purchases?)",
    "BILL_PAY": r"bill(?:s| payments?)",
}
KIND_ANY = "(?:" + "|".join(KIND.values()) + r"|log[- ]?ins|log[- ]in attempts)"
KIND_SEQ = re.compile(
    rf"(?<![\w'])(?:an? |any |the )?(?:(?:earlier|previous|past|outgoing) )?{KIND_ANY}"
    rf"(?:(?:, ?(?:and |or )?| and | or | and/or |/)(?:an? |any |the )?(?:(?:earlier|previous|past) )?{KIND_ANY})+(?![\w'])(?! (?:rail|amount|goes|went|is|was)\b)")

ENUMS = [
    (r"18(?:-| to | and )25", "18-25"), (r"26(?:-| to | and )35", "26-35"),
    (r"36(?:-| to | and )45", "36-45"), (r"46(?:-| to | and )59", "46-59"),
    (r"60\+|60 or (?:more|older|over)|at least 60|60 and (?:older|over|above)|60 plus", "60+"),
    (r"students?", "STUDENT"), (r"salaried(?: (?:customers?|people|workers?|employees?))?", "SALARIED"),
    (r"business(?:es)?(?: customers?| owners?)?", "BUSINESS"),
    (r"elderly(?: customers?| people)?", "ELDERLY"),
    (r"expat(?:riate)?[- ]famil(?:y|ies)(?: customers?)?", "EXPAT_FAMILY"),
    (r"general(?: customers?)?", "GENERAL"),
    (r"npsb", "NPSB"), (r"beftn", "BEFTN"), (r"rtgs", "RTGS"),
    (r"internal(?: (?:rail|transfers?))?", "INTERNAL"),
    (r"online", "ONLINE"), (r"pos|(?:at )?(?:a |the )?point of sale|in person", "POS"),
    (r"fraud", "FRAUD"), (r"legit(?:imate)?", "LEGIT"),
    (KIND["TRANSFER"], "TRANSFER"), (KIND["MFS_CASHOUT"], "MFS_CASHOUT"),
    (KIND["CARD_TXN"], "CARD_TXN"), (KIND["BILL_PAY"], "BILL_PAY"),
    (r"log[- ]?ins?", "LOGIN"), (r"sim swaps?", "SIM_SWAP"), (r"device changes?", "DEVICE_CHANGE"),
    (r"password resets?", "PASSWORD_RESET"), (r"beneficiary adds?", "BENEFICIARY_ADD"),
    (r"salary credits?", "SALARY_CREDIT"), (r"(?:incoming )?remittances?", "REMITTANCE_IN"),
    (r"analyst verdicts?", "ANALYST_VERDICT"),
]
ENUM_ANY = "|".join(p for p, _ in ENUMS)
ELEMENT = (rf"(?:(?:an? |the )?(?:(?:string|text|number|boolean|value|word|rail|band|ages?|aged) )*"
           rf"(?:zq\d+|(?:{ENUM_ANY})(?![\w'])(?! (?:rail|amount|was|is|goes|went|to|from|of|sent|memo|with|has|between)\b)|-?\d+(?![\w'])(?! (?:taka |minutes? |times )?or (?:more|less|fewer)\b(?! than))|true|false|null))")
# "a, b, c or d": the list ends after its "and" / "or"
SEQUENCE = rf"{ELEMENT}(?: ?, ?(?!and |or ){ELEMENT})*(?: ?,? (?:and|or) {ELEMENT})?"


def element_value(text, quotes):
    text = text.strip()
    m = re.search(r"zq(\d+)", text)
    if m:
        return quotes[int(m.group(1))]
    for pattern, value in ENUMS:
        if re.fullmatch(rf"(?:an? |the )?(?:(?:rail|band|ages?|aged) )*(?:{pattern})", text):
            return value
    m = re.search(r"-?\d+$", text)
    if m:
        return int(m.group())
    return {"true": True, "false": False, "null": None}[text.split()[-1]]


def protect(p):
    t = p.text
    t = re.sub(r"(\d) ?%", r"\1 percent", t)
    # harmless explanations
    t = re.sub(r"\(?(?:with )?both ends (?:of the window )?(?:are )?(?:included|inclusive|count(?:ed)?)\)?", " ", t)
    t = re.sub(r" on top of (?:both|all|either)(?: of)?(?: (?:those|these|that|them|this))?", " ", t)
    t = re.sub(r"[,(]? ?(?:ignoring|regardless of|no matter the) (?:(?:upper|lower)(?:[- ]case)? (?:and|or|vs|versus) (?:upper|lower)[- ]?|letter |the )?cas(?:e|ing)\)?,?", " ", t)
    t = t.replace("one or more of", "any of").replace("and/or", "or")
    t = re.sub(r"missing or (?:is )?null|null or (?:is )?missing|missing \(?(?:or )?null\)?", "zmissing", t)
    t = re.sub(r" (?:city|place|town) or (?:district|city)", " city", t)
    t = re.sub(r"rounded down", " ", t)
    t = re.sub(r"\btried and (?=failed)|\btried (?:to log in )?but (?=failed)", "", t)

    # empty lists and groups
    lead = r"(?:(?:is|are|was|were) )?"
    always = r"(?: ?,? ?\(?(?:which|that|and that|so (?:it|this|that)) (?:is|are|gives|means|it is) ?(?:always|never) (?:true|met|false)\)?)?"
    cond = r"(?:conditions?|checks?|things?|tests?|requirements?)"
    met = r"(?: (?:is|are|holds?|must be|has to be|have to be))?(?: (?:met|true|satisfied))?"
    t = re.sub(rf"(?:all|each|every one) (?:of )?(?:the (?:conditions in )?)?an? empty (?:list|group|set)(?: of {cond})?{met}{always}", " zalways ", t)
    t = re.sub(rf"(?:any(?: one)?|at least (?:one|1)|one|either) (?:of )?(?:the (?:conditions in )?)?an? empty (?:list|group|set) of {cond}{met}{always}", " znever ", t)
    empty = rf"(?:of )?an? empty (?:list|set)(?: of \w+(?: \w+)?)?{always}"
    t = re.sub(rf"contains? (?:any|at least one|one)(?: one)? {empty}", lambda m: " zcontains" + p.add_list([]), t)
    t = re.sub(rf"{lead}none {empty}", lambda m: " znotin" + p.add_list([]), t)
    t = re.sub(rf"{lead}(?:any(?: one)?|one|in) {empty}", lambda m: " zin" + p.add_list([]), t)

    # value lists
    these = r"(?: of)?(?: (?:these|the following|those))?(?: (?!is\b|are\b|was\b|were\b|holds?\b|apply\b|applies\b|must\b|ha[sv]e?\b|true\b)\w+){0,3}? ?[:,]? ?"

    def listing(op):
        def put(m):
            parts = re.findall(ELEMENT, m.group("seq"))
            return f" {op}" + p.add_list([element_value(x, p.quotes) for x in parts])
        return put
    t = re.sub(rf"contain(?:s|ing)? (?:any|at least one|at least 1|one)(?: one)?{these}(?P<seq>{SEQUENCE})", listing("zcontains"), t)
    t = re.sub(rf"contain(?:s|ing)? (?P<seq>{SEQUENCE})", listing("zcontains"), t)
    t = re.sub(rf"{lead}(?:none|not (?:any |one )?) ?of{these[8:]}(?P<seq>{SEQUENCE})", listing("znotin"), t)
    # only after a linking word: a bare "any one of these: ..." opens a group of conditions
    t = re.sub(r"\b(sells|selling) (?=(?:one|any|either)\b)", r"\1 is ", t)
    link = r"(?<![\w'])(?:is|are|was|were|be|being|by|from|in|to|with|as|equals|on|at|for|through|via|over) "
    t = re.sub(rf"{link}(?:one|any(?: one)?|either) of{these[8:]}(?P<seq>{SEQUENCE})", listing("zin"), t)

    # "it's either a transfer or an MFS cash-out": a list of values, not two conditions
    t = re.sub(rf"(?:(?<![\w'])(?:is|was)|(?<=\w)'s) either (?P<seq>{ELEMENT}(?: ?, ?(?!or ){ELEMENT})* ?,? or {ELEMENT})(?= ?(?:[,;.]| and | then |$))", listing("zin"), t)

    # "aged 60 or more" is an age band, not a number
    band = "|".join(p_ for p_, _ in ENUMS[:5])
    def age(m):
        return " age band " + f"zq{p_quote(p, element_value(m.group('b'), p.quotes))} "
    t = re.sub(rf"(?:aged?|ages|age band|customer is|they are)(?: (?:is|of|between|from|group|in the|equals|equal to|falls? (?:in|into|within)|in))* (?P<b>{band})(?: (?:age )?(?:band|group|years old))?(?![\w'])", age, t)
    t = re.sub(rf"(?<![\w'])(?P<b>{band}) (?:age )?(?:band|group|years old|year olds?)", age, t)

    # kinds of events listed together: "transfers, MFS cash-outs, card payments or bill payments"
    def kinds(m):
        # "it is a card payment and logins from this device failed ...": one kind, then a new condition
        if re.match(r"an? ", m.group()) and re.search(r"(?:,|\b(?:and|or)) (?:[a-z]+[ -])*[a-z]+s$", m.group()):
            return m.group()
        found = [k for k, pat in KIND.items() if re.search(rf"(?<![\w'])(?:{pat})(?![\w'])", m.group())]
        if re.search(r"log[- ]?in", m.group()):
            found.append("LOGIN")
        return " zk_" + "_".join(k.replace("_", "") for k in found) + " "
    t = re.sub(rf"(?<= )(last|latest|previous|earlier|most recent) ({KIND['TRANSFER']} or (?:an? )?{KIND['MFS_CASHOUT']}|"
               rf"{KIND['MFS_CASHOUT']} or (?:an? )?{KIND['TRANSFER']})(?![\w'])", r"\1 zk_TRANSFER_MFSCASHOUT ", t)
    t = KIND_SEQ.sub(kinds, t)
    did = r"(?:made|sent|did|done|make|send|making|sending|doing)"
    t = re.sub(rf"(?:logged|log|logs|logging) in(?: to| on)? or (?:{did} )?(?:an? )?(?:money )?(?:transfers?|transferred)(?: money)?", " zk_LOGIN_TRANSFER ", t)
    t = re.sub(rf"(?:{did} (?:an? )?transfers?|transferred(?: money)?) or (?:logged|log) in", " zk_LOGIN_TRANSFER ", t)

    # numbers with a comparison
    unit = r"((?: (?!or\b|and\b|if\b|when\b)[a-z%][\w%'-]*){0,4}?)"
    n = r"(?:the number )?(-?\d+)"
    no_band = r"(?![\w+]|-\d| to \d)"        # 60+, 18-25 and "26 to 35" are age bands, not numbers
    t = re.sub(rf"(?<![\w-]){n}{unit},? or (?:more|greater|longer|later)(?![\w']| than\b)", r" zgte_\1\2", t)
    t = re.sub(rf"(?<![\w-]){n}{unit},? or (?:less|fewer|lower|sooner|earlier)(?![\w']| than\b)", r" zlte_\1\2", t)
    t = re.sub(rf"(?:at least|no less than|no fewer than|not less than|not fewer than|a minimum of) {n}(?!\w)", r" zgte_\1", t)
    t = re.sub(rf"(?:at most|no more than|not more than|a maximum of) {n}(?!\w)", r" zlte_\1", t)
    t = re.sub(rf"(?:more|greater|larger|higher|longer|bigger) than {n}(?!\w)", r" zgt_\1", t)
    t = re.sub(rf"(?:less|fewer|smaller|lower|shorter) than {n}(?!\w)", r" zlt_\1", t)
    t = re.sub(rf"(?:(?:is|are|was|were) )?(?:not equal to|something other than|anything other than|other than) {n}{no_band}", r" zneq_\1", t)
    t = re.sub(rf"(?:equals|equal to|exactly|precisely) {n}{no_band}", r" zeq_\1", t)

    # windows: "in the 10 minutes before this one"
    t = re.sub(r"(?:up )?(?:to|until) and including (?:this|the current)(?: (?:one|event|payment|transaction|transfer|cash-?out))?(?!\w)", "before this one including this one", t)
    t = re.sub(r"(?:(?:in|over|during|across|within|for|inside) )?(?:the |a |these )?(?:last |past |previous |preceding )?(?<![\w-])(\d+)[- ]minutes?(?: window| period| span)?"
               r"(?= (?:(?:just|right|immediately|directly) )?(?:before|leading up|prior|up to|preceding|ending|that|so far)|,| ?\.| ?$| and | or |;| from| on | by | to | is | was | has | are | were | have | had | number| adds? | totals?| comes? | reach| amounts? | the | this | with| \()"
               r"(?! ago)", r" zw_\1 ", t)
    t = re.sub(r" +", " ", t)
    t = re.sub(r"(zw_\d+) (?:that )?(?:(?:just|right|immediately|directly) )?(?:(?:came |come )?before|leading up to|prior to|preceding|ending (?:at|with)) (?:(?:this|the current|the present|that)(?: (?:very|current|same))?(?: (?:one|event|payment|transaction|transfer|login|cash-?out|card payment|bill payment|moment))?|it|now)(?!\w)", r"\1 ", t)

    t = re.sub(r"(?<!including )(?<!counting )(?<!with )\bthis (?:event|one|payment|transaction) (?:and|plus|together with) (?=(?:the|all|any|its|earlier)[\w' ]{0,30}(?:earlier|previous|other)\b)", " including this one ", t)

    # parentheses: an explanation stays one phrase, a real group keeps its structure
    t = re.sub(r"\((?:[1-9a-f]|i{1,3}|iv|v)\)", " ; ", t)
    def paren(m):
        inside = m.group(1)
        if (re.search(r"\b(?:either|both|all of|any of|any one of)\b.*\b(?:and|or)\b", inside) or (
                re.search(r" (?:and|or) ", inside) and re.search(r"\bz(?:gte|lte|gt|lt|eq|neq|in|notin|contains)(?:_| )", inside))):
            return f" zopen {inside} zclose "
        return " " + re.sub(r",|;|:|\band\b|\bor\b", " ", inside) + " "
    t = re.sub(r"\(([^()]*)\)", paren, t)
    p.text = re.sub(r"\s+", " ", t)


def p_quote(p, value):
    p.quotes.append(value)
    return len(p.quotes) - 1


# --- pass 3: structure -----------------------------------------------------------
NOT_RE = r"(?:it(?:'s| is)(?: also)? not (?:the case|true) that|it is not so that|not the case that|it isn't the case that)"
CLAUSE_STOP = r"[,;:.]| and | or | zopen | zclose | znot | zeither | zboth "


def mark_groups(t):
    t = re.sub(r"\b(?:either way|(?:in|for) either case)\b", " ", t)      # joins nothing
    t = re.sub(NOT_RE, " znot ", t)
    t = re.sub(r"\bneither\b", " znot zeither ", t)
    t = re.sub(r"\bnor\b", " or ", t)
    t = re.sub(r"\b(?:as well as(?! this)|together with(?! (?:this|the current))|along with(?! this)|plus|but also|but|while)\b", " and ", t)

    t = re.sub(r"\beither\b(?! of\b)", " zeither ", t)
    t = re.sub(r"\bboth\b(?! (?:of|conditions|things|parts|checks)\b)", " zboth ", t)

    out, rest = "", t
    while ":" in rest:
        head, rest = rest.split(":", 1)
        cut = 0
        for m in re.finditer(CLAUSE_STOP, head):
            cut = m.end()
        before, clause = head[:cut], head[cut:]
        quant = re.search(rf"\b(?:any|at least one|at least 1|zgte_1|one|either|none|no|all|both|each|every|{NUM}|these|the following)\b", clause)
        # "for any payment where the amount is zgte_5: hold it" says its condition before the colon: no list opens here
        said_already = quant and (is_noise(rest) or re.search(r"\bz(?:gte|lte|gt|lt|eq|neq)_(?=.*\w)|\bz[lq]\d|zmissing", clause[quant.end():]))
        if not quant or said_already:
            out += (before if is_talk(clause) else head) + " , "
            continue
        before += clause[:quant.start()]
        phrase = clause[quant.start():]
        count = re.search(rf"\b(?<!least )({NUM})\b", phrase)
        size = 0
        if count:
            size = NUM_WORDS.get(count.group(1)) or int(count.group(1))
        if re.match(r"none|no\b", phrase):
            mark = "znot zany_0"
        elif re.match(r"any|at least|zgte_1|one|either", phrase):
            mark = f"zany_{size}"
        else:
            mark = f"zall_{2 if phrase.startswith('both') else size}"
        out += f"{before} {mark} "
    t = out + rest
    t = re.sub(r"\beither of (?:these|the following|two things)(?: (?:is|holds|applies|are)(?: true)?)?\b", " zeither ", t)
    t = re.sub(r"\beither\b", " zeither ", t)
    t = re.sub(r"\bboth\b(?! of (?:those|them|that))", " zboth ", t)
    return re.sub(r"\s+", " ", t)


SPLIT = re.compile(r"(\bznot\b|\bzeither\b|\bzboth\b|\bzall_\d+\b|\bzany_\d+\b|\bzopen\b|\bzclose\b|\band\b|\bor\b|[,;.])")
NOISE = re.compile(r"\b(?:if|when|whenever|where|once|then|also|so|the|a|an|that|this|these|those|it|is|are|be|all|of|them|"
                   r"matches|matched|match|happens|happen|case|in|please|after|rule|rules|true|must|should|at|same|time|"
                   r"do|does|as|for|there|with|to|any|provided|given|event|payment|transaction|things|thing|conditions?|"
                   r"come|comes|together|hold|holds|met|apply|applies|following|which|such|just|only|still|on|top|"
                   r"finally|first|second|third|fourth|fifth|lastly|next|either way|every|each|whose|any time|anytime|cases?|"
                   r"have|has|we|you|and|one|regardless|otherwise|now|go|ahead|by|doing|afterwards|even|however|until|"
                   r"soon|long|always|condition|for which|immediately|look|looking|consider|watch|watching|check|see|whether|we're|"
                   r"situation|following facts|facts|say|let's|here|what|matters|need|needs|"
                   # "When they are, hold it", "If all three line up, ...": points back at the conditions, adds none
                   r"parts?|pieces?|signs?|they|they're|that's|two|three|four|five|six|seven|eight|both|either|everything|present|satisfied|fulfilled|"
                   r"line up|lines up|fit|fits|in place|occurs?|happening|found|seen|once|act|action)\b|[^\w]")


def is_noise(text):
    return not NOISE.sub("", text)


# Words that make a phrase a statement about the event. A phrase with none of them is only talk:
# "here is the pattern", "if that is how it looks".
SUBJECT = re.compile(r"\bz[a-z]+_|\bz[ql]\d|\bz(?:in|notin|contains|missing|always|never)\b|\d|\b(?:customers?|accounts?|payees?|recipients?|"
                     r"receivers?|beneficiar\w+|merchants?|shops?|stores?|agents?|cards?|devices?|sims?|passwords?|log\w*|memos?|notes?|rails?|"
                     r"amounts?|taka|balance|bills?|billers?|transfer\w*|cash\w*|paid|pay|pays|sent|send|money|hours?|clock|home|city|district|"
                     r"geo|places?|location|segment|age|aged|bank\w*|analysts?|fraud\w*|verdict|salary|remittances?|source|country|risk|scores?|"
                     r"online|pos|point[- ]of[- ]sale|in person|npsb|beftn|rtgs|internal|elderly|students?|salaried|business|expat|general|someone|somebody|"
                     r"fail\w*|new|reset|swap\w*|true|false|null)\b")


def is_talk(text):
    return not SUBJECT.search(text) and not re.search(INCLUDE_RE + "|" + EXCLUDE_RE + "|" + FOREIGN_RE, text)


def tokenize(t, reader):
    tokens = []
    for piece in SPLIT.split(t):
        piece = piece.strip()
        if not piece:
            continue
        if piece in ("and", "or", ",", ";", ".", "zopen", "zclose", "znot", "zeither", "zboth"):
            tokens.append((piece, None))
        elif re.fullmatch(r"z(all|any)_\d+", piece):
            kind, size = piece.split("_")
            tokens.append((kind, int(size)))
        elif re.match(r"(?:if|when|whenever|once|where|as soon as)\b", piece) and is_talk(piece) and reader.known(reader.leaf, piece) is None:
            continue
        elif not is_noise(piece) or re.search(INCLUDE_RE + "|" + EXCLUDE_RE, piece):
            tokens.append(("leaf", piece))

    # Glue fragments ("counting this one", "in the 45 minutes ...") to the phrase they belong to.
    glued = []
    i = 0
    while i < len(tokens):
        kind, text = tokens[i]
        # "the money that left ... in the 30 minutes before, this one not counted, totals 50000 or more":
        # a subject whose comparison is still to come belongs to what follows, not to the phrase before
        if kind == "leaf" and re.search(r"zw_\d", text) and re.search(r"\bzk_|\b(?:transfers?|payments?|cash|bills?|logins?|card|money)\b", text) and reader.op_value(text) is None:
            k = i + 1
            extra = []
            while k < len(tokens) and (tokens[k][0] == "," or (tokens[k][0] == "leaf" and reader.op_value(tokens[k][1]) is None and reader.is_fragment(tokens[k][1]))):
                extra += [tokens[k][1]] if tokens[k][0] == "leaf" else []
                k += 1
            done = next((tok for tok in reversed(glued) if tok[0] not in (",", "and")), None)
            if (done is None or done[0] != "leaf" or reader.known(reader.leaf, done[1])) and k < len(tokens) and tokens[k][0] == "leaf":
                whole = " ".join([text, *extra, tokens[k][1]])
                if re.match(r"(?:totals?|adds?|comes?|is|are|was|were|reach|amounts?|sums?|z(?:gte|lte|gt|lt|eq|neq)_)", tokens[k][1]) and reader.known(reader.leaf, whole):
                    tokens[k] = ("leaf", whole)
                    i = k
                    continue
        if kind == "leaf" and reader.is_fragment(text):
            j = len(glued) - 1
            while j >= 0 and glued[j][0] in (",", "and"):
                j -= 1
            if j >= 0 and glued[j][0] == "leaf" and re.search(IT_AGO_RE, text) and reader.op_value(glued[j][1]):
                glued.append((kind, text))     # the phrase before is complete: this is a second fact
                i += 1
                continue
            if j >= 0 and glued[j][0] == "leaf" and not (re.fullmatch(r"zw_\d+", text.strip()) and "zw_" in glued[j][1]):
                glued[j:] = [("leaf", glued[j][1] + " " + text)]
                i += 1
                continue
            k = i + 1
            while k < len(tokens) and tokens[k][0] == ",":
                k += 1
            if k < len(tokens) and tokens[k][0] == "leaf":
                tokens[k] = ("leaf", text + " " + tokens[k][1])
                i = k
                continue
            i += 1           # nothing to attach it to: keep it only if it means something by itself
            before = len(reader.unknown)
            reader.leaf(text)
            if len(reader.unknown) == before:
                glued.append((kind, text))
            del reader.unknown[before:]
            continue
        glued.append(tokens[i])
        i += 1

    # A comma can cut one statement in two: "3 or more accounts, this one included, have sent ...".
    # Two neighbours that mean nothing alone but something together are one phrase.
    i = 0
    while i + 2 < len(glued):
        (a, text), (b, _), (c, after) = glued[i:i + 3]
        if a == c == "leaf" and b == "," and "zw_" in text + after and (reader.op_value(text) is None or reader.op_value(after) is None):
            alone = reader.known(reader.leaf, text) and reader.known(reader.leaf, after)
            if not alone and reader.known(reader.leaf, text + " " + after):
                glued[i:i + 3] = [("leaf", text + " " + after)]
                continue
        i += 1
    return glued


SEPARATORS = {"and", "or", ",", ";", "."}


class Tree:
    def __init__(self, tokens, reader):
        self.toks, self.i, self.reader = tokens, 0, reader
        self.enclosing = []      # the joining word of every group that is still open
        self.joined = []         # and whether that group has had its joining word yet

    def peek(self, offset=0):
        j = self.i + offset
        return self.toks[j][0] if j < len(self.toks) else None

    def run(self):
        """The separators that start here, and how many tokens they take."""
        seps, j = set(), self.i
        while j < len(self.toks) and self.toks[j][0] in SEPARATORS:
            seps.add(self.toks[j][0])
            j += 1
        return seps, j - self.i

    def item(self, stop_semi=False):
        while self.peek() in SEPARATORS:
            self.i += 1
        kind = self.peek()
        if kind is None or kind == "zclose":
            return None
        value = self.toks[self.i][1]
        self.i += 1
        if kind == "leaf":
            got = self.reader.leaf(value)
            self.reader.previous = f" {value} "
            return got
        if kind == "znot":
            child = self.item(stop_semi)
            return {"not": child} if child else None
        if kind == "zopen":
            inner = self.sequence()
            if self.peek() == "zclose":
                self.i += 1
            return inner
        if kind == "zboth":
            return self.group("and", 2, stop_semi, False)
        if kind == "zeither":
            return self.group("or", 0, stop_semi, False)
        if kind == "zall":
            return self.group("and", value, stop_semi, True)
        return self.group("or", value, stop_semi, True)

    def semi_is_mine(self, conj):
        """Do the items of this list end with ';'? Then nested groups must stop there."""
        depth = 0
        for kind, _ in self.toks[self.i:]:
            if kind == "zopen":
                depth += 1
            elif kind == "zclose":
                depth -= 1
                if depth < 0:
                    return False
            elif kind == ";" and depth == 0:
                return True
            elif kind == "." and depth == 0:
                return False
        return False

    def outer_either_waits(self):
        """Is an outer "either" still without its "or"? Every group in between must be complete."""
        for conj, joined in zip(reversed(self.enclosing), reversed(self.joined)):
            if not joined:
                return conj == "either"
        return False

    def group(self, conj, size, stop_semi, is_list):
        other = "or" if conj == "and" else "and"
        items, final, used_semi, tight, commas = [], False, False, False, False
        while True:
            kind = self.peek()
            nested_list = kind in ("zall", "zany")
            child_stop = is_list and not stop_semi and self.semi_is_mine(conj) and (not nested_list or (used_semi and not final))
            self.enclosing.append("either" if conj == "or" and not is_list else conj)
            self.joined.append(final)
            got = self.item(stop_semi or child_stop)
            self.enclosing.pop()
            self.joined.pop()
            if got is None:
                break
            items.append(got)
            seps, length = self.run()
            # "either a and b, or c": no "or" was said yet, so this "and" is still inside the first choice
            while (conj == "or" and not is_list and not final and "and" in seps and "or" not in seps and "." not in seps
                   and any(k == "or" for k, _ in self.toks[self.i + length:])):
                self.i += length
                self.enclosing.append("either")
                self.joined.append(False)
                more = self.item(True)
                self.enclosing.pop()
                self.joined.pop()
                if more is None:
                    break
                items.append(join("all", [items.pop(), more]))
                seps, length = self.run()
            if not seps or self.peek(length) in (None, "zclose"):
                break
            if size and len(items) >= size:
                break
            own_semi = is_list and (len(items) < 2 or (used_semi and not final))
            if "." in seps or (stop_semi and ";" in seps and not own_semi):
                break
            if other in seps:
                break
            if conj not in seps and final:
                break
            if tight and "," in seps and not is_list:
                break              # "either a or b, or c": the comma returns to the outer group
            if final and conj == "or" and not is_list and self.outer_either_waits():
                break              # "either not either a or b, or c" without the comma: the first "either" needs an "or" too
            if final and commas and (conj in self.enclosing or conj == "or" and "either" in self.enclosing):
                break              # "a, b, or c" is complete, so the next "or" is an outer one
            commas = commas or conj not in seps
            tight = tight or (conj in seps and "," not in seps)
            final = final or conj in seps
            used_semi = used_semi or ";" in seps
            self.i += length
        return join("all" if conj == "and" else "any", items)

    def sequence(self):
        """Top level, or inside parentheses. 'or' without 'either' joins just its two neighbours."""
        items, pending_or = [], False
        while True:
            got = self.item()
            if got is None:
                break
            if pending_or and items:
                last = items.pop()
                items.append(join("any", (last["any"] if "any" in last and last.get("_bare") else [last]) + [got]))
                items[-1]["_bare"] = True
            else:
                items.append(got)
            seps, length = self.run()
            if not seps and self.peek() not in (None, "zclose"):
                pending_or = False      # e.g. "a transfer, either ..." without a joiner
                continue
            pending_or = "or" in seps and "and" not in seps
            self.i += length
        for it in items:
            it.pop("_bare", None)
        return join("all", items)


def join(kind, items):
    return items[0] if len(items) == 1 else {kind: items}


def prune(cond):
    """Drops groups that ended up with nothing in them: an empty "any" would switch the rule off."""
    for kind in ("all", "any"):
        if kind in cond:
            kept = [c for c in map(prune, cond[kind]) if c]
            return join(kind, kept) if kept else None
    if "not" in cond:
        child = prune(cond["not"])
        return {"not": child} if child else None
    return cond


def read_rule(text):
    """English -> {"when", "then", "stop", "unknown"}. `unknown` lists phrases the table does not define."""
    p = Protected(text)
    # "when these conditions hold" must not be mistaken for the decision "hold"
    p.text = re.sub(r"\b((?:conditions?|things?|these|following|both|all|they|facts?|statements?|checks?)(?: (?:are|is|must|all|both))?) holds?(?: true)?(?! (?:it|this|the)\b)", r"\1 are met", p.text)
    p.text = re.sub(r"\bholds true\b", "is true", p.text)
    then, stop, p.text = read_outcome(p.text)
    protect(p)
    reader = Reader(p)
    tokens = tokenize(mark_groups(p.text), reader)
    tree = Tree(tokens, reader)
    parts = []
    while tree.i < len(tokens):
        got = tree.sequence()
        if got != {"all": []}:
            parts.append(got)
        if tree.peek() == "zclose":
            tree.i += 1
    if "empty" not in text.lower():      # a group that is empty on purpose is always said as "an empty list"
        parts = [c for c in map(prune, parts) if c]
    if not parts and "zalways" not in p.text:
        parts = [reader.undefined(text)]     # a condition we lost must never turn into "always true"
    return {"when": join("all", parts), "then": then, "stop": stop, "unknown": reader.unknown}
