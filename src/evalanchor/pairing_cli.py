"""Audit one regression-count cap under an explicitly chosen matching rule."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from .contracts import ContractError, canonical, loads
from .pairing import SCOPES, assess_cap, pairing_report, render_html
from .repeat_sources import orderops_suite, tau2_suite

# Match the immutable projection bytes separately pinned by scripts/verify_v4.py.
ARCHIVES = {
    "airline": "3567674cd30a381ad3f52a8ec66b580649f978965a773e2ca91aae943754ad1b",
    "retail": "3de8ff8bc5b05c44983af2d7687984067b9c537daff98945b268c0b816850274",
    "telecom": "429bb4371561583bdea82d1bb55338b8cb977c1a8fdc287080c86563a57156a3",
}
EXIT = {"within_limit": 0, "over_limit": 1, "pairing_sensitive": 2}


def read_archive(path):
    data = Path(path).read_bytes()
    digest = sha256(data).hexdigest()
    if digest not in ARCHIVES.values():
        raise ContractError("Expected a pinned archive. Use tau2 with raw inputs for other logs.")
    return loads(data.decode("utf-8"))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Distinguish invalid CLI flags from a pairing-sensitive cap (exit 2).
        raise ContractError(f"{message}. See evalanchor pairing --help")


def main(argv):
    parser = _Parser(prog="evalanchor pairing", description=__doc__, allow_abbrev=False)
    parser.add_argument("source", choices=("archive", "tau2", "orderops"),
                        help="One pinned v0.4 ledger, compatible raw tau2 logs or one full OrderOps run")
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--baseline", required=True, help="Exact configuration name")
    parser.add_argument("--candidate", required=True, help="Exact configuration name")
    parser.add_argument("--match", choices=SCOPES, required=True,
                        help="Recorded keys, one unknown global column permutation or one per task")
    parser.add_argument("--cap", type=int, required=True, help="Inclusive cap on lost successes")
    parser.add_argument("--output", type=Path, help="Optional new file for witnesses and dual certificates")
    parser.add_argument("--html", type=Path, help="Optional new offline visualization")
    args = parser.parse_args(argv)
    outputs = [p for p in (args.output, args.html) if p is not None]
    paths = args.inputs + outputs
    if len({p.resolve() for p in paths}) != len(paths):
        raise ContractError("Use distinct paths for all inputs and outputs")
    if any(q.resolve() in p.resolve().parents for p in paths for q in outputs):
        raise ContractError("An output file cannot also be used as a parent directory")
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise ContractError("Use new output paths. Existing files are not overwritten")
    if args.source == "tau2":
        suite = tau2_suite(args.inputs)
    else:
        if len(args.inputs) != 1:
            raise ContractError(f"{args.source} requires exactly one input")
        suite = (read_archive if args.source == "archive" else orderops_suite)(args.inputs[0])
    report = pairing_report(suite, args.baseline, args.candidate)
    check = assess_cap(report, args.match, args.cap)
    page = render_html([report], match=args.match, cap=args.cap) if args.html else None
    payload = canonical({"assessment": check, "report": report}) + "\n" if args.output else None
    for path, data in ((args.output, payload), (args.html, page)):
        if path is not None:
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(data)
    print(f"{report['domain']} · {report['pairs']} 对 · 通过数 "
          f"{report['baseline_passes']} → {report['candidate_passes']} · 原配退化 {report['recorded_losses']} 次")
    limits = report["ranges"]
    print("全题同换的端点为 {}、{} 次，逐题独立的端点为 {}、{} 次。".format(*limits["global"], *limits["task"]))
    print(f"{args.match} · {check['status']} · {check['reason']}")
    if swap := check["single_swap"]:
        i, j = swap["columns"]
        print(f"只交换候选第 {i+1}、{j+1} 列，退化数就变为 {swap['losses']}。")
        trace = check["swap_trace"]
        example = trace["example"]
        print(f"{len(trace['increased'])} 道题各增加 1 次，{len(trace['decreased'])} 道题各减少 1 次。"
              f"任务 {example['task_id']!r} 只看这两列，退化 {example['before']} → {example['after']} 次。")
    print(report["pairing_note"])
    print("只有原配保留原始重复编号。此处只检查指定的退化上限。")
    return EXIT[check["status"]]
