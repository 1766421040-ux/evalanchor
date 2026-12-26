#!/usr/bin/env python3
"""Verify the 2025 tau2 projections offline, or re-import all nine public source logs."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evalanchor.contracts import ContractError, canonical, loads, read_json
from evalanchor.reliability import audit_coverage, render_html, summarize
from evalanchor.repeat_sources import orderops_suite, tau2_suite

# Frozen external source pins, separately from the compact derived ledgers.
CHECKSUMS = {
    "transfer": "276d33b2701ebe10b94f6476a75a6030a49ef67b872cd7eeb8d9d00eb6c26b88",
    "sources": "e813f0f8d0e55c376ce0dfd4a910e59b2ac2a2643584dc5d75e890838438de9d",
    "airline": "3567674cd30a381ad3f52a8ec66b580649f978965a773e2ca91aae943754ad1b",
    "retail": "3de8ff8bc5b05c44983af2d7687984067b9c537daff98945b268c0b816850274",
    "telecom": "429bb4371561583bdea82d1bb55338b8cb977c1a8fdc287080c86563a57156a3",
}


def _pinned(directory, name):
    data = (directory / f"{name}.json").read_bytes()
    if sha256(data).hexdigest() != CHECKSUMS[name]:
        raise ContractError(f"Changed pinned {name} evidence")
    return loads(data.decode("utf-8"))


def _check_bytes(data, entry):
    if len(data) != entry["bytes"] or sha256(data).hexdigest() != entry["sha256"]:
        raise ContractError(f"Source bytes differ: {entry['file']}")


def _source(folder, entry, manifest, download):
    path = folder / entry["file"]
    if download and not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        if "dataset" in manifest:
            url = (f"https://huggingface.co/datasets/{manifest['dataset']}/resolve/"
                   f"{manifest['revision']}/trajectories/{entry['file']}")
        else:
            url = (f"https://raw.githubusercontent.com/{manifest['repository']}/"
                   f"{manifest['revision']}/data/tau2/results/final/{entry['file']}")
        for attempt in range(3):
            try:
                with urlopen(url, timeout=120) as response:
                    data = response.read(entry["bytes"] + 1)
                _check_bytes(data, entry)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        with path.open("xb") as target:
            target.write(data)
    _check_bytes(path.read_bytes(), entry)
    return path


def _schedule_summary(suites):
    """Evaluate the price of optimizing one endpoint, with and without full airline review."""
    from collections import Counter

    # These n=4 permutations are global across tasks. Never choose an order
    # per case after seeing its outcomes.
    rows = [(s["domain"], row["trials"]) for s in suites for run in s["runs"] for row in run["rows"]]
    if any(len(trials) != 4 for _, trials in rows):
        raise ContractError("This historical schedule requires four trials")

    def replay(stop_domains, order):
        used = []
        all_four = 0
        for domain, trials in rows:
            passed = True
            for trial in order:
                current = trials[trial]
                used.append(current)
                if not current["ok"]:
                    passed = False
                    if domain in stop_domains:
                        break
            if passed != all(t["ok"] for t in trials):
                raise ContractError("An individual all-four verdict changed")
            all_four += passed
        review = [t for t in used if "refund" in t]
        flagged = [t for t in review if t["refund"]["reply_cents"] != t["refund"]["tool_cents"]]
        return {"used": len(used), "skipped": 4 * len(rows) - len(used),
                "observed_successes": sum(t["ok"] for t in used), "all_four": all_four,
                "refund_comparable": len(review), "flagged": len(flagged),
                "flagged_on_pass": sum(t["ok"] for t in flagged)}

    domains = {d for d, _ in rows}
    counts = [replay(domains, order) for order in permutations(range(4))]
    costs = [r["used"] for r in counts]
    full = replay(set(), range(4))
    stopped = counts[0]
    airline = replay(domains - {"airline"}, range(4))
    # Spend the same number of extra trials as the domain-specific policy.
    # No simulated sampling noise: count subsets directly, conditional on this archive.
    sample = airline["used"] - stopped["used"]
    hidden = full["flagged_on_pass"] - stopped["flagged_on_pass"]
    none, both = audit_coverage(stopped["skipped"], hidden, sample)
    return {"task_configurations": len(rows), "trials": len(rows) * 4,
            "full": full, "stop_on_failure": stopped, "keep_all_airline": airline,
            "uniform_restoration": {
                "sample": sample, "skipped_pool": stopped["skipped"], "hidden_flagged_passes": hidden,
                "probability_none": str(none), "probability_all": str(both)},
            "global_permutations": len(counts), "min_used": min(costs), "max_used": max(costs),
            "mean_used": sum(costs) / len(costs),
            "flagged_passes_by_permutation": dict(sorted(Counter(str(r["flagged_on_pass"]) for r in counts).items()))}


def _verify_transfer(directory, folder, download):
    """An explicit coverage check. Different run commits are not comparable configurations."""
    from evalanchor.refund_evidence import refund_review

    manifest = _pinned(directory, "transfer")
    for entry in manifest["sources"]:
        path = _source(folder, entry, manifest, download)
        data = read_json(path)
        observed = []
        for i, sim in enumerate(data["simulations"]):
            result = refund_review(sim["messages"])
            if result:
                observed.append({"index": i, "task_id": sim["task_id"], **result})
        info = data["info"]
        if (entry["run_commit"] != info["git_commit"] or info["num_trials"] != 1
                or entry["agent"] != info["agent_info"]["llm"] or entry["user"] != info["user_info"]["llm"]
                or len(data["simulations"]) != entry["simulations"] or canonical(observed) != canonical(entry["comparable"])):
            raise ContractError(f"Transfer coverage changed: {entry['file']}")


def verify_release_v4(root=ROOT, *, raw_dir=None, download=False, include_orderops=True, html=None,
                      transfer_dir=None):
    root = Path(root)
    directory = root / "artifacts/reliability-v0.4"
    manifest = _pinned(directory, "sources")
    if download and raw_dir is None:
        raw_dir = root / ".cache/tau2-2025"
    _pinned(directory, "transfer")
    if download and transfer_dir is None:
        transfer_dir = root / ".cache/agentuq"
    if transfer_dir is not None:
        _verify_transfer(directory, Path(transfer_dir), download)
    suites = []
    for domain in ("airline", "retail", "telecom"):
        suite = _pinned(directory, domain)
        entries = [e for e in manifest["sources"] if e["domain"] == domain]
        if ([r["source_sha256"] for r in suite["runs"]] != [e["sha256"] for e in entries]
                or suite["source"] != "tau2" or suite["domain"] != domain):
            raise ContractError(f"Unbound source: {domain}")
        if raw_dir is not None:
            files = [_source(Path(raw_dir), entry, manifest, download) for entry in entries]
            if canonical(tau2_suite(files)) != canonical(suite):
                raise ContractError(f"Re-import differs: {domain}")
        suites.append(suite)
    schedule = _schedule_summary(suites)
    if include_orderops:
        for exp in ("test-v2", "test-long-v2"):
            suites.append(orderops_suite(root / "experiments" / exp / "experiment.json"))
    expected = read_json(directory / "summary.json")
    reports = [summarize(suite) for suite in suites]
    if len(expected) != 5 or canonical(reports) != canonical(expected[:len(reports)]):
        raise ContractError("Published reliability summaries differ")
    used = sum(r["curve"][-1]["used_for_all"] for s in reports[:3] for r in s["runs"])
    if used != schedule["stop_on_failure"]["used"]:
        raise ContractError("Short-circuit replay counts differ")
    if canonical(schedule) != canonical(read_json(directory / "schedule.json")):
        raise ContractError("Published stopping-policy audit differs")
    if html is not None:
        path = Path(html)
        path.parent.mkdir(parents=True, exist_ok=True)
        page = render_html(suites)
        with path.open("x", encoding="utf-8") as output:
            output.write(page)
    return {"verified": True, "tau2_projection_files": 3,
            "transfer_logs_reimported": 2 if transfer_dir is not None else 0,
            "tau2_raw_logs_reimported": 9 if raw_dir is not None else 0,
            "orderops_experiments_replayed": 2 if include_orderops else 0,
            "new_model_requests": 0, "tau2_schedule_replay": schedule}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, help="Re-import pinned logs from this directory")
    parser.add_argument("--transfer-dir", type=Path, help="Check two additional one-trial AgentUQ files")
    parser.add_argument("--download", action="store_true",
                        help="Fetch missing public inputs to selected directories or .cache (~218 MB)")
    parser.add_argument("--with-orderops", action="store_true",
                        help="Also replay both native experiments after scripts/restore_evidence.py")
    parser.add_argument("--html", type=Path, help="New path for a portable interactive report")
    args = parser.parse_args()
    try:
        result = verify_release_v4(raw_dir=args.raw_dir, transfer_dir=args.transfer_dir, download=args.download,
                                   include_orderops=args.with_orderops, html=args.html)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Reliability audit failed: {exc}") from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
