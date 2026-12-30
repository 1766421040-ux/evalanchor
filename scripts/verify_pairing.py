#!/usr/bin/env python3
"""Offline replay of paired-loss sensitivity with an independent exhaustive check."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, permutations
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from evalanchor.contracts import ContractError, canonical, loads, read_json
from evalanchor.pairing import assess_cap, pairing_report, render_html
from evalanchor.pairing_cli import ARCHIVES, read_archive
from evalanchor.repeat_sources import orderops_suite
from verify_v4 import CHECKSUMS, verify_release_v4


def require(ok, reason):
    if not ok:
        raise ContractError(reason)


def exhaustive_check(suite, report):
    """No optimizing code used here: only direct reads of the source bit pairs."""
    n = suite["repeats"]
    require(n in (2, 4), "Reproduction expects the two- or four-trial archives")
    runs = {role: next(r for r in suite["runs"] if r["name"] == report[role])
            for role in ("baseline", "candidate")}
    orders = list(permutations(range(n)))
    totals = [0] * len(orders)
    lower, upper, observed_gains = 0, 0, 0
    for a, b, row in zip(runs["baseline"]["rows"], runs["candidate"]["rows"], report["rows"], strict=True):
        require(a["id"] == b["id"] == row["id"], "Changed task key")
        for key, source in (("baseline", a), ("candidate", b)):
            require(row[key] == [trial["ok"] for trial in source["trials"]]
                    and row[key + "_indices"] == [trial["index"] for trial in source["trials"]],
                    "Changed witness references")
        losses = []
        for order in orders:
            changes = [(a["trials"][i]["ok"], b["trials"][j]["ok"]) for i, j in enumerate(order)]
            losses.append(changes.count((True, False)))
            if changes.count((False, True)) - losses[-1] != sum(row["candidate"]) - sum(row["baseline"]):
                raise ContractError("Permutation changed the net per-task result")
        observed_gains += sum(not x["ok"] and y["ok"] for x, y in zip(a["trials"], b["trials"], strict=True))
        require((min(losses), losses[0], max(losses)) == (row["min"], row["recorded"], row["max"]),
                "Wrong per-task endpoint")
        for bound in ("min", "max"):
            require(losses[orders.index(tuple(row[bound + "_permutation"]))] == row[bound], "Wrong per-task witness")
        lower += min(losses)
        upper += max(losses)
        totals = [x + y for x, y in zip(totals, losses, strict=True)]
    require(report["ranges"] == {"recorded": [totals[0]] * 2, "global": [min(totals), max(totals)],
                                 "task": [lower, upper]}, "Bounds disagree with direct enumeration")
    require(observed_gains == report["recorded_gains"] and observed_gains - totals[0] == report["net"],
            "Net result or original gains disagree")
    for bound, target in (("min", min(totals)), ("max", max(totals))):
        cert = report["global"][bound]
        require(totals[orders.index(tuple(cert["permutation"]))] == target, "Wrong global witness")
    return {str(v): totals.count(v) for v in sorted(set(totals))}


def seed_columns(raw_dir, sources):
    """Check the column labels on the pinned 2025 inputs, independently of any agent RNG."""
    columns = {0: 626729, 1: 373753, 2: 361454, 3: 1567}
    counts = Counter()
    for item in sources:
        raw = (Path(raw_dir) / item["file"]).read_bytes()
        require(sha256(raw).hexdigest() == item["sha256"], "Changed original input")
        counts_by_trial = Counter()
        for sim in loads(raw.decode("utf-8"))["simulations"]:
            i, seed = sim["trial"], sim["seed"]
            require(type(i) is int and type(seed) is int and columns.get(i) == seed,
                    "Unexpected registered simulation seed by trial")
            counts_by_trial[i] += 1
        require(set(counts_by_trial) == set(columns) and len(set(counts_by_trial.values())) == 1,
                "Incomplete trial columns")
        counts[item["domain"]] += sum(counts_by_trial.values())
    return {"files": len(sources), "simulations": sum(counts.values()), "by_domain": dict(counts),
            "seeds_by_trial": list(columns.values()), "model_sampling_seed_verified": False}


def reproduce(root, *, experiment_dir=None, raw_dir=None):
    root = Path(root)
    verify_release_v4(root, include_orderops=False, raw_dir=raw_dir)
    require(ARCHIVES == {name: CHECKSUMS[name] for name in ("airline", "retail", "telecom")},
            "Archive digests differ from the original releases")
    suites = [read_archive(root / f"artifacts/reliability-v0.4/{domain}.json") for domain in ARCHIVES]
    if experiment_dir is not None:
        for path in ("test-v2", "test-long-v2"):
            suites.append(orderops_suite(Path(experiment_dir) / path / "experiment.json"))
    rows, reports = [], []
    for suite in suites:
        for left, right in combinations(suite["runs"], 2):
            r = pairing_report(suite, left["name"], right["name"])
            row = {k: r[k] for k in ("domain", "source", "baseline", "candidate", "tasks", "pairs",
                                     "baseline_passes", "candidate_passes", "net", "recorded_losses",
                                     "recorded_gains", "ranges", "variable_tasks", "evidence")}
            row["global_permutation_counts"] = exhaustive_check(suite, r)
            rows.append(row)
            reports.append(r)
    example = next(r for r in reports if r["domain"] == "retail"
                   and r["baseline"] == "gpt-4.1-2025-04-14" and r["candidate"] == "claude-3-7-sonnet-20250219")
    # Example chosen retrospectively. Keep the historical cap policy unmodified.
    checks = [assess_cap(example, match, 50) for match in ("recorded", "global", "task")]
    require(checks[1]["single_swap"] == {"columns": [2, 3], "losses": 52}, "Example flip changed")
    example_info = {key: example[key] for key in ("baseline", "candidate", "domain")}
    result = {"rows": rows, "post_hoc_cap_example": {**example_info, "assessments": checks}}
    # One small portable page for the nine public pairs. Native paths are reproduced separately.
    public = [r for r in reports if r["source"] == "tau2" and r is not example]
    html = render_html([example, *public], match="global", cap=50, example=True)
    return result, html


def verify_pairing(root=ROOT, *, experiment_dir=None, raw_dir=None):
    root = Path(root)
    actual, html = reproduce(root, experiment_dir=experiment_dir, raw_dir=raw_dir)
    expected = read_json(root / "artifacts/repeat-pairing/summary.json")
    require(len(expected["rows"]) == 21, "Incomplete release summary")
    if experiment_dir is None:
        expected["rows"] = expected["rows"][:9]
    require(canonical(actual) == canonical(expected), "Saved paired-loss audit differs")
    require(html == (root / "docs/repeat-pairing.html").read_text(encoding="utf-8"),
            "Saved interactive witness differs")
    result = {"verified": True, "public_pairs": 9, "native_pairs": 0 if experiment_dir is None else 12,
              "model_requests": 0, "new_deployment_decisions": 0}
    if raw_dir is not None:
        # Original inputs were already reimported and compared above, including the full task × trial grid.
        data = (root / "artifacts/reliability-v0.4/sources.json").read_bytes()
        require(sha256(data).hexdigest() == CHECKSUMS["sources"], "Changed source manifest")
        result["registered_trials"] = seed_columns(raw_dir, loads(data.decode("utf-8"))["sources"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-orderops", action="store_true", help="Require both restored native experiments")
    parser.add_argument("--raw-dir", type=Path, help="Reimport nine local 2025 originals and verify their seed columns")
    args = parser.parse_args()
    try:
        check = verify_pairing(experiment_dir=ROOT / "experiments" if args.with_orderops else None,
                               raw_dir=args.raw_dir)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise SystemExit(f"Repeat pairing verification failed: {exc}") from None
    print(json.dumps(check, ensure_ascii=False, indent=2))
