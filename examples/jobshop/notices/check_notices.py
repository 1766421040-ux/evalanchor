"""Verify the frozen notification set by evaluating each reading on all calendars.

Only the Python standard library is required. No solver, model or network is used.
The predicates below encode per-notice readings, not a parser for free-form language.
"""

import hashlib
import json
import re
from collections import Counter, namedtuple
from pathlib import Path


NOTICE_FILE = Path(__file__).with_name("notices.json")
SHA256 = "fe3a2eea530ca2094b6ec3105ea0d0e59f3cbb3170afd6f780034864a0f8984c"
Window = namedtuple("Window", ("start", "end"))
CALENDARS = (
    None,
    Window(4, 6),
    Window(5, 7),
    Window(4, 7),
    Window(4, 8),
    Window(5, 8),
    Window(6, 8),
    Window(4, 9),
)
ORIGINAL = Window(4, 7)
START, END = ORIGINAL
LENGTH = END - START


def occupied(window):
    if window is None:
        return frozenset()
    return frozenset(range(window.start, window.end))


def duration(window):
    return window.end - window.start


def required(predicate):
    """A positive outage is explicitly confirmed."""
    return lambda window: window is not None and predicate(window)


def conditional(predicate):
    """The condition applies only if maintenance actually happens."""
    return lambda window: window is None or predicate(window)


def one_fixed_boundary(window):
    same_start = window.start == START
    same_end = window.end == END
    return duration(window) == LENGTH - 1 and same_start != same_end


TRIMMED = (occupied(ORIGINAL) - {START}, occupied(ORIGINAL) - {END - 1})

DEV = {
    "d01": lambda w: 5 not in occupied(w),
    "d02": required(lambda t: t.end == END),
    "d03": conditional(lambda t: duration(t) == 2),
    "d04": required(lambda t: {5, 6} <= occupied(t)),
}

# Explicit wording first, indirect wording second. Each has its own predicate.
# No target labels or pair-to-answer lookup table are used by these predicates.
PAIRS = {
    "p01": (
        ("n02", required(lambda t: t.start == 4)),
        ("n22", required(lambda t: t.start == START)),
    ),
    "p02": (
        ("n44", required(lambda t: t.start == 5)),
        ("n07", required(lambda t: t.start == START + 1)),
    ),
    "p03": (
        ("n26", required(lambda t: t.start == 4 and t.end == 8)),
        ("n13", required(lambda t: t.start == START and t.end == END + 1)),
    ),
    "p04": (
        ("n20", required(lambda t: t.start == 6 and t.end == 8)),
        ("n31", required(lambda t: t.start == START + 2 and t.end == END + 1)),
    ),
    "p05": (
        ("n05", required(lambda t: duration(t) == 2)),
        ("n21", required(lambda t: duration(t) == LENGTH - 1)),
    ),
    "p06": (
        ("n12", conditional(lambda t: t.end <= 7)),
        ("n24", lambda w: all(slot < END for slot in occupied(w))),
    ),
    "p07": (
        ("n35", required(lambda t: t.end == 8)),
        ("n40", required(lambda t: t.end == END + 1)),
    ),
    "p08": (
        ("n43", required(lambda t: t.start == 4 and t.end == 6)),
        ("n38", required(lambda t: t.start == START and t.end == END - 1)),
    ),
    "p09": (
        ("n39", required(lambda t: t.start == 4 and t.end == 9)),
        ("n46", required(lambda t: t.start == START and t.end == END + 2)),
    ),
    "p10": (
        ("n29", required(lambda t: t.start == 4 and t.end == 7)),
        ("n19", required(lambda t: t == ORIGINAL)),
    ),
    "p11": (
        ("n48", required(lambda t: 7 in occupied(t))),
        ("n28", required(lambda t: t.end > END)),
    ),
    "p12": (
        ("n14", required(lambda t: t.end <= 7)),
        ("n37", required(lambda t: t.end <= END)),
    ),
    "p13": (
        ("n01", lambda w: w is None),
        ("n32", lambda w: not occupied(w) & frozenset(range(START, 9))),
    ),
    "p14": (
        ("n45", required(lambda t: t.end != 7)),
        ("n34", required(lambda t: t.end < END or t.end > END)),
    ),
    "p15": (
        ("n08", required(lambda t: duration(t) == 3)),
        ("n36", required(lambda t: len(occupied(t)) == LENGTH)),
    ),
    "p16": (
        ("n04", lambda w: 6 not in occupied(w)),
        ("n11", lambda w: END - 1 not in occupied(w)),
    ),
    "p17": (
        ("n03", conditional(lambda t: duration(t) >= 4)),
        ("n25", conditional(lambda t: len(occupied(t)) > LENGTH)),
    ),
    "p18": (
        ("n33", required(lambda t: 5 in occupied(t) and t.end <= 8)),
        ("n15", required(lambda t: START + 1 in occupied(t) and t.end <= END + 1)),
    ),
    "p19": (
        ("n42", required(one_fixed_boundary)),
        ("n16", required(lambda t: occupied(t) in TRIMMED)),
    ),
    "p20": (
        ("n10", required(lambda t: t.start == 5 and t.end == 8)),
        ("n27", required(lambda t: t.start == START + 1 and duration(t) == LENGTH)),
    ),
    "p21": (
        ("n17", required(lambda t: duration(t) <= 3)),
        ("n30", required(lambda t: len(occupied(t)) <= LENGTH)),
    ),
    "p22": (
        ("n06", required(lambda t: t.start == 5 and t.end == 7)),
        ("n23", required(lambda t: t.start == START + 1 and t.end == END)),
    ),
    "p23": (
        ("n47", conditional(lambda t: t.end > 7)),
        ("n09", conditional(lambda t: END in occupied(t))),
    ),
    "p24": (
        ("n18", lambda w: 4 not in occupied(w)),
        ("n41", lambda w: START not in occupied(w)),
    ),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_keys(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate object field")
    return obj


def ids(prefix, n):
    return [f"{prefix}{i:02d}" for i in range(1, n + 1)]


def verify_row(row, row_id, pair, predicate, seen_messages):
    require(type(row) is dict, f"{row_id} must be an object")
    require(set(row) == {"id", "pair", "message", "worlds"}, f"{row_id} fields")
    require(row["id"] == row_id and row["pair"] == pair, f"{row_id} id or pair")
    message = row["message"]
    require(type(message) is str and "M1" in message, f"{row_id} text")
    key = re.sub(r"[^\w]+", "", message.casefold())
    require(key not in seen_messages, f"{row_id} repeated wording")
    seen_messages.add(key)
    labels = row["worlds"]
    require(type(labels) is list, f"{row_id} worlds must be a list")
    require(all(type(x) is int for x in labels), f"{row_id} non-integer world")
    expected = [i for i, world in enumerate(CALENDARS) if predicate(world)]
    require(expected and labels == expected, f"{row_id} label disagrees with reading")
    language = "zh" if re.search(r"[\u3400-\u9fff]", message) else "en"
    return tuple(expected), language


def verify():
    raw = NOTICE_FILE.read_bytes()
    corpus = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    require(type(corpus) is dict and set(corpus) == {"dev", "test"}, "splits")
    require(set(DEV) == set(ids("d", 4)), "development keys")
    require(set(PAIRS) == set(ids("p", 24)), "pair keys")
    readings = {}
    for pair, entries in PAIRS.items():
        require(len(entries) == 2, f"{pair} reading count")
        for row_id, predicate in entries:
            require(row_id not in readings, f"{row_id} repeated reading")
            readings[row_id] = (pair, predicate)
    require(set(readings) == set(ids("n", 48)), "test keys")

    seen_messages = set()
    results = {}
    languages = {}
    checks = {
        "dev": {k: (k, v) for k, v in DEV.items()},
        "test": readings,
    }
    for split, mapping in checks.items():
        rows = corpus[split]
        require(type(rows) is list and len(rows) == len(mapping), f"{split} size")
        for row_id, row in zip(sorted(mapping), rows):
            pair, predicate = mapping[row_id]
            results[row_id], languages[row_id] = verify_row(
                row, row_id, pair, predicate, seen_messages
            )

    distinct = set()
    for pair, ((a, _), (b, _)) in PAIRS.items():
        require(results[a] == results[b], f"{pair} nonequivalent readings")
        require(languages[a] == languages[b], f"{pair} mixed languages")
        require(results[a] not in distinct, f"{pair} duplicated condition")
        distinct.add(results[a])
    dev_sets = {results[k] for k in DEV}
    require(len(dev_sets) == 4 and distinct.isdisjoint(dev_sets), "split overlap")
    histogram = Counter(len(s) for s in distinct)
    require(histogram == {1: 8, 2: 4, 3: 4, 4: 4, 5: 4}, "answer size counts")
    counts = Counter(languages[k] for k in readings)
    require(counts == {"zh": 40, "en": 8}, "test language counts")
    digest = hashlib.sha256(raw).hexdigest()
    require(digest == SHA256, "notices.json differs from the reviewed version")
    return {
        "dev": len(DEV),
        "test": len(readings),
        "pairs": len(distinct),
        "checks": len(results) * len(CALENDARS),
        "pairs_by_answer_size": dict(sorted(histogram.items())),
        "test_languages": dict(counts),
        "sha256": digest,
    }


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
