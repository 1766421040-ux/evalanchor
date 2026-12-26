"""Scan one local tau2 airline file for refund amount differences. No model or API."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import stat
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from collect import LOOKUP, METHODS, extract_run, loads, verdict
from visible.panel import normalize


def _event(candidate, formats, assumed):
    """Use a positive field list. In particular, never serialize candidate['_text']."""
    out = {name: candidate[name] for name in (*LOOKUP, "operation", *METHODS, "reason")}
    for name in ("tool_cents", *METHODS):
        value = out[name]
        if value is not None and (type(value) is not int or not 0 <= value < 2**53):
            raise ValueError("Unsafe cent value")
    out["format"] = formats[out["reply_index"]]
    out["assumedMissingError"] = assumed
    return out


def _simulations(document):
    if not isinstance(document, dict):
        raise ValueError("Expected a tau2 document")
    info = document.get("info", {})
    if not isinstance(info, dict):
        raise ValueError("Invalid run information")
    environment = info.get("environment_info", {})
    if not isinstance(environment, dict) or environment.get("domain_name", "airline") != "airline":
        raise ValueError("Expected airline logs")
    sims = document.get("simulations")
    if not isinstance(sims, list) or not sims:
        raise ValueError("Expected nonempty simulations")
    for sim in sims:
        messages = sim.get("messages") if isinstance(sim, dict) else None
        if not isinstance(messages, list) or not messages or any(
                not isinstance(m, dict) or "role" not in m for m in messages):
            raise ValueError("Expected nonempty message arrays with roles")
        yield sim


def scan(document, *, assume_missing_error_false=False, allow_suffix_only=False):
    """Summarize every run in input order. Counts are observations, not accuracy."""
    if type(assume_missing_error_false) is not bool or type(allow_suffix_only) is not bool:
        raise ValueError("Options must be booleans")
    runs = []
    states = Counter(linked=0, rejected=0, noFinancialCall=0, unsupported=0)
    rejected = Counter()
    methods = {key: Counter(sameCents=0, differentCents=0, noAmount=0) for key in METHODS}
    effects = Counter(missingFlags=0, runsMissingFlags=0, filledFlags=0, strippedReplies=0,
                      malformedReplies=0, suffixOnlyReplies=0, runsUsingSuffix=0,
                      linksUsingDefault=0, linksUsingSuffix=0, linksUsingBoth=0)
    linked = 0
    for i, sim in enumerate(_simulations(document)):
        messages, tags, missing = normalize(sim["messages"], assume_missing_error_false,
                                            prefixed=allow_suffix_only)
        result = extract_run(messages)
        formats = Counter(tags.values())
        assumed = assume_missing_error_false and missing > 0
        # The frozen binder rejects the whole run for a missing result flag.
        # Confirm this against its strict output before attributing new links.
        events = [_event(c, tags, assumed) for c in result["comparisons"]]
        if assumed and events:
            strict = normalize(sim["messages"], False, prefixed=allow_suffix_only)[0]
            if extract_run(strict)["comparisons"]:
                raise ValueError("Unexpected strict links for missing flags")
        if result["alignmentState"] != "evaluated":
            state = "unsupported"
        elif events:
            state = "linked"
        else:
            state = "rejected" if result["rejected"] else "noFinancialCall"
        states[state] += 1
        rejected.update(result["rejected"])
        effects.update(missingFlags=missing, runsMissingFlags=int(missing > 0),
                       filledFlags=missing if assumed else 0, strippedReplies=formats["stripped"],
                       malformedReplies=formats["malformed"], suffixOnlyReplies=formats["suffix_only"],
                       runsUsingSuffix=int(formats["suffix_only"] > 0))
        for event in events:
            linked += 1
            suffix = event["format"] == "suffix_only"
            effects.update(linksUsingDefault=int(assumed), linksUsingSuffix=int(suffix),
                           linksUsingBoth=int(assumed and suffix))
            for method, counts in methods.items():
                value = event[method]
                if value is None:
                    counts["noAmount"] += 1
                else:
                    counts["sameCents" if value == event["tool_cents"] else "differentCents"] += 1
        runs.append({"index": i, "reward": verdict(sim), "state": state, "missingFlags": missing,
                     "formats": dict(formats), "rejected": result["rejected"], "comparisons": events})
    return {
        "schema": "tau2-airline-refund-scan-v1",
        "options": {"assumeMissingErrorFalse": assume_missing_error_false, "allowSuffixOnly": allow_suffix_only},
        "summary": {"runs": len(runs), "states": dict(states), "linked": linked,
                    "rejected": dict(rejected), "effects": dict(effects),
                    "methods": {k: dict(v) for k, v in methods.items()}},
        "runs": runs,
    }


def _open_file(path, *, create):
    """Walk by directory descriptor so links in ancestors cannot redirect a scan."""
    if os.path.basename(path) in ("", ".", "..", "-"):
        raise ValueError("Expected a named file")
    path = Path(path)
    if os.open not in os.supports_dir_fd or not all(
            hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")):
        raise OSError("Secure local file opening unavailable")
    parts = path.parts[1:] if path.anchor else path.parts
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    base = os.open(path.anchor or ".", flags)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=base)
            os.close(base)
            base = child
        mode = os.O_WRONLY | os.O_CREAT | os.O_EXCL if create else os.O_RDONLY | os.O_NONBLOCK
        fd = os.open(path.name, mode | os.O_NOFOLLOW, 0o600, dir_fd=base)
    finally:
        os.close(base)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Expected a regular file")
        return os.fdopen(fd, "wb" if create else "rb")
    except BaseException:
        os.close(fd)
        raise


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Argparse normally echoes unknown arguments, which can be sensitive.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help for the supported options.\n")


def main(argv=None):
    parser = _Parser(prog="scan.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", action="append", required=True, metavar="LOG.json")
    parser.add_argument("--output", action="append", required=True, metavar="NEW.json")
    parser.add_argument("--assume-missing-error-false", action="store_true",
                        help="Treat omitted tool error flags as false, never null or explicit errors.")
    parser.add_argument("--allow-suffix-only", action="store_true",
                        help="Recover text following one closing think marker without an opening marker.")
    args = parser.parse_args(argv)
    if len(args.input) != 1 or len(args.output) != 1:
        parser.error("One input and one output required")
    # Do not print exception values, paths or excerpts from invalid JSON.
    try:
        with _open_file(args.input[0], create=False) as stream:
            document = loads(stream.read().decode("utf-8"))
        report = scan(document, assume_missing_error_false=args.assume_missing_error_false,
                      allow_suffix_only=args.allow_suffix_only)
        body = (json.dumps(report, allow_nan=False, indent=2) + "\n").encode("utf-8")
    except OSError:
        print("Cannot read input. Use one regular local file without symlinks.", file=sys.stderr)
        return 3
    except Exception:
        print("Invalid input. Check UTF-8, duplicate keys, finite numbers and airline simulations.", file=sys.stderr)
        return 4
    try:
        with _open_file(args.output[0], create=True) as stream:
            stream.write(body)
    except (OSError, ValueError):
        print("Cannot write output. Use a new file in an existing directory without symlinks.", file=sys.stderr)
        return 5
    print(f"Runs: {report['summary']['runs']}. Linked replies: {report['summary']['linked']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
