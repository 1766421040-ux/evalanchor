"""Build a self-contained comparison of the paired synthetic replies."""
from __future__ import annotations

import argparse
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
sys.path.insert(0, str(HERE.parent))
from evalanchor.refund_links import annotate
from evalanchor.refund_review import check, cues

MARKER = "__SYNTHETIC_PAIRS__"
CONFIRMATION = "__SYNTHETIC_CONFIRMATION__"
FOLLOWUP = ("union", "K+check", "checked")
METHODS = ("K+scope", "K", "K+near", "Q", "Q+near", "agree", "rule")
WORDS = re.compile(r"\s+|\w+(?:['’]\w+)?|[^\s\w]")


def tokens(row):
    """Tag IDs by input slot, prices by negative cents, and preserve the original text."""
    ids, text = row["ids"], row["text"]
    inventory = annotate(text, ids)
    indices = {k.upper(): i for i, k in enumerate(ids, 1)}
    pattern = re.compile(r"(?<![A-Z0-9])(?:" + "|".join(indices) + r")(?![A-Z0-9])", re.I | re.ASCII)
    spans = [(m.start(), m.end(), indices[m[0].upper()]) for m in pattern.finditer(text)]
    spans += [(p.start, p.end, -p.cents) for p in inventory.prices]
    result, start = [], 0
    for a, b, tag in sorted(spans):
        result.extend((s, 0) for s in WORDS.findall(text[start:a]))
        result.append((text[a:b], tag))
        start = b
    result.extend((s, 0) for s in WORDS.findall(text[start:]))
    if "".join(s for s, _ in result) != text:
        raise ValueError("The viewer must preserve the entire reply")
    return result


def segments(parts, unchanged):
    """Merge plain text runs after comparing whole money and ID tokens."""
    result = []
    for i, (text, tag) in enumerate(parts):
        changed = i not in unchanged and not text.isspace()
        if result and tag == 0 and result[-1][1:] == [0, changed]:
            result[-1][0] += text
        else:
            result.append([text, tag, changed])
    return result


def explain(row, answers):
    """Make the displayed decision trace reproducible from the visible input and K."""
    reply = annotate(row["text"], row["ids"])
    clues = cues(reply)
    review = check([p.cents for p in reply.prices], reply.events, clues, answers["K"])
    audit = {"clues": clues.record(), "witness": list(review.occurrences), "reasons": list(review.reasons)}
    if list(review.values) != answers["K+scope"] or any(k in row and row[k] != v for k, v in audit.items()):
        raise ValueError("The decision trace differs from the scope checker")
    return audit


def comparison(left, right):
    if (left["ids"] != right["ids"] or left["target"] == right["target"]
            or not re.fullmatch(r"[a-d](?:0[1-9]|1[0-9]|20)a", left["key"])
            or right["key"] != left["key"][:-1] + "b"):
        raise ValueError("Expected one synthetic pair in a,b order")
    a, b = tokens(left), tokens(right)
    same_a, same_b = set(), set()
    for i, j, n in SequenceMatcher(a=a, b=b, autojunk=False).get_matching_blocks():
        same_a.update(range(i, i + n))
        same_b.update(range(j, j + n))
    result = []
    for row, raw, same in ((left, a, same_a), (right, b, same_b)):
        fields = {k: row[k] for k in ("key", "ids", "target", "first", "second")}
        methods = METHODS
        if "checks" in row:
            methods += FOLLOWUP
            fields["checks"] = row["checks"]
        answers = {m: row["answers"][m] for m in methods}
        for values in (fields["target"], fields["first"], fields["second"], *answers.values()):
            if not isinstance(values, list) or len(values) != len(fields["ids"]) + 1 or any(
                    x is not None and (type(x) is not int or not 0 < x < 2**53) for x in values):
                raise ValueError("Expected the total and each item in positive cents or null")
        fields.update(explain(row, answers))
        result.append({**fields, "answers": answers, "parts": segments(raw, same)})
    return result


def encoded(rows):
    """Render only the whitelisted synthetic text, labels and predictions."""
    pairs = [comparison(x, y) for x, y in zip(rows[::2], rows[1::2], strict=True)]
    if not pairs or len({p[0]["key"] for p in pairs}) != len(pairs):
        raise ValueError("Missing or repeated pair")
    data = json.dumps(pairs, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")


def page(rows, confirmation=None):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    if template.count(MARKER) != 1 or template.count(CONFIRMATION) != 1:
        raise ValueError("Expected two data slots")
    first, following = template.split(MARKER)
    middle, end = following.split(CONFIRMATION)
    return first + encoded(rows) + middle + ("[]" if confirmation is None else encoded(confirmation)) + end


def trace(row, items, scores):
    """Retain only slot, cents and two logits. Reconstruct all three new answers."""
    a = row["answers"]
    checks = []
    options = {m: [set() for _ in row["target"]] for m in FOLLOWUP}
    for candidate, (no, yes) in zip(items, scores, strict=True):
        slot, cents = candidate.slot, candidate.cents
        if cents not in (a["K"][slot], a["Q"][slot]):
            raise ValueError("Unknown proposal")
        checks.append([slot, cents, no, yes])
        options["union"][slot].add(cents)
        if yes > no:
            options["checked"][slot].add(cents)
            if a["K"][slot] == cents:
                options["K+check"][slot].add(cents)
    for key, fields in options.items():
        result = [next(iter(s)) if len(s) == 1 else None for s in fields]
        if result != a[key]:
            raise ValueError("Claim decisions do not match the displayed scores")
    return checks


def joined(split, report):
    from links import check_claims as claims

    if split not in (claims.generate.PAIRS, claims.LATER):
        raise ValueError("Only synthetic replies belong in the viewer")
    base = claims.BASE
    rows, metrics = claims.evaluate(split, base)
    if claims.fingerprint(metrics) != claims.fingerprint(report["splits"][split]):
        raise ValueError("Claim summary changed")
    if split == claims.LATER:
        labels = claims.read_json(base / "labels.json")
        for row, unit, label in zip(rows, claims.fresh(), labels, strict=True):
            if row["key"] != unit["key"] or row["key"] != label["key"] or row["target"] != label["author"]:
                raise ValueError("Different confirmation record")
            row.update(unit, first=label["first"], second=label["second"])
    receipts = claims.read_json(base / (split + ".json"))
    for row, sheet, receipt in zip(rows, claims.sheets_for(split, base), receipts, strict=True):
        if sheet["input"]["key"] != row["key"]:
            raise ValueError("Different candidate order")
        _, items = claims.candidate_list(sheet)
        row["checks"] = trace(row, items, receipt["answer"]["scores"] if receipt else [])
    numbers = range(13, 21) if split == claims.LATER else range(1, 13)
    expected = [f"{group}{n:02}{side}" for group in "abcd" for n in numbers for side in "ab"]
    if [row["key"] for row in rows] != expected:
        raise ValueError("Missing or reordered synthetic pairs")
    return rows


def render():
    from links import check_claims as claims

    report = claims.report()
    if claims.fingerprint(report) != claims.fingerprint(claims.read_json(claims.BASE / "summary.json")):
        raise ValueError("Saved evidence does not match the claim report")
    return page(joined(claims.generate.PAIRS, report), joined(claims.LATER, report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New HTML file. Omit to verify demo.html.")
    args = parser.parse_args()
    document = render().encode("utf-8")
    if args.output:
        with args.output.open("xb") as dest:
            dest.write(document)
    else:
        if document != (HERE / "demo.html").read_bytes():
            raise ValueError("Saved viewer differs from verified paired results")
        print("Verified paired refund viewer.")
