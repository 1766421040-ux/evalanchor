"""Repeated-task reliability on complete binary trials, with exact short-circuiting.

A callback sees only the next trial index. A missing/failed invocation is never
silently scored as a negative. No stochastic independence assumption is needed
for the finite-table identities below.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import comb
import re

from .contracts import ContractError, fingerprint


def _require(condition, message):
    if not condition:
        raise ContractError(message)


def _validate_nk(n: int, k: int) -> None:
    _require(type(n) is int and type(k) is int and 1 <= k <= n <= 256,
             "Use integers with 1 <= k <= n <= 256")


def pass_bounds(n: int, k: int, *, observed: int, successes: int) -> tuple[Fraction, Fraction]:
    """Sharp finite-table bounds on pass^k over all binary suffix completions."""
    _validate_nk(n, k)
    _require(type(observed) is int and type(successes) is int and 0 <= successes <= observed <= n,
             "Invalid observed/success counts")
    denominator = comb(n, k)
    return (Fraction(comb(successes, k), denominator),
            Fraction(comb(successes + n - observed, k), denominator))


def audit_coverage(skipped: int, flagged: int, sample: int) -> tuple[Fraction, Fraction]:
    """Probabilities of seeing none and all flagged trials in a uniform suffix audit.

    Each draw is a trial, without replacement. The size of the flagged
    subset is known only retrospectively or as an explicit sensitivity
    assumption. This does not model how often an agent will make errors.
    """
    _require(all(type(v) is int for v in (skipped, flagged, sample)) and
             0 <= flagged <= skipped and 0 <= sample <= skipped, "Invalid audit population or sample")
    denominator = comb(skipped, flagged)
    return (Fraction(comb(skipped - sample, flagged), denominator),
            Fraction(comb(sample, flagged), denominator))


@dataclass(frozen=True)
class Prefix:
    outcomes: tuple[bool, ...]
    lower: Fraction
    upper: Fraction

    @property
    def exact(self) -> bool:
        return self.lower == self.upper


def evaluate_until_exact(n: int, k: int, run_trial: Callable[[int], bool],
                         *, limit: int | None = None) -> Prefix:
    """Evaluate in trial order until pass^k is fixed or a hard limit is reached.

    The callback must reset the task per trial and return a real boolean.
    Exceptions propagate. A cap can yield an interval instead of a point.
    Do not use this prefix to approximate other metrics or a safety audit.
    """
    _validate_nk(n, k)
    if limit is None:
        limit = n
    _require(type(limit) is int and 0 <= limit <= n, "Invalid trial limit")
    outcomes = []
    successes = 0
    lower, upper = pass_bounds(n, k, observed=0, successes=0)
    for trial in range(limit):
        value = run_trial(trial)
        _require(type(value) is bool, "Trial did not return a binary verdict")
        outcomes.append(value)
        successes += value
        lower, upper = pass_bounds(n, k, observed=len(outcomes), successes=successes)
        if lower == upper:
            break
    return Prefix(tuple(outcomes), lower, upper)


def _review_trial(trial, size):
    _require(isinstance(trial, dict) and type(trial.get("ok")) is bool, "Non-binary trial")
    _require(type(trial.get("index")) is int and 0 <= trial["index"] < size, "Invalid source index")
    for key in ("fail", "warnings", "tools"):
        _require(isinstance(trial.get(key), list) and
                 all(isinstance(x, str) and x.strip() for x in trial[key]), f"Invalid {key}")
    _require(type(trial.get("calls")) is int and trial["calls"] == len(trial["tools"]),
             "Assistant call count mismatch")
    _require(trial["ok"] == (not trial["fail"]), "Contradictory failure reasons")
    if "refund" in trial:
        receipt = trial["refund"]
        fields = {"tool_cents", "reply_cents", "read_index", "write_index", "reply_index"}
        _require(isinstance(receipt, dict) and set(receipt) == fields and
                 all(type(v) is int and v >= 0 for v in receipt.values()) and
                 receipt["read_index"] < receipt["write_index"] == receipt["reply_index"] - 1 and
                 receipt["tool_cents"] > 0, "Invalid refund comparison")


def validate_suite(suite):
    """Never reduce two incomplete or differently defined task sets to an intersection."""
    _require(isinstance(suite, dict) and suite.get("source") in ("tau2", "orderops"),
             "Unknown repeated-trial source")
    _require(isinstance(suite.get("domain"), str) and suite["domain"].strip(), "Missing domain")
    n = suite.get("repeats")
    _validate_nk(n, 1)
    runs = suite.get("runs")
    _require(isinstance(runs, list) and len(runs) >= 2, "Need at least two configurations")
    names, hashes = set(), set()
    reference_ids = reference_protocol = None
    native_indexes = set()
    for run in runs:
        _require(isinstance(run, dict), "Invalid run")
        name = run.get("name")
        _require(isinstance(name, str) and name.strip() and name not in names,
                 "Invalid or duplicate configuration")
        names.add(name)
        for field in ("source_sha256", "protocol_sha256"):
            _require(isinstance(run.get(field), str) and re.fullmatch(r"[0-9a-f]{64}", run[field]),
                     f"Invalid {field}")
        if suite["source"] == "tau2":
            _require(run["source_sha256"] not in hashes, "Repeated source file")
            hashes.add(run["source_sha256"])
        rows = run.get("rows")
        _require(isinstance(rows, list) and rows, "Empty trial grid")
        ids, indexes = [], set()
        for row in rows:
            _require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"].strip(),
                     "Invalid task ID")
            ids.append(row["id"])
            trials = row.get("trials")
            _require(isinstance(trials, list) and len(trials) == n, "Incomplete trial grid")
            for trial in trials:
                _review_trial(trial, n * len(rows) * (len(runs) if suite["source"] == "orderops" else 1))
                _require(trial["index"] not in indexes, "Duplicate source index")
                indexes.add(trial["index"])
                if suite["source"] == "orderops":
                    _require(trial["index"] not in native_indexes, "Repeated OrderOps record")
                    native_indexes.add(trial["index"])
                    _require(run["source_sha256"] == runs[0]["source_sha256"], "Mixed experiments")
                if "refund" in trial:
                    _require(suite["source"] == "tau2" and suite["domain"] == "airline",
                             "Refund review only supports tau2 airline")
        _require(len(set(ids)) == len(ids), "Duplicate task")
        if reference_ids is None:
            reference_ids, reference_protocol = ids, run["protocol_sha256"]
        _require(ids == reference_ids, "Task IDs or ordering differ")
        _require(run["protocol_sha256"] == reference_protocol, "Task definition or protocol drift")
    return suite


def _metrics(run, n):
    trials = [row["trials"] for row in run["rows"]]
    values = [tuple(t["ok"] for t in row) for row in trials]
    counts = [sum(v) for v in values]
    tasks = len(counts)
    total = tasks * n
    curve = []
    for k in range(1, n + 1):
        all_hits = sum(comb(c, k) for c in counts)
        none_hits = sum(comb(n - c, k) for c in counts)
        denominator = tasks * comb(n, k)
        used = 0
        expected = Fraction()
        for outcomes, count in zip(values, counts, strict=True):
            prefix = evaluate_until_exact(n, k, outcomes.__getitem__)
            if not prefix.exact or prefix.lower != Fraction(comb(count, k), comb(n, k)):
                raise ContractError("Short-circuit result disagrees with full trial table")
            used += len(prefix.outcomes)
            # r-th failure in a uniformly permuted list, else consume all n.
            failures, r = n - count, n - k + 1
            expected += Fraction(r * (n + 1), failures + 1) if failures >= r else n
        curve.append({"k": k, "all": all_hits / denominator, "any": (denominator - none_hits) / denominator,
                      "used_for_all": used, "skipped_for_all": total - used,
                      "mean_used_random_order": round(float(expected), 6)})
    flat = [t for row in trials for t in row]
    receipts = [t for t in flat if "refund" in t]
    mismatch = [t for t in receipts if t["refund"]["tool_cents"] != t["refund"]["reply_cents"]]
    return {"name": run["name"], "tasks": tasks, "trials": total,
            "refund_review": {"comparable": len(receipts), "flagged": len(mismatch),
                              "flagged_on_pass": sum(t["ok"] for t in mismatch),
                              "source_indexes": sorted(t["index"] for t in mismatch)},
            "successes": sum(counts), "always": counts.count(n), "never": counts.count(0),
            "sometimes": tasks - counts.count(0) - counts.count(n),
            "count_histogram": [counts.count(i) for i in range(n + 1)],
            "curve": curve,
            "failure_checks": dict(sorted(Counter(x for t in flat for x in t["fail"]).items())),
            "passed_with_warning": sum(t["ok"] and bool(t["warnings"]) for t in flat),
            "assistant_tool_calls": sum(t["calls"] for t in flat)}


def _compare(left, right, n):
    gains, losses = [], []
    delta = 0
    for a, b in zip(left["rows"], right["rows"], strict=True):
        u = sum(t["ok"] for t in a["trials"])
        v = sum(t["ok"] for t in b["trials"])
        delta += v - u
        if u == n and v < n:
            losses.append(a["id"])
        if u < n and v == n:
            gains.append(a["id"])
    return {"baseline": left["name"], "candidate": right["name"],
            "delta_successes": delta, "gained_all": gains, "lost_all": losses,
            "ranking_reversal": delta * (len(gains) - len(losses)) < 0}


def summarize(suite):
    """Task-weighted description only. Never emit a deployment decision here."""
    validate_suite(suite)
    n = suite["repeats"]
    return {"schema_version": 1, "domain": suite["domain"], "source": suite["source"],
            "repeats": n, "weighting": "equal_task", "retrospective": True,
            "grid_sha256": fingerprint(suite),
            "runs": [_metrics(r, n) for r in suite["runs"]],
            "comparisons": [_compare(a, b, n) for a, b in combinations(suite["runs"], 2)]}


def render_html(suites):
    """Embed validated JSON as inert text, including user-supplied IDs."""
    from importlib.resources import files
    from .contracts import canonical

    suites = [validate_suite(s) for s in suites]
    _require(suites and len({s["domain"] for s in suites}) == len(suites), "Need unique domains")
    template = files("evalanchor").joinpath("templates/reliability.html").read_text(encoding="utf-8")
    _require(template.count("__EVALANCHOR_DATA__") == 1, "Unexpected template marker count")
    data = canonical({"schema_version": 1, "suites": suites}).replace("<", "\\u003c")
    return template.replace("__EVALANCHOR_DATA__", data)
