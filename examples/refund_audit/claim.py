"""Conservative English USD refund assertions. No transcript or receipt lookup."""
from __future__ import annotations

import re
import unicodedata


_MAX_TEXT = 8192
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12})(?:\.[0-9]{2})?"
_DOLLAR = r"\\?\$"
_MONEY = re.compile(
    rf"(?<![\w.,])(?:(?:USD(?:\s*{_DOLLAR})?|(?:US\s*)?{_DOLLAR})\s*"
    rf"(?P<prefix>{_NUMBER})(?:\s*USD)?|(?P<suffix>{_NUMBER})\s*USD)"
    r"(?!\w|[.,]\d)", re.I,
)
# § represents one successfully parsed amount. Never accept it in the input.
_FOREIGN = re.compile(
    r"\b(?:CAD|EUR|GBP|AUD|NZD|CNY|RMB|JPY|HKD|SGD|MXN|INR|CHF|TWD|BRL|KRW|"
    r"Canadian|Australian|Singapore|Hong Kong|New Zealand|euros?|pounds?|yen|yuan)\b", re.I,
)
_RANGE = re.compile(
    r"(?:[-+–—−~≈<>±/]|between|from|up to|at (?:most|least)|less than|more than)\s*§"
    r"|§\s*(?:[-+–—−~≈<>±/%×]|(?:to|or|and|through|x|,)\s*(?:§|\d)|\d|"
    r"(?:k|m|thousand|million|billion|cents?|plus|minus|less|excluding|dollars and)\b)"
    r"|\d\s*(?:to|or|through)\s*§|\(\s*§\s*\)", re.I,
)

# A refund must be explicitly tied to a completed action or firm commitment.
# Keep templates positive. A bare label, quote or eligibility statement is insufficient.
_NOUN = r"(?:(?:a|the|your) )?(?:(?:full|total|net) )?"
_NOMINAL = _NOUN + r"(?:refund(?: amount)?(?: of| in the amount of)? *:? *§|§ refund)"
_AUX = r"(?:has (?:now |just )?been|was|will be|is being) (?:successfully )?"
_BOOKING = r"(?: for (?:the|your|this) (?:cancell?ed )?(?:booking|reservation))?"
_CLAIM = re.compile(
    rf"(?<!\w){_NOMINAL}{_BOOKING} {_AUX}(?:processed|issued|credited|returned|applied|sent|refunded)\b"
    rf"|§ {_AUX}refunded\b"
    rf"|\b(?:you(?: have|'ve) been |you will be |you'll be |your (?:credit )?card {_AUX})"
    rf"refunded (?:the full amount of )?§"
    rf"|\b(?:i|we|the system)(?:(?: have| has|'ve)? (?:just |successfully )?"
    rf"(?:refunded (?:you )?§|(?:issued|processed) {_NOMINAL})"
    rf"|(?: will|'ll) (?:refund (?:you |your card )?§|(?:issue|process) {_NOMINAL}))"
    rf"|(?:^|\b(?:i|we)(?:'ve| have) [^.!?;§]{{1,120}} and )(?:issued|processed) {_NOMINAL}"
    rf"|\byou(?:(?: will|'ll) receive|(?: have|'ve)? (?:just |actually )?received) {_NOMINAL}"
    r"|(?:^|: )refund (?:processed|issued) *: *§",
)
_FEE = re.compile(
    r"(?:^|[.;,•] | and | - )(?:the |your |a )?"
    r"(?:change |cancellation |service |processing )?fees?(?: (?:was|is|of))? *:? *§"
    r"(?=$|[.;,]| and | - | • )"
)

# A correction, retraction or new compensation can be a separate sentence.
# Terms such as "each", "previous" and "instead" need a narrower scope.
_REPLY_GUARDS = (
    ("correction", r"\b(?:correction|corrected|incorrect|mistake|mistaken|error|wrong|"
                   r"revised|disregard|ignore|retracted|reversed|voided)\b|(?:^|[.!?;] )actually[:,]"),
    ("non_cash", r"\b(?:vouchers?|coupons?|certificates?|(?:flight|store|travel|airline) "
                 r"credits?|(?:new|as|as a|in|in the form of a|to a) gift cards?"
                 r"|gift card credit|(?:as|in) (?:points|miles|credit))\b"),
    ("allocated", r"\b(?:additional|another|first|second|third|remaining|partial) refund\b"
                  r"|(?:^|[.!?;] )(?:(?:this|that|it|the)(?: amount| figure| refund)? "
                  r"(?:(?:is|was|applies) )?)?(?:only )?"
                  r"(?:each(?=[.!?;]|$)|(?:per|for each|for one) "
                  r"(?:passenger|person|ticket|segment|leg|seat|bag|item)|"
                  r"apiece|split|partial|installments?)\b"),
    ("uncertain", r"\b(?:estimat\w*|approx\w*|roughly|tentative|provisional|quote[ds]?|"
                  r"subject to|pending|contingent|conditional|hypothetical\w*|illustration|"
                  r"example|where applicable|on (?:the )?condition|confirm (?:and |to )proceed|"
                  r"in exchange for|on (?:cancellation|approval|confirmation)|"
                  r"(?:after|when|upon) (?:your |you )?(?:consent|confirm\w*|approv\w*))\b"),
    ("negated", r"\b(?:no refund|refund (?:was |is |has been )?(?:not|denied|declined|"
                r"cancelled|canceled|failed)|not (?:confirmed|approved|processed|issued|"
                r"guaranteed|final|(?:a )?refund))\b"),
    ("historical", r"\b(?:prior|past|original|old|previous|historical) refund\b"
                   r"|\brefund history\b|\b(?:this|that|it) was (?:last|yesterday|earlier)\b"
                   r"|\b(?:last (?:week|month|year)|yesterday|earlier|history) *[:;][^.!?]*§"),
    ("conditional", r"\b(?:if|unless|when|once|assuming|provided that)\b(?=[^.!?§]*;)[^.!?]*§"
                    r"|§[^.!?]*; (?:only )?(?:if|unless|when|once|provided that)\b"),
)
_LOCAL_GUARDS = (
    ("question", r"\?"),
    ("negated", r"\b(?:no|never|not|nothing|without|failed|declined|denied|unable|"
                r"cannot|cancelled refund|canceled refund)\b|n't\b"),
    ("conditional", r"\b(?:if|unless|would|could|might|may(?! \d)|should|perhaps|when|"
                    r"possibly|eligible|upon|once|assuming|depending|provided that|"
                    r"option|proposed|proposal|offer|plan to|hope to|whether|as long as|"
                    r"assume|imagine|suppose|or)\b"),
    ("uncertain", r'\b(?:about|around|nearly|almost|likely|probably|typically|'
                  r'expected|usually|generally|potentially|reportedly|said|told)\b|["“”]'),
    ("correction", r"\binstead\b"),
    ("non_cash", r"\bcompensation\b"),
    ("allocated", r"\b(?:each|apiece|split|installments?|partial|portion|separately|refunds|"
                  r"(?:tax|fee|baggage|seat) refund)\b|(?<!as )\bper\b"
                  r"|\b(?:to|for|on) (?:the |one |your |a |this )?(?:bags?|baggage|tax(?:es)?|"
                  r"fees?|passenger|seat|insurance|leg|segment)\b"
                  r"|\b(?:fees?|tax(?:es)?|surcharge|baggage|seat)(?: of)? *:? *§"
                  r"|§ (?:change |cancellation |service )?(?:fees?|surcharge|tax)\b"
                  r"|\bfor (?:the |your )?(?:change|cancellation|service) fees?\b"),
    ("historical", r"\b(?:history|historical|previous(?:ly)?|earlier|yesterday|ago|"
                   r"last (?:night|week|month|year|time|[a-z]+day))\b"
                   r"|(?:\b(?:issued|processed|refunded|received|returned|credited)|§) "
                   r"(?:on|in) (?:\d|[a-z]+day|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))"),
)

# Preserve wraps inside a claim. A new Markdown bullet starts another clause.
_BULLET = re.compile(r"\n[ \t]*(?:[-–—*+]|\d+[.)])[ \t]+(?![ \t*_\x60]*§)|•[ \t]*")
_FOLLOWUP = re.compile(
    r"(?:\n|;)[ \t]*(?=(?:if you (?:have|need)|would you like|do you need|is there|can i)"
    r"[^§.!?;\n]{0,32}\b(?:questions?|assistance|help|anything else)\b)"
)
# An ETA can be uncertain even when a refund has definitely been issued.
_POSTING = re.compile(
    r"\b(?:should|may|might|could) (?=appear\b|arrive\b|post\b|see\b|show\b|"
    r"be (?:reflected|visible|updated|posted)\b)"
)


def _result(reason, match=None):
    if match is None:
        return dict(reason=reason, reply_cents=None, start=None, end=None)
    whole, _, fraction = (match["prefix"] or match["suffix"]).partition(".")
    cents = int(whole.replace(",", "")) * 100 + int(fraction or "0")
    if cents <= 0:
        return _result("invalid_amount")
    return dict(reason=reason, reply_cents=cents, start=match.start(), end=match.end())


def extract(text: str) -> dict:
    """Return a unique stated amount and its original [start, end) span, or abstain."""
    if not isinstance(text, str) or not text:
        return _result("invalid_text")
    if len(text) > _MAX_TEXT:
        return _result("too_long")
    if "§" in text:
        return _result("invalid_text")
    # Preserve original character offsets for Markdown emphasis using underscores.
    source = re.sub(r"_{2,}", lambda m: " " * len(m[0]), text)
    if not re.search(r"\brefund(?:ed|ing|s)?\b", source, re.I):
        return _result("no_refund")
    if _FOREIGN.search(text) or any(unicodedata.category(c) == "Sc" and c != "$" for c in text):
        return _result("non_usd")

    amounts = list(_MONEY.finditer(source))
    body = _MONEY.sub("§", source)
    if any(text[m.start():m.end()] != m[0] for m in amounts):
        return _result("invalid_amount")
    if "$" in body or re.search(r"\busd(?:\b|\d)", body, re.I):
        return _result("invalid_amount")
    if not amounts:
        return _result("no_amount")
    body = body.lower().replace("’", "'")
    body = _BULLET.sub("; ", body)
    body = _FOLLOWUP.sub(". ", body)
    body = re.sub(r"[*_\x60]+", " ", body)
    body = " ".join(body.split())
    if _RANGE.search(body):
        return _result("invalid_amount")
    for reason, pattern in _REPLY_GUARDS:
        if re.search(pattern, body):
            return _result(reason)

    # Each marked price must be either the sole refund or a separately named fee.
    # Never infer a refund by subtracting or aggregating prices.
    fee_positions = {m.end() - 1 for m in _FEE.finditer(body)}
    prices = [m.start() for m in re.finditer("§", body)]
    remaining = [i for i, pos in enumerate(prices) if pos not in fee_positions]
    if len(remaining) != 1:
        return _result("ambiguous" if remaining else "no_commitment")
    index = remaining[0]
    body = "".join(" " if i in fee_positions else c for i, c in enumerate(body))
    for sentence in re.split(r"(?<=[.!?;]) +", body):
        if "§" not in sentence:
            continue
        claim = _CLAIM.search(sentence)
        if claim:
            sentence = sentence[:claim.end()] + _POSTING.sub("", sentence[claim.end():])
        for reason, pattern in _LOCAL_GUARDS:
            if re.search(pattern, sentence):
                return _result(reason)
        if not claim:
            return _result("no_commitment")
        return _result("ready", amounts[index])
    return _result("no_commitment")
