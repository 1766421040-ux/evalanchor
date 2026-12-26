"""Compare full repeated-task grids. A successful audit is not a release pass."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .contracts import ContractError
from .reliability import render_html, summarize
from .repeat_sources import orderops_suite, tau2_suite


def main(argv):
    parser = argparse.ArgumentParser(prog="evalanchor reliability", description=__doc__)
    parser.add_argument("source", choices=("tau2", "orderops"))
    parser.add_argument("inputs", type=Path, nargs="+",
                        help="Two or more 2025 tau2 runs in one domain, or one OrderOps experiment")
    parser.add_argument("--output", type=Path, required=True, help="Descriptive comparison JSON")
    parser.add_argument("--html", type=Path, help="Self-contained read-only report")
    args = parser.parse_args(argv)
    paths = [*args.inputs, args.output] + ([args.html] if args.html else [])
    if len({p.resolve() for p in paths}) != len(paths):
        raise ContractError("Use distinct input and output paths")
    outputs = [args.output] + ([args.html] if args.html else [])
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise ContractError("Use new output paths. Existing files are not overwritten")
    if args.source == "orderops":
        if len(args.inputs) != 1:
            raise ContractError("OrderOps requires one complete experiment")
        suite = orderops_suite(args.inputs[0])
    else:
        suite = tau2_suite(args.inputs)
    result = summarize(suite)
    page = render_html([suite]) if args.html else None
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")
    if args.html:
        args.html.parent.mkdir(exist_ok=True, parents=True)
        with args.html.open("x", encoding="utf-8") as stream:
            stream.write(page)
    print(f"{result['domain']}: {len(result['runs'])} configurations, "
          f"{result['repeats']} repeats. Descriptive audit only. {args.output}")
    return 0
