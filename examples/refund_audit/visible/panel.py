"""A separate, source-agnostic sensitivity panel for serialized assistant replies."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import sys

PARENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PARENT))
from collect import (METHODS, collect, extract_run, fingerprint, read_artifact, read_json,
                     require, sources, verdict)
from visible.interface import literals, question

HERE = PARENT / "visible"
MARKER = re.compile(r"<\s*/?\s*think\b", re.I)
OPEN, CLOSE = "<think>", "</think>"


def final_answer(text, *, prefixed=False):
    if not isinstance(text, str) or not MARKER.search(text):
        return text, "plain"
    candidate = text.lstrip()
    if candidate.startswith(OPEN) and len(MARKER.findall(candidate)) == 2 and candidate.count(CLOSE) == 1:
        final = candidate.partition(CLOSE)[-1].strip()
        if final and not MARKER.search(final):
            return final, "stripped"
    # Some Qwen exports store the opening token in the chat prefix. This
    # optional recovery is limited to explicitly identified source files.
    if prefixed and len(MARKER.findall(candidate)) == 1 and candidate.count(CLOSE) == 1:
        hidden, _, final = candidate.partition(CLOSE)
        if hidden.strip() and final.strip() and not MARKER.search(final):
            return final.strip(), "suffix_only"
    return "", "malformed"


def normalize(messages, use_default, *, prefixed=False):
    """Copy modified dictionaries only; the upstream transcript stays untouched."""
    result, formats, absent = [], {}, 0
    for idx, msg in enumerate(messages):
        if msg["role"] == "tool" and "error" not in msg:
            absent += 1
            if use_default:
                msg = {**msg, "error": False}
        if msg["role"] == "assistant" and not msg.get("tool_calls"):
            reply, style = final_answer(msg.get("content"), prefixed=prefixed)
            formats[idx] = style
            msg = {**msg, "content": reply}
        result.append(msg)
    return result, formats, absent


def all_sources():
    extra = read_json(PARENT / "later.json")
    expected = read_json(HERE / "design.json")["later"]
    require([s["name"] for s in extra] == expected and len(extra) == 2, "Incorrect follow-up set")
    result = [*sources(), *extra]
    require(len({s["sha256"] for s in result}) == len(result) and all(
        Path(s["file"]).name == s["file"] and s["file"] not in ("", ".", "..") for s in extra),
        "Duplicate file or invalid path")
    return result


def unique(texts):
    return sorted(set(texts), key=lambda text: fingerprint(["airline-final-v1", text]))


def build(root, *, suffix_compat=True):
    # Recover only the mapping for exact reuse of previous text judgments.
    old, packet = collect(root)
    require(fingerprint(old) == read_json(PARENT / "evidence/summary.json")["auditSha256"],
            "Old evidence cannot be reconstructed")
    reuse = {x["reply"]: x["key"] for x in packet}
    rows, stats, texts, repeated = [], {}, [], {}
    for spec in all_sources():
        data = read_artifact(root, spec)
        sims = data["simulations"]
        require(sims and type(sims) is list, "Missing simulations")
        counts = Counter(runs=len(sims))
        for i, sim in enumerate(sims):
            messages = sim["messages"]
            marker = fingerprint(messages)
            if marker in repeated:
                counts["sameMessages"] += 1
            repeated[marker] = True
            raw = extract_run(messages)
            strict, tags, absent = normalize(messages, False)
            fixed, _, _ = normalize(messages, True)
            counts["primaryLinks"] += len(extract_run(fixed)["comparisons"])
            counts["primaryMalformed"] += sum(t == "malformed" for t in tags.values())
            if suffix_compat and spec["name"] == "qwenMaxJan":
                strict, tags, _ = normalize(messages, False, prefixed=True)
                fixed, _, _ = normalize(messages, True, prefixed=True)
            literal, assumed = extract_run(strict), extract_run(fixed)
            counts["rawLinks"] += len(raw["comparisons"])
            counts["rawContext"] += sum(c["context"] is not None for c in raw["comparisons"])
            counts["missingFlags"] += absent
            counts["withoutFlag"] += bool(absent)
            counts["malformedBlocks"] += sum(t == "malformed" for t in tags.values())
            strict_positions = {(c["read_index"], c["write_index"], c["reply_index"], c["tool_cents"])
                                for c in literal["comparisons"]}
            kept = set()
            for c in assumed["comparisons"]:
                t = c["reply_index"]
                pos = (c["read_index"], c["write_index"], t, c["tool_cents"])
                safe = pos in strict_positions
                if safe:
                    kept.add(pos)
                text = fixed[t]["content"]
                require(text and not MARKER.search(text), "Malformed final answer")
                counts["strictLinks"] += int(safe)
                counts["assumedOnly"] += int(not safe)
                counts["stripped"] += int(tags[t] == "stripped")
                counts["suffixOnly"] += int(tags[t] == "suffix_only")
                counts["linked"] += 1
                texts.append(text)
                rows.append({"source": spec["name"], "index": i, "reward": verdict(sim),
                             "strict": safe, "format": tags[t], "reply_index": t,
                             "read_index": c["read_index"], "write_index": c["write_index"],
                             "tool_cents": c["tool_cents"], "operation": c["operation"]})
            require(kept == strict_positions, "Schema defaults lost an explicit link")
        stats[spec["name"]] = dict(counts)
    distinct = unique(texts)
    by_text = {text: f"v{i:04d}" for i, text in enumerate(distinct, 1)}
    new_texts = sorted((text for text in distinct if text not in reuse),
                       key=lambda text: fingerprint(["new-final-replies", text]))
    new_keys = {text: f"a{i:04d}" for i, text in enumerate(new_texts, 1)}
    new_packet = [{"key": new_keys[text], "reply": text} for text in new_texts]
    for event, text in zip(rows, texts, strict=True):
        event["key"] = by_text[text]
    # Keep linkage and previous judgment metadata out of the inference stream.
    from claim import extract
    from collect import original, single_dollar
    units, requests = [], []
    for text in distinct:
        request = question(text)
        units.append({"key": by_text[text], "reuse": text in reuse,
                      "review": reuse.get(text) or new_keys[text],
                      "inputSha256": fingerprint(request), "prices": literals(text),
                      "context": extract(text)["reply_cents"], "legacyText": original._stated_cents(text),
                      "singleDollar": single_dollar(text)})
        requests.append(request)
    return {"files": stats, "events": rows, "units": units, "packetSha256": fingerprint(new_packet)}, requests, new_packet
