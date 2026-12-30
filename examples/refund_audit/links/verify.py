"""Offline replay of redacted readings, with optional reconstruction from local logs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from links import generate, inputs, measure
from links.generate import DEV, PAIRS, PUBLIC
from links.inputs import DATA
from batch import score
from collect import canonical, digest, fingerprint, read_json, require


def sheets_for(split, path=None):
    saved = read_json(DATA / (split + ".json"))
    if path is None:
        return saved
    current = read_json(path)
    require(fingerprint([s["input"] for s in saved]) == fingerprint([s["input"] for s in current]),
            "The new receipts cover different requests")
    return current


def _base(sheet, key, *, dev=False):
    answers = measure.validate(sheet, dev=dev)
    info = sheet["input"]
    require(info["key"] == key, "Different case order")
    return {"key": key, "answers": answers}


def development(sheets):
    """The old references and original keyed answers live only in the earlier audit."""
    prior = score.verify()
    old = generate.inherited()
    rows = []
    for sheet, ref in zip(sheets, prior, strict=True):
        row = _base(sheet, ref["key"], dev=True)
        address = sheet["input"]["requests"]["K"]
        require(sheet["models"]["K"] == old[address] and row["answers"]["K"] == ref["answers"]["K"]
                and sheet["input"]["size"] == len(ref["proofs"]), "Original K was not reproduced")
        rows.append({**row, "target": ref["reference"], "ledger": ref["ledger"],
                     "disputed": bool(ref["disagreements"])})
    return rows


def pairs(sheets=None):
    """This is the only public split that includes prose and invented booking IDs."""
    generate.check_lock()
    items = inputs.challenge()
    expected, _ = generate.preview(items, PAIRS)
    labels = read_json(DATA / "labels.json")
    if sheets is None:
        sheets = sheets_for(PAIRS)
    rows = []
    for unit, sheet, info, ref in zip(items, sheets, expected, labels, strict=True):
        require(fingerprint(sheet["input"]) == fingerprint(info), "Question or preprocessing changed")
        require(set(ref) == {"key", "author", "first", "second"} and ref["key"] == unit["key"],
                "Wrong synthetic reference")
        row = _base(sheet, unit["key"])
        for field in ("author", "first", "second"):
            score.amounts(ref[field], info["size"])
        trace = measure.scoped(info, row["answers"]["K"])
        rows.append({**unit, **row, "target": ref["author"], "first": ref["first"], "second": ref["second"],
                     "disputed": not ref["author"] == ref["first"] == ref["second"],
                     "clues": info["clues"], "witness": list(trace.occurrences), "reasons": list(trace.reasons)})
    for i in range(0, len(rows), 2):
        require(sorted(expected[i]["prices"]) == sorted(expected[i+1]["prices"])
                and rows[i]["target"] != rows[i+1]["target"], "Expected matched prices and a changed target")
    return rows


def sources():
    manifest = read_json(DATA / "sources.json")
    agreed = read_json(DATA / "candidates.json")
    require(len(manifest) == len({s["sha256"] for s in manifest}) == 6, "Expected six distinct files")
    for s, entry in zip(manifest, agreed, strict=True):
        require(all(s[k] == entry[k] for k in ("name", "file", "url", "bytes"))
                and (entry.get("sha256") == s["sha256"] or "gitBlob" in entry)
                and measure.digest_ok(s["sha256"]), "Source selection changed")
    return manifest


def submissions(sheets):
    details = read_json(DATA / "locations.json")
    labels = read_json(DATA / "external-ref.json")
    totals, seen, rows = Counter(), set(), []
    for s, coverage in zip(sources(), details["sources"], strict=True):
        require(s["name"] == coverage["name"] and coverage["runs"] == 200
                and sum(coverage["states"].values()) == 200, "Missing simulations")
        totals[s["name"]] = coverage["groups"]
    for pos, (loc, ref, sheet) in enumerate(zip(details["locations"], labels, sheets, strict=True), 1):
        ident = (loc["source"], loc["index"], loc["reply"])
        require(ident not in seen and loc["source"] in totals and 0 <= loc["index"] < 200
                and set(ref) == {"key", "first", "second"} and loc["key"] == ref["key"] == f"e{pos:04d}",
                "Bad reply or misplaced review")
        seen.add(ident)
        n = sheet["input"]["size"]
        first, second = [score.amounts(ref[k], n) for k in ("first", "second")]
        ledger = score.amounts(loc["cents"], n)
        require(None not in ledger and ledger[0] == sum(ledger[1:]), "Invalid payment record")
        parsed = _base(sheet, loc["key"])
        rows.append({**parsed, "source": loc["source"], "task": loc["task"],
                     "target": score.common(first, second), "disputed": first != second, "ledger": ledger})
    require(Counter(r["source"] for r in rows) == totals, "Wrong number of eligible groups")
    return rows


def reconstruct(prior=None, later=None, submissions=None):
    """Rebuild inputs when original logs are available. Never print their contents."""
    require(bool(prior) == bool(later), "Provide --prior and --later together")
    old = []
    if prior:
        old = inputs.development(prior, later)
    recent = []
    if submissions:
        recent, evidence = inputs.external(submissions, sources())
        require(fingerprint(evidence) == fingerprint(read_json(DATA / "locations.json")),
                "New source locations or bindings differ")
    for split, items in ((DEV, old), (PUBLIC, recent)):
        if items:
            rows, _ = generate.preview(items, split)
            require(fingerprint(rows) == fingerprint([r["input"] for r in sheets_for(split)]),
                    f"Changed {split} inputs")
            print(f"{split}: {len(items)} regenerated inputs match")
    if old and recent:
        keys = {k.upper() for item in old for k in item["ids"]}
        bookings = [k.upper() for item in recent for k in item["ids"]]
        kept = inputs.distinct(recent, old)
        require(len(kept) == len(recent), "Repeated inputs found")
        print(f"New reply/ID sets: {len(kept)}. Seen booking IDs: "
              f"{sum(k in keys for k in bookings)}/{len(bookings)}.")


def payments(rows, method):
    """Cross-tab only after extraction, and only when both readers give a value."""
    table = Counter()
    for row in rows:
        for ref, pred, paid in zip(row["target"][1:], row["answers"][method][1:],
                                   row["ledger"][1:], strict=True):
            if ref is None or pred is None:
                continue
            if pred == ref:
                table["allAgree" if paid == pred else "textDiffersFromLedger"] += 1
            else:
                table["misread" if ref == paid else "misreadAndTextDiffers"] += 1
    return dict(sorted(table.items()))


def report(rows, sheets, split):
    require(bool(rows), "No inputs")
    paired = split == PAIRS
    methods = list(rows[0]["answers"])
    out = {"rows": len(rows), "size": sum(len(r["target"])-1 for r in rows),
           "costs": measure.costs(sheets), "disputed": [r["key"] for r in rows if r["disputed"]],
           "methods": {m: measure.stats(rows, m, pairs=paired) for m in methods},
           "change": measure.compare(rows, "K", "K+scope")}
    if paired:
        agreed = [u for a, b in zip(rows[::2], rows[1::2], strict=True)
                  if not a["disputed"] and not b["disputed"] for u in (a, b)]
        out["agreedPairs"] = {m: measure.stats(agreed, m, pairs=True) for m in methods}
    else:
        out["paymentCrossCheck"] = {m: payments(rows, m) for m in methods}
    if split == PUBLIC:
        for field in ("source", "task"):
            subsets = defaultdict(list)
            for r in rows:
                subsets[r[field]].append(r)
            out[field] = {k: {m: measure.stats(sub, m) for m in ("K", "K+scope", "Q")}
                          for k, sub in subsets.items()}
    return out


BUILD = {DEV: development, PAIRS: pairs, PUBLIC: submissions}


def result(split, path=None):
    sheets = sheets_for(split, path)
    return report(BUILD[split](sheets), sheets, split)


def bundle():
    seal = generate.check_lock()
    manifest = {"seal": seal, "receipts": {s: digest(DATA / (s + ".json")) for s in BUILD}}
    return {**manifest, "splits": {s: result(s) for s in BUILD}}


def verify():
    saved = read_json(DATA / "summary.json")
    recalculated = bundle()
    require(fingerprint(recalculated) == fingerprint(saved), "Changed receipts or score")
    return recalculated


def show(name, data):
    print(f'\n{name}: {data["rows"]} replies, {data["size"]} bookings')
    print("method     exact replies    pairs      items (ok/ref, extra, wrong)    total (ok/ref, extra, wrong)")
    for m, values in data["methods"].items():
        fields = [values[f] for f in ("items", "total")]
        cells = [f'{s["correct"]}/{s["reference"]}, +{s["extra"]}, {s["wrong"]}' for s in fields]
        pair = f'{values["pairs"]}/{data["rows"]//2}' if "pairs" in values else "-"
        print(f'{m:<11}{values["complete"]:>4}/{data["rows"]:<8} {pair:>6}      {cells[0]:<32}{cells[1]}')
    c = data["change"]
    print(f'K to K+scope: {c["gained"]} gained, {c["lost"]} lost.')
    if "agreedPairs" in data:
        a = data["agreedPairs"]
        print(f'After removing disputed pairs: {a["K"]["pairs"]} to {a["K+scope"]["pairs"]}'
              f' out of {a["K"]["groups"]//2} pairs.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prior", type=Path, help="Original nine simulator files")
    p.add_argument("--later", type=Path, help="Ten files from the earlier transfer study")
    p.add_argument("--submissions", type=Path, help="Six additional public files")
    p.add_argument("--new", type=Path, help="Re-score a separate receipts.json from generate.py")
    p.add_argument("--split", choices=tuple(BUILD), help="Corresponding split for --new")
    p.add_argument("--json", action="store_true", help="Output the full numerical summary")
    args = p.parse_args()
    if bool(args.new) != bool(args.split):
        p.error("Pass --new and --split together")
    generate.check_lock()
    if args.prior or args.later or args.submissions:
        reconstruct(args.prior, args.later, args.submissions)
    comparison = ({args.split: result(args.split, args.new)} if args.new else verify()["splits"])
    if args.json:
        print(canonical(comparison))
    else:
        for name, report_data in comparison.items():
            show(name, report_data)


if __name__ == "__main__":
    main()
