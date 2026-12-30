"""Generate new receipts. At verification time neither MLX nor model weights are needed."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from links import inputs
from links.methods import HERE, prepare, record
from links.choices import question_set
from links.worker import local
from batch import score
from collect import canonical, digest, fingerprint, loads, new, read_json, require

DEV = "development"
PAIRS = "pairs"
PUBLIC = "submissions"


def identity():
    files = [HERE / name for name in (
        "choices.py", "inputs.py", "methods.py", "generate.py", "measure.py",
        "worker.py", "menu_worker.py", "protocol.md")]
    files.extend(HERE.parent / "batch" / name for name in (
        "interface.py", "dataset.py", "scan_batch.py", "ledger.py", "rubric.md", "score.py", "scope.py"))
    files.extend(HERE.parent / name for name in (
        "visible/interface.py", "visible/panel.py", "visible/run_visible.py",
        "collect.py", "alignment.py"))
    files.extend(HERE.parents[2] / "src/evalanchor" / name for name in (
        "refund_links.py", "refund_review.py", "contracts.py"))
    files.extend(inputs.DATA / name for name in (
        "questions.json", "labels.json", "candidates.json", "sources.json", "external-ref.json",
        "development.json", "locations.json"))
    files.extend(HERE.parents[1] / "jobshop" / "notices" / name for name in (
        "run.py", "mlx_worker.py"))
    files.extend(HERE.parent / "batch" / "evidence" / name for name in (
        "data.json", "generations.json", "reader-a.json", "reader-b.json"))
    return {f.relative_to(HERE.parents[2]).as_posix(): digest(f) for f in files}


def check_lock():
    require(read_json(HERE / "lock.json")["files"] == identity(), "Changed protocol or inputs")
    return digest(HERE / "lock.json")


def packet(split, *, prior=None, later=None, submissions=None):
    if split == PAIRS:
        return inputs.challenge()
    if split == DEV and prior and later:
        return inputs.development(prior, later)
    if split == PUBLIC and submissions:
        return inputs.external(submissions, read_json(inputs.DATA / "sources.json"))[0]
    raise ValueError("Pass both --prior and --later, or --submissions for another archive")


def preview(items, split):
    """Return transcript-free inputs separately from private model requests."""
    public, pending = [], []
    for item in items:
        rep, info, prompts = prepare(item)
        if split != DEV:
            prompts = {"K": prompts["K"]}
            info["requests"] = {"K": info["requests"]["K"]}
        q = question_set(rep)
        prompts["Q"] = q
        info["requests"]["Q"] = fingerprint(q) if q else None
        public.append(info)
        pending.append((item["ids"], rep, prompts))
    return public, pending


def inherited():
    """Reuse only exact calls from the original keyed run."""
    score.verify()
    stored = read_json(score.EVIDENCE / "generations.json")
    return {r["inputSha256"]: {k: v for k, v in r.items() if k != "inputSha256"} for r in stored}


def generate(args):
    seal = check_lock()
    items = packet(args.split, prior=args.prior, later=args.later, submissions=args.submissions)
    rows, schedule = preview(items, args.split)
    folder = args.output
    folder.mkdir(parents=True, exist_ok=False)
    new(folder / "inputs.json", rows)
    old = inherited() if args.split == DEV else {}
    with (folder / "generated.txt").open("x", encoding="utf-8") as trace:
        for menu in (False, True):
            with local(args.model, args.python, menu=menu) as infer:
                for pos, (row, (ids, reply, prompts)) in enumerate(zip(rows, schedule, strict=True), 1):
                    for mode, request in prompts.items():
                        if (mode == "Q") != menu or request is None:
                            continue
                        address = fingerprint(request)
                        if mode == "K" and args.split == DEV:
                            result = old[address]
                        elif menu:
                            result = infer(request)
                        else:
                            result = record(mode, reply, ids, infer(request))
                        header = {"key": row["key"], "mode": mode, "request": address}
                        print(canonical({**header, "result": result}), file=trace, flush=True)
                    if pos % 12 == 0:
                        print(pos, "/", len(rows), "menu" if menu else "values", flush=True)
    require(seal == check_lock(), "Study changed while running")
    combine(folder, rows)


def combine(folder, rows):
    calls = [loads(line) for line in (folder / "generated.txt").read_text().splitlines()]
    index = {(r["key"], r["mode"]): r for r in calls}
    require(len(calls) == len(index), "Duplicate model calls")
    sheets = []
    for info in rows:
        models = {}
        for mode, address in info["requests"].items():
            if address is None:
                models[mode] = None
                continue
            call = index.pop((info["key"], mode))
            require(call["request"] == address, "Misaligned prompt")
            models[mode] = call["result"]
        sheets.append({"input": info, "models": models})
    require(not index, "Unexpected calls")
    with (folder / "receipts.json").open("x", encoding="utf-8") as handle:
        print("[", ",\n".join(canonical(r) for r in sheets), "]", file=handle)
    return sheets


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("split", choices=(DEV, PAIRS, PUBLIC))
    for name in ("prior", "later", "submissions", "output", "python", "model"):
        p.add_argument("--" + name, type=Path, required=name in ("output", "python", "model"))
    generate(p.parse_args())
