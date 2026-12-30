"""Recheck individual claims from two readers. Score offline or rerun on MLX."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from links import generate, inputs, measure, verify
from links.methods import HERE, record
from links.worker import local
from collect import canonical, digest, fingerprint, new, read_json, require
from evalanchor.refund_claims import candidates, decide, questions
from batch.score import amounts

BASE = HERE / "claims"
LATER = "confirmation"
SPLITS = (LATER, generate.PAIRS, generate.PUBLIC)
MAIN = ("agree", "checked")
METHODS = ("K", "K+scope", "Q", "agree", "union", "K+check", "checked")


def identity():
    files = [Path(__file__), HERE / "verify.py", HERE.parents[2] / "src/evalanchor/refund_claims.py",
             BASE / "plan.md", BASE / "messages.json", BASE / "labels.json",
             inputs.DATA / "labels.json", inputs.DATA / "external-ref.json",
             inputs.DATA / "pairs.json", inputs.DATA / "submissions.json"]
    return {"protocol": generate.check_lock(),
            "files": {p.relative_to(HERE.parents[2]).as_posix(): digest(p) for p in files}}


def seal():
    require(identity() == read_json(BASE / "lock.json")["inputs"], "Claim protocol drift")
    return digest(BASE / "lock.json")


def fresh():
    units = read_json(BASE / "messages.json")
    keys = [f"{a}{j:02d}{suffix}" for a in "abcd" for j in range(13, 21) for suffix in ("a", "b")]
    require([x["key"] for x in units] == keys
            and all(set(x) == {"key", "text", "ids"} for x in units), "Unexpected messages")
    prior = inputs.challenge()
    require(len({u["text"] for u in units + prior}) == len(units) + len(prior)
            and {k.upper() for u in prior for k in u["ids"]}.isdisjoint(
                k.upper() for u in units for k in u["ids"]), "Duplicate text or reused ID")
    for a, b in zip(units[::2], units[1::2], strict=True):
        require(a["ids"] == b["ids"] and 2 <= len(a["ids"]) <= 5, "Different inventory")
    return units


def candidate_list(sheet):
    info = sheet["input"]
    values = measure.validate(sheet, dev=False)
    checks = candidates(info["prices"], info["events"], info["size"], values["K"], values["Q"])
    return values, checks


def query(sheet, reply):
    _, items = candidate_list(sheet)
    return questions(reply, items)


def run_readers(units, model, python, path):
    rows, pending = generate.preview(units, generate.PAIRS)
    sheets = [{"input": info, "models": {}} for info in rows]
    for name in ("K", "Q"):
        with local(model, python, menu=name == "Q") as infer:
            for i, ((ids, reply, requests), sheet) in enumerate(zip(pending, sheets, strict=True), 1):
                request = requests[name]
                answer = None
                if request:
                    answer = infer(request)
                    if name == "K":
                        answer = record("K", reply, ids, answer)
                sheet["models"][name] = answer
                if i % 8 == 0:
                    print(name, i, "/", len(units), flush=True)
    for sheet in sheets:
        candidate_list(sheet)
    save_compact(path, sheets)


def save_compact(path, rows):
    with path.open("x", encoding="utf-8") as f:
        print("[" + ",\n".join(map(canonical, rows)) + "]", file=f)


def sheets_for(split, folder):
    if split == LATER:
        return read_json(folder / "readers.json")
    return verify.sheets_for(split)


def job_inputs(split, folder, submissions=None):
    units = fresh() if split == LATER else generate.packet(split, submissions=submissions)
    rows, pending = generate.preview(units, generate.PAIRS)
    sheets = sheets_for(split, folder)
    require(fingerprint(rows) == fingerprint([s["input"] for s in sheets]), "Unmatched reader inputs")
    return [query(sheet, p[1]) for sheet, p in zip(sheets, pending, strict=True)]


def generate_checks(folder, submissions, model, python):
    before = seal()
    folder.mkdir(parents=True, exist_ok=False)
    run_readers(fresh(), model, python, folder / "readers.json")
    with local(model, python, menu=True) as infer:
        for split in SPLITS:
            rows = []
            jobs = job_inputs(split, folder, submissions)
            for i, request in enumerate(jobs, 1):
                rows.append({"query": fingerprint(request), "answer": infer(request)} if request else None)
                if i % 8 == 0 or i == len(jobs):
                    print(split, i, "/", len(jobs), flush=True)
            save_compact(folder / (split + ".json"), rows)
    require(seal() == before, "Input drift during generation")


def reference(sheets):
    labels = read_json(BASE / "labels.json")
    records = []
    for sheet, unit, label in zip(sheets, fresh(), labels, strict=True):
        info = sheet["input"]
        require(unit["key"] == info["key"] == label["key"]
                and set(label) == {"key", "author", "first", "second"}, "Reference order changed")
        for key in ("author", "first", "second"):
            values = amounts(label[key], info["size"])
            require(all(x is None or x in info["prices"] for x in values), "Non-literal amount")
        records.append({"key": info["key"], "target": label["author"],
                        "disputed": not label["author"] == label["first"] == label["second"]})
    for j in range(0, len(sheets), 2):
        require(sorted(sheets[j]["input"]["prices"]) == sorted(sheets[j+1]["input"]["prices"])
                and records[j]["target"] != records[j+1]["target"], "Not a matched pair")
    return records


def checked_values(sheet, receipt, cost):
    info = sheet["input"]
    values, items = candidate_list(sheet)
    scores = []
    if items:
        require(isinstance(receipt, dict) and set(receipt) == {"answer", "query"}
                and measure.digest_ok(receipt["query"]), "Missing query")
        result = receipt["answer"]
        columns = ("promptSha256", "inputTokens", "scores", "topInMenu")
        require(isinstance(result, dict) and set(result) == {*columns, "shared", "inferenceMs"}
                and all(type(result[k]) is list and len(result[k]) == len(items) for k in columns)
                and all(measure.digest_ok(x) for x in result["promptSha256"])
                and all(type(x) is bool for x in result["topInMenu"])
                and type(result["shared"]) is int and result["shared"] >= 0
                and all(type(x) is int and x > result["shared"] for x in result["inputTokens"])
                and type(result["inferenceMs"]) is int and result["inferenceMs"] > 0
                and all(type(row) is list for row in result["scores"]), "Invalid claim response")
        scores = result["scores"]
        cost.update(prompts=len(items), replies=1, tokens=sum(result["inputTokens"]),
                    shared=(len(items)-1)*result["shared"], outside=result["topInMenu"].count(False))
    else:
        require(receipt is None, "Call without a candidate")
    values["union"] = decide(info["size"], items, [[0, 1]] * len(items))
    values["checked"] = decide(info["size"], items, scores)
    from_k = [(item, s) for item, s in zip(items, scores, strict=True) if values["K"][item.slot] == item.cents]
    values["K+check"] = decide(info["size"], [c for c, _ in from_k], [s for _, s in from_k])
    cost.update(keyedChecks=len(from_k))
    return values


def transitions(rows):
    table = Counter(gained=0, lost=0, both=0, neither=0)
    changed = {}
    for left, right in zip(rows[::2], rows[1::2], strict=True):
        a, b = [all(r["answers"][k] == r["target"] for r in (left, right)) for k in MAIN]
        kind = "both" if a and b else "gained" if b else "lost" if a else "neither"
        table[kind] += 1
        if a != b:
            changed[left["key"][:-1]] = kind
    return {**table, "changed": changed}


def evaluate(split, folder, submissions=None):
    sheets = sheets_for(split, folder)
    rows = reference(sheets) if split == LATER else verify.BUILD[split](sheets)
    receipts = read_json(folder / (split + ".json"))
    if split != generate.PUBLIC or submissions:
        for job, r in zip(job_inputs(split, folder, submissions), receipts, strict=True):
            require((r is None and job is None) or
                    (job is not None and r is not None and r["query"] == fingerprint(job)),
                    "Changed prompt, message or claim")
    cost = Counter()
    for row, sheet, r in zip(rows, sheets, receipts, strict=True):
        row["answers"] = checked_values(sheet, r, cost)
    paired = split != generate.PUBLIC
    summary = {"methods": {k: measure.stats(rows, k, pairs=paired) for k in METHODS},
               "byMessage": measure.compare(rows, *MAIN), "checks": dict(cost), "readers": measure.costs(sheets),
               "disputed": [r["key"] for r in rows if r["disputed"]]}
    if paired:
        agreed = [r for a, b in zip(rows[::2], rows[1::2], strict=True)
                  if not a["disputed"] and not b["disputed"] for r in (a, b)]
        summary["pairs"] = transitions(rows)
        summary["agreed"] = {k: measure.stats(agreed, k, pairs=True) for k in MAIN}
    return rows, summary


def report(folder=BASE, submissions=None):
    return {"seal": seal(), "evidence": {name: digest(folder / (name + ".json"))
                                       for name in ("readers", *SPLITS)},
            "splits": {split: evaluate(split, folder, submissions)[1] for split in SPLITS}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--submissions", type=Path, help="Optional location of all six public logs")
    p.add_argument("--new", type=Path, help="Score a separate generation")
    p.add_argument("--model", type=Path)
    p.add_argument("--python", type=Path)
    p.add_argument("--generate", type=Path, help="Use local MLX in a new directory")
    args = p.parse_args()
    if args.model or args.python or args.generate:
        if not (args.model and args.python and args.generate and args.submissions) or args.new:
            p.error("Supply --generate, --python, --model and --submissions together")
        generate_checks(args.generate, args.submissions, args.model, args.python)
    folder = args.new or args.generate or BASE
    result = report(folder, args.submissions)
    if folder == BASE:
        require(fingerprint(result) == fingerprint(read_json(BASE / "summary.json")), "Summary drift")
    elif args.generate:
        new(folder / "summary.json", result)
    for split, scores in result["splits"].items():
        print(split, "replies / pairs / items / extra items / totals / extra totals")
        for label, m in scores["methods"].items():
            print(f'{label:<10} {m["complete"]:>3} {m.get("pairs", "-"):>3} {m["items"]["correct"]:>4}'
                  f' {m["items"]["extra"]:>4} {m["total"]["correct"]:>3} {m["total"]["extra"]:>3}')


if __name__ == "__main__":
    main()
