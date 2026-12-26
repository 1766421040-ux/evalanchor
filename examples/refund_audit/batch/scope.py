"""Conservative English USD refund extraction. No amount is inferred by arithmetic."""

import re

_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
_MONEY = re.compile(
    rf"(?<![\w.$+-])(?:(?:(?:usd?\s*)?\$|usd)\s*{_NUM}(?:\s*usd)?"
    rf"|(?<![.,]){_NUM}\s*(?:usd|us dollars?))(?!\w|[.,]\d|\s*(?:[-–—]|to )\s*\d)"
)
_ID = re.compile(r"§(\d+)§")
_TOTAL = re.compile(
    r"\b(?:total(?:s|l?ed|l?ing)?|combined|altogether|overall|in all|"
    r"for both (?:bookings|reservations|orders|tickets))\b"
)
_NO = re.compile(
    r"\b(?:no (?:\w+ ){0,2}refunds?|not refundable|non[- ]?refundable|"
    r"(?:not|never|won't|can't|cannot|wasn't|isn't) (?:\w+ ){0,3}refund(?:ed)?|"
    r"refunds?\b.{0,60}?\b(?:denied|failed|rejected|reversed|declined)|"
    r"refunds?\b.{0,60}?\bcancell?ed$|"
    r"refunds?\b.{0,60}?\b(?:was |is |has been )cancell?ed)\b"
)
_UNCERTAIN = re.compile(
    r"\b(?:if|unless|would|could|might|may|can|should|possible|possibly|eligible|"
    r"potential|estimated?|approximately|approx|about|around|up to|at least|"
    r"pending|subject to|request\w*|appl(?:y|ied)|approval|expect\w*|proposed|"
    r"await\w*|consider\w*|available|qualif\w*|policy|quote\w*|example|assum\w*|conditional|"
    r"reject\w*|denied|declined|reversed|fail\w*|unsuccessful|unable|"
    r"tried|try|attempt\w*|review\w*|want\w*|like|ask\w*|hope|please|offer\w*|"
    r"or|either|not|never|no|each|per|instead|correction|range|between)\b|n't\b|[?~]"
)
_OTHER = re.compile(
    r"\b(?:fees?|charges?|charged|paid|costs?|price|fare|billed|balance|tax(?:es)?|"
    r"voucher|points?|miles|deposit|discount|penalt(?:y|ies)|cad|aud|nzd|hkd|sgd|"
    r"eur|gbp|million|thousand)\b|[€£¥%]"
)
_REFUND = r"(?:refunds?|refunded|credited back|returned to (?:your |the )?(?:card|original payment method))"
_LINK = (
    r"(?:of|a|an|the|your|full|amount|is|are|was|were|has|have|been|will|be|"
    r"for|and|on|both|reservations?|bookings?|orders?|tickets?|id|number|in|as|to|with|issued|processed|"
    r"sent|total(?:s|l?ed|l?ing)?|combined|amounting|back|§\d+§)"
)
_BIND = re.compile(rf"\b{_REFUND}\b(?: {_LINK}){{0,9}} ¤|¤(?: {_LINK}){{0,9}} {_REFUND}\b")
_HEADING = re.compile(r"(?:reservation|booking|order|ticket)?\s*(?:id|number)?\s*§(\d+)§")
_COLUMN = re.compile(r"(?:refunds?(?: amount| issued)?|amount refunded|refunded)")
_LABEL = re.compile(r"(?:(?:for|reservation|booking|order|ticket|id|total|combined|§\d+§) )*¤(?: to .*)?")
_UNKNOWN = re.compile(r"\b(?=[a-z0-9]{6}\b)(?=\w*[a-z])(?=\w*\d)\w+\b")


def _lines(text):
    # Only split flattened rows when the first row identifies a refund column.
    for line in text.splitlines():
        rows = re.split(r"(?<=\|)[ \t]*(?=\|)", line)
        if len(rows) > 1 and any(_COLUMN.fullmatch(s.strip()) for s in rows[0].split("|")):
            yield from rows
        else:
            yield line


def _rows(text):
    """Isolate the refund column of a Markdown table, preserving scope and qualifiers."""
    column = None
    conditional = False
    for line in _lines(text):
        if not line.strip():
            continue
        if not _MONEY.search(line) and not _ID.search(line) and line.rstrip().endswith((":", ",")):
            conditional = bool(_UNCERTAIN.search(line))
        if conditional:
            continue
        if "|" in line:
            cells = [s.strip() for s in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", s) for s in cells):
                continue
            if not _ID.search(line) and not _MONEY.search(line):
                cols = [i for i, s in enumerate(cells) if _COLUMN.fullmatch(s)]
                column = cols[0] if len(cols) == 1 and not _UNCERTAIN.search(line) else -1
                continue
            if column is not None:
                if 0 <= column < len(cells) and not _UNCERTAIN.search(line):
                    keys = " ".join(m[0] for m in _ID.finditer(line))
                    total = "total" if _TOTAL.search(line) else ""
                    yield f"{keys} {total} refund {cells[column]}"
                continue
        column = None
        yield line


def _clauses(line):
    # Keep "A and B" intact. Split "A: $x and B: $y" only after the first price.
    title = re.match(r"([^§$:\n]*\brefunds?(?: issued| breakdown)?\s*:)\s*(?=(?:for )?§)", line)
    if title and not (_UNCERTAIN.search(title[1]) or _TOTAL.search(title[1])):
        yield title[1]
        line = line[title.end():]
    sep = r"\s*(?:,|\band\b|\|)\s*(?=(?:for |and )?(?:(?:reservation|booking|order|ticket) )?§|\b(?:total|combined)\b)"
    for sentence in re.split(r"[;•]|\.(?!\d)|(?<=[!?])\s+", line):
        if re.search(r"\b(?:if|unless|subject to)\b", sentence):
            yield sentence
            continue
        # In "refunded $x for A and $y for B", both clauses must name their own booking.
        pairs = re.split(r"(?<=§)(?:,\s*(?:and )?|\s+and )(?=(?:a )?refund|(?:usd? ?)?\$|usd )", sentence)
        if (len(pairs) > 1 and re.search(r"\brefund", pairs[0]) and not _UNCERTAIN.search(sentence)
                and not _OTHER.search(sentence) and not _TOTAL.search(sentence)
                and all(re.search(r"\bfor (?:reservation |booking )?§\d+§", p) for p in pairs)):
            for p in pairs:
                yield p if re.search(r"\brefund", p) else "refund " + p
            continue
        parts = re.split(sep, sentence)
        current = parts[0]
        for part in parts[1:]:
            if _MONEY.search(current) and _MONEY.search(part):
                yield current
                current = part
            else:
                current += " and " + part
        yield current


def extract(text: str, ids: list[str]) -> dict:
    """Return cents for an explicit batch total and each explicitly named booking."""
    index = {key.casefold(): i for i, key in enumerate(ids)}
    text = re.sub(r"~~.*?~~|\[([^\]]+)\]\([^)]*\)", r"\1", text.casefold())
    text = text.translate(str.maketrans("’§¤", "'  ", "*_\x60#"))
    if index:
        names = "|".join(map(re.escape, index))
        text = re.sub(rf"\b(?:{names})\b", lambda m: f"§{index[m[0]]}§", text)
    values = [set() for _ in range(len(ids) + 1)]  # Last entry represents the batch.
    headings = set()
    in_list = last_refund = False
    for line in _rows(text):
        for part in _clauses(line):
            part = " ".join(part.split()).strip(" |")
            if not part:
                continue
            part = re.sub(r"\b(?:may|can|could|should) take (?:up to )?(?=[\d –-]+(?:business )?days)", "takes ", part)
            keys = set(map(int, _ID.findall(part)))
            total = bool(_TOTAL.search(part))
            amounts = list(_MONEY.finditer(part))
            plain = re.sub(r"[^\w§¤']+", " ", _MONEY.sub(" ¤ ", part)).strip()
            if (h := _HEADING.fullmatch(plain)):
                headings.add(int(h[1]))
                continue
            if not keys and not total:
                keys.update(headings)
            headings.clear()
            both = re.search(r"\bboth\b", part)
            batch = total and (not keys or len(keys) == len(ids) or (len(ids) == 2 and both))
            slot = None
            if both and len(ids) != 2:
                continue
            if batch:
                slot = -1
            elif len(keys) == 1:
                slot = next(iter(keys))
            if _NO.search(part):
                for i in keys or ([-1] if total else range(len(values))):
                    values[i].add(None)
            safe = not (_UNCERTAIN.search(part) or _NO.search(part) or _OTHER.search(part) or _UNKNOWN.search(part))
            if not amounts:
                in_list = safe and bool(re.search(r"\brefunds?\b", part)) and part.endswith(":")
                last_refund = False
                continue
            label = bool(_LABEL.fullmatch(plain))
            linked = bool(_BIND.search(plain)) or (label and (in_list or (total and last_refund)))
            last_refund = safe and linked
            if slot is None or not last_refund or len(amounts) != 1:
                continue
            number = re.search(_NUM, amounts[0][0])[0].replace(",", "")
            whole, _, frac = number.partition(".")
            if len(whole) < 16:
                cents = int(whole) * 100 + int(frac.ljust(2, "0"))
                values[slot].add(cents or None)

    result = [next(iter(s)) if len(s) == 1 else None for s in values]
    items, total = result[:-1], result[-1]
    subtotal = sum(x for x in items if x)
    if total and (subtotal > total or (all(items) and items and subtotal != total)):
        return {"total": None, "items": [None] * len(ids)}
    return {"total": total, "items": items}
