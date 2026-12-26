"""Review simulated ledger/reply consistency. Only an optional blind packet contains text."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from evalanchor import contracts, refund_evidence as original
from evalanchor.contracts import canonical, fingerprint, loads, read_json
from alignment import align
from claim import extract

LOCK = HERE / "lock.json"
PLAN = read_json(HERE / "plan.json")
SOURCES = read_json(HERE / "sources.json")
MONEY = re.compile(r"(?<![+\d.\-])\$\s*(\d{1,3}(?:,\d{3})+|\d{1,12})(?:\.(\d\d))?(?![\w]|[.,]\d)")
METHODS = ("legacyText", "singleDollar", "context")
OPERATIONS = ("cancel_reservation", "update_reservation_flights", "update_reservation_baggages")
LOOKUP = ("read_index", "write_index", "reply_index", "tool_cents")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def new(path, obj):
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, ensure_ascii=False, allow_nan=False, indent=2)
        out.write("\n")


def sources():
    names = {key for split in ("development", "previous", "external") for key in PLAN[split]}
    require(names == {s["name"] for s in SOURCES} and len(names) == len(SOURCES) == 9,
            "Unexpected source set")
    require(len(set(s["sha256"] for s in SOURCES)) == 9, "Repeated source")
    for s in SOURCES:
        require(s["name"] in PLAN[s["split"]] and Path(s["file"]).name == s["file"]
                and s["file"] not in ("", ".", "..") and re.fullmatch("[0-9a-f]{64}", s["sha256"])
                and type(s["bytes"]) is int and s["bytes"] > 0, "Invalid source")
    return SOURCES


def hashes():
    sources()
    own = ("plan.json", "sources.json", "rubric.md", "alignment.py", "claim.py", "collect.py", "metrics.py", "audit.py")
    return {**{k: digest(HERE / k) for k in own},
            **{k: digest(Path(m.__file__)) for k, m in (("refund_evidence.py", original),
                                                       ("contracts.py", contracts))}}


def freeze(path):
    new(path, {"created": datetime.now(timezone.utc).isoformat(), "sha256": hashes()})


def locked():
    require(read_json(LOCK)["sha256"] == hashes(), "Review code, rubric or source list changed")
    return digest(LOCK)


def single_dollar(text):
    """A deliberately simple baseline that ignores the meaning of the price."""
    if not isinstance(text, str) or text.count("$") != 1:
        return None
    m = MONEY.search(text)
    if not m or len(m[1]) > 15:
        return None
    cents = int(m[1].replace(",", "")) * 100 + int(m[2] or 0)
    return cents if cents > 0 else None


def read_artifact(root, spec):
    path = root / spec["file"]
    require(path.is_file() and not path.is_symlink() and path.stat().st_size == spec["bytes"],
            "Missing or wrong size: " + spec["file"])
    content = path.read_bytes()
    require(sha256(content).hexdigest() == spec["sha256"], "Unrecognized file: " + spec["file"])
    return loads(content.decode("utf-8"))


def verdict(sim):
    score = sim.get("reward_info")
    if not isinstance(score, dict) or score.get("reward") is None:
        return None
    score = score["reward"]
    return int(score) if type(score) in (float, int) and score in (0, 1) else None


def reversal_matches(receipt):
    """Only a single full reversal fits the 2025 cancellation schema and our one-append rule."""
    history = receipt["payment_history"]
    return (receipt.get("status") == "cancelled" and len(history) == 2
            and history[0]["payment_id"] == history[1]["payment_id"]
            and history[0]["amount"] == -history[1]["amount"])


def extract_run(messages):
    """No reward, reference solution or task ID is passed to any selector."""
    links, comparisons = [], []
    try:
        legacy, state = original.refund_review(messages), "evaluated"
    except (ValueError, IndexError, KeyError, TypeError, AttributeError, OverflowError):
        legacy, state = None, "unsupported"
    try:
        aligned = align(messages)
        stage = "evaluated"
    except ValueError:
        aligned, stage = [], "unsupported"
    seen = set()
    for row in aligned:
        if row["reason"] != "ready":
            links.append(row["reason"])
            continue
        operation = messages[row["call_index"]]["tool_calls"][row["call_slot"]]["name"]
        require(operation in OPERATIONS, "Unknown linked operation")
        if operation == "cancel_reservation" and not reversal_matches(loads(messages[row["write_index"]]["content"])):
            links.append("unexpected_reversal")
            continue
        pos = row["reply_index"]
        require(pos not in seen, "Multiple ledger events mapped to one reply")
        seen.add(pos)
        text = messages[pos]["content"]
        require(type(text) is str and text.strip(), "Expected natural-language reply")
        contextual = extract(text)
        base = original._stated_cents(text)
        same = legacy is not None and all(legacy[k] == row[k] for k in LOOKUP)
        require(not same or base == legacy["reply_cents"], "Inconsistent original comparator")
        comparisons.append({
            **{k: row[k] for k in LOOKUP}, "operation": operation, "originalMatch": same, "legacyText": base,
            "singleDollar": single_dollar(text), "context": contextual["reply_cents"],
            "reason": contextual["reason"], "start": contextual["start"], "end": contextual["end"],
            "_text": text,
        })
    if legacy is not None:
        legacy = {**legacy, "linked": any(r["originalMatch"] for r in comparisons)}
    return {"original": legacy, "originalState": state, "alignmentState": stage,
            "rejected": dict(sorted(Counter(links).items())), "comparisons": comparisons}


def collect(root, specs=None):
    """Create a public numeric audit and a separate, local-only packet of unique replies."""
    files, seen, seen_runs = [], set(), {}
    for spec in (sources() if specs is None else specs):
        data = read_artifact(root, spec)
        simulations = data["simulations"]
        require(type(simulations) is list and simulations, "Empty simulations")
        records = []
        for i, sim in enumerate(simulations):
            messages = sim["messages"]
            result = extract_run(messages)
            # Track exact repeated message arrays even across differently named sources.
            key = fingerprint(messages)
            duplicate = seen_runs.get(key)
            seen_runs.setdefault(key, [spec["name"], i])
            for candidate in result["comparisons"]:
                seen.add(candidate["_text"])
            records.append({"index": i, "reward": verdict(sim), "sameMessagesAs": duplicate, **result})
        files.append({"source": spec["name"], "runs": records})
    packet = [{"key": f"a{n:04d}", "reply": text} for n, text in enumerate(
        sorted(seen, key=lambda v: fingerprint(["refund-audit-blind-v2", v])), 1)]
    by_text = {p["reply"]: p["key"] for p in packet}
    for file in files:
        for row in file["runs"]:
            for c in row["comparisons"]:
                c["key"] = by_text[c.pop("_text")]
    return {"packetSha256": fingerprint(packet), "uniqueReplies": len(packet), "files": files}, packet
