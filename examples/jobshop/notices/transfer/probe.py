"""Post hoc example-copy and per-candidate controls. Separate from the fixed primary analysis."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import MODES
from experiment import PLAN, canonical, fingerprint, option, outcome, permutation, policy, require
from run import digest, isolated, new, read, timestamp, weights, worker
from transfer.contracts import ask, decode
from transfer.reproduce import BASE, HERE, provenance, verify as first
from transfer.study import compare, scored, summarize, validate_row

LOCK = HERE / "probe-lock.json"
EVIDENCE = HERE / "probe"
EXAMPLE = "例如，若仅有 B、D、H 符合，第二行写 KEEP BDH。"
OTHER = "例如，若仅有 A、C、G 符合，第二行写 KEEP ACG。"
SINGLE = """判断一个候选日历是否与设备检修通知相容。M1 原定只在 [4,7) 停机，时长 3 个整数时间单位。
新通知陈述真实。左闭右开 [a,b) 表示从 a 开始检修，b 时刻已复机。无停机没有起止时刻。
只根据明确陈述和时间关系判断。只有明确说未改、保持、只调整另一端等，才能断定某个端点不变。不可默认未提及的端点不变。
提及确定的停机开始、复机、仍需检修或正时长即确认有停机。若只是某时刻不停机，无停机也可能成立。
通知可能是中文或英文。若给出的这个候选日历没有被排除，输出 1。若它与通知矛盾，输出 0。只输出这一个数字。"""


def question(kind, message, menu):
    if kind == "one":
        require(len(menu) == 1, "One calendar per question")
        text = "候选日历\n" + option(menu[0], "intervals") + "\n\n本次通知\n" + message
        return {"messages": [{"role": "system", "content": SINGLE}, {"role": "user", "content": text}],
                "generation": dict(PLAN["generation"]), "tools": []}
    require(kind in ("omit", "swap"), "Unknown control")
    inputs = ask("B", message, menu)
    first_system = inputs["messages"][0]
    require(first_system["content"].count(EXAMPLE) == 1, "Changed B prompt")
    first_system["content"] = first_system["content"].replace(EXAMPLE, "" if kind == "omit" else OTHER)
    return inputs


def schedule(fresh):
    for i, item in enumerate(fresh):
        steps = [(k, o, permutation("transfer/" + item["pair"], o))
                 for k in ("omit", "swap") for o in (0, 1)]
        steps += [("one", 0, [w]) for w in steps[0][2]]
        offset = i % len(steps)
        for k, o, menu in steps[offset:] + steps[:offset]:
            inputs = question(k, item["message"], menu)
            yield {"id": item["id"], "arm": k, "menu": menu, "order": o,
                   "inputSha256": fingerprint(inputs)}, inputs


def identity():
    return {**provenance(), "probe": {f: digest(HERE / f) for f in
                                     ("probe.py", "probe.json", "evidence/summary.json")}}


def locked():
    data = read(LOCK)
    require(isinstance(data.pop("created"), str) and data == identity(), "Changed control source")
    return digest(LOCK)


def results(rows):
    fresh, old, prior, base = first()
    original = scored(fresh, old, prior)
    groups = {}
    for (ident, inputs), r in zip(schedule(fresh), rows, strict=True):
        validate_row(r, ident, inputs)
        groups.setdefault((r["id"], r["arm"], r["order"]), []).append(r)

    def grade(item, pred, key):
        truth = item["worlds"]
        return {"id": item["id"], "pair": item["pair"], "pred": pred, "exact": pred == truth,
                "novel": len(truth) > 1, "arm": key, "inputTokens": 0, "outputTokens": 0, "inferenceMs": 0,
                "actions": {m: outcome(truth, m, policy(pred, m, "common", [])) for m in MODES}}

    def counts(items):
        stats = summarize(items)
        for field in ("inputTokens", "outputTokens", "inferenceMs", "calls"):
            del stats[field]
        return stats

    def last(row):
        lines = row["raw"].strip().splitlines()
        return lines[-1].strip() if lines else ""

    summary = {"usage": {}}
    for key in ("omit", "swap", "one"):
        records = [r for r in rows if r["arm"] == key]
        summary["usage"][key] = {"calls": len(records), **{
            k: sum(r[k] for r in records) for k in ("inputTokens", "outputTokens", "inferenceMs")}}

    for order, label in enumerate(("ordinary", "reversed")):
        standard = [r for r in original if r["arm"] == "B" and r["order"] == order]
        by_kind = {"original": standard}
        part = {}
        for variant in ("omit", "swap"):
            records = [groups[item["id"], variant, order][0] for item in fresh]
            by_kind[variant] = records
            letter, program = [[grade(item, decode({**r, "arm": "B"}, key)[0], key)
                                for item, r in zip(fresh, records, strict=True)] for key in ("B", "B_prime")]
            part[variant] = {"letters": counts(letter), "program": counts(program),
                             "lettersToProgram": compare(letter, program),
                             "originalToLetters": compare(standard, letter)}
        part["lastLines"] = {kind: {k: sum(last(r) == k for r in rs) for k in ("KEEP BDH", "KEEP ACG")}
                             for kind, rs in by_kind.items()}
        part["followSwitch"] = sum(last(a) == "KEEP BDH" and last(b) == "KEEP ACG"
                                   for a, b in zip(standard, by_kind["swap"], strict=True))
        summary[label] = part

    bits, binary = Counter(), []
    for item in fresh:
        candidates, good = [], True
        records = groups[item["id"], "one", 0]
        require(sorted(r["menu"][0] for r in records) == list(range(8)), "Missing binary trial")
        for r in records:
            target = "1" if r["menu"][0] in item["worlds"] else "0"
            value = r["raw"].strip()
            if r["finish"] != "stop" or value not in ("0", "1"):
                value, good = "invalid", False
            bits[target + ":" + value] += 1
            if value == "1":
                candidates.append(r["menu"][0])
        binary.append(grade(item, sorted(candidates) if good else [], "one"))
    summary["one"] = {"counts": counts(binary), "truth:prediction": dict(bits),
                      "alwaysInclude": sum(v for k, v in bits.items() if k.startswith("1:")),
                      "alwaysExclude": sum(v for k, v in bits.items() if k.startswith("0:")),
                      "correct": bits["0:0"] + bits["1:1"]}
    return summary


def report(folder, rows):
    return {"generationsSha256": digest(folder / "generations.json"),
            "manifestSha256": digest(folder / "manifest.json"), **results(rows)}


def verify(folder=EVIDENCE):
    evidence = read(folder / "manifest.json")
    require(isinstance(evidence.pop("created"), str)
            and evidence == {"lock": locked(), **provenance()}, "Wrong model or protocol")
    rows = read(folder / "generations.json")
    require(type(rows) is list and len(rows) == 384, "Wrong number of calls")
    stats = read(folder / "summary.json")
    require(fingerprint(stats) == fingerprint(report(folder, rows)), "Control summary differs")
    return rows, stats


def generate(args):
    path = args.output
    models = provenance()
    seal = locked()
    trials = list(schedule(first()[0]))
    require(len(trials) == 384 and weights(args.model) == models["weightsAndTokenizer"], "Wrong inputs")
    path.mkdir(parents=True, exist_ok=False)
    rows = []
    with worker(args.python, args.model) as (packages, infer):
        require(packages == models["inference"], "Unexpected inference environment")
        new(path / "manifest.json", {"created": timestamp(), "lock": seal, **models})
        with (path / "partial.txt").open("x", encoding="utf-8") as trace:
            for ident, inputs in trials:
                generated = infer(inputs)
                require(set(ident).isdisjoint(generated), "Worker supplied trial identity")
                row = {**ident, **generated}
                validate_row(row, ident, inputs)
                rows.append(row)
                print(canonical(row), file=trace, flush=True)
                if len(rows) % 32 == 0:
                    print("Completed", len(rows), "of", len(trials), flush=True)
    require(locked() == seal and weights(args.model) == models["weightsAndTokenizer"], "Source or model changed")
    new(path / "generations.json", rows)
    new(path / "summary.json", report(path, rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(required=True, dest="mode")
    modes.add_parser("freeze").add_argument("--output", required=True, type=Path)
    for mode in ("verify", "generate"):
        cmd = modes.add_parser(mode)
        cmd.add_argument("--python", required=mode == "generate", type=Path)
        cmd.add_argument("--model", required=mode == "generate", type=Path)
        if mode == "generate":
            cmd.add_argument("--output", required=True, type=Path)
        else:
            cmd.add_argument("--folder", type=Path, default=EVIDENCE)
    a = parser.parse_args()
    if a.mode == "freeze":
        require(len(list(schedule(first()[0]))) == 384, "Wrong number of trials")
        new(a.output, {"created": timestamp(), **identity()})
        print(digest(a.output))
    elif a.mode == "generate":
        generate(a)
    else:
        saved, stats = verify(a.folder)
        if a.model:
            require(weights(a.model) == provenance()["weightsAndTokenizer"], "Model differs")
        if a.python:
            require(a.model, "Provide tokenizer with --model")
            items = [{"inputs": x, "sha256": r["promptSha256"], "tokens": r["inputTokens"]}
                     for (_, x), r in zip(schedule(first()[0]), saved, strict=True)]
            with tempfile.TemporaryDirectory(prefix="format-probe-") as home:
                subprocess.run([str(a.python.absolute()), "-B", str(BASE / "run.py"), "check-inputs",
                                "--model", str(a.model.resolve(strict=True))], input=canonical(items),
                               env=isolated(home), encoding="utf-8", check=True)
            print("Model, prompts and input lengths match.")
        print("Verified", len(saved), "supplementary calls. Binary exact:", stats["one"]["counts"]["exact"])
