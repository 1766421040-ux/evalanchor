"""Stress-test a count of lost successes under explicit repeat-matching assumptions.

The validated same-index result remains the registered observation. Extremal
matches are counterfactual bookkeeping on the same records, never new trials.
All indices in JSON are zero based. No independence assumption is needed.
"""
from __future__ import annotations

from itertools import combinations

from .contracts import ContractError, canonical, fingerprint
from .reliability import validate_suite

SCOPES = ("recorded", "global", "task")


def _check(valid, message):
    if not valid:
        raise ContractError(message)


def verify_assignment(cost, witness, *, maximize=False):
    """Verify a permutation and its dual bound without invoking the optimizer.

    For a minimum, u_i + v_j <= cost_ij with equality on matched edges.
    Reverse the inequality for a maximum. Costs and potentials are integers.
    """
    n = len(cost)
    _check(n > 0 and all(len(row) == n and all(type(x) is int for x in row)
                         for row in cost), "Expected a square integer cost matrix")
    _check(isinstance(witness, dict) and type(witness.get("losses")) is int,
           "Missing integer assignment value")
    for key in ("permutation", "row_dual", "column_dual"):
        vec = witness.get(key)
        _check(isinstance(vec, list) and len(vec) == n and all(type(x) is int for x in vec),
               f"Invalid assignment vector: {key}")
    col, u, v = (witness[k] for k in ("permutation", "row_dual", "column_dual"))
    _check(sorted(col) == list(range(n)), "Assignment is not a permutation")
    _check(sum(cost[i][j] for i, j in enumerate(col)) == witness["losses"] == sum(u) + sum(v),
           "Witness cost or dual objective mismatch")
    sign = -1 if maximize else 1
    _check(all(sign * (cost[i][j] - u[i] - v[j]) >= 0 for i in range(n) for j in range(n)),
           "Infeasible assignment dual")


def _assignment(cost, *, maximize=False):
    """Hungarian shortest augmenting paths, square integer costs, O(n^3)."""
    n = len(cost)
    sign = -1 if maximize else 1
    u, v = [min(sign * c for c in row) for row in cost], [0] * n
    # 'owner' maps columns to rows. 'col' maps rows to matched columns.
    owner, col = [-1] * n, [-1] * n
    for root in range(n):
        rows, columns = [], []
        live = [True] * n
        slack, pred = [None] * n, [-1] * n
        i = root
        while True:
            rows.append(i)
            chosen = -1
            for j in range(n):
                if not live[j]:
                    continue
                gap = sign * cost[i][j] - u[i] - v[j]
                if slack[j] is None or gap < slack[j]:
                    slack[j], pred[j] = gap, i
                if chosen == -1 or slack[j] < slack[chosen]:
                    chosen = j
            # Make a new edge tight while keeping existing matched edges tight.
            step = slack[chosen]
            for i_seen in rows:
                u[i_seen] += step
            for j_seen in columns:
                v[j_seen] -= step
            for j in range(n):
                if live[j]:
                    slack[j] -= step
            if owner[chosen] == -1:
                break
            live[chosen] = False
            columns.append(chosen)
            i = owner[chosen]
        # Flip the alternating path back to the unmatched root.
        while chosen != -1:
            i = pred[chosen]
            displaced = col[i]
            owner[chosen], col[i] = i, chosen
            chosen = displaced
    witness = {"losses": sum(cost[i][j] for i, j in enumerate(col)), "permutation": col,
               "row_dual": [sign * x for x in u], "column_dual": [sign * y for y in v]}
    verify_assignment(cost, witness, maximize=maximize)
    return witness


def _losses(a, b, permutation):
    return sum(a[i] and not b[j] for i, j in enumerate(permutation))


def _task(a, b):
    """Construct both sharp endpoints, matching success slots first or last."""
    x, y = ([t["ok"] for t in row["trials"]] for row in (a, b))
    n = len(x)
    left = sorted(range(n), key=x.__getitem__, reverse=True)
    low, high = max(sum(x) - sum(y), 0), min(sum(x), n - sum(y))
    record = {
        "id": a["id"], "baseline": x, "candidate": y,
        "baseline_indices": [t["index"] for t in a["trials"]],
        "candidate_indices": [t["index"] for t in b["trials"]],
        "recorded": _losses(x, y, range(n)), "min": low, "max": high,
    }
    for key, reverse in (("min", True), ("max", False)):
        right = sorted(range(n), key=y.__getitem__, reverse=reverse)
        perm = [0] * n
        for i, j in zip(left, right, strict=True):
            perm[i] = j
        _check(_losses(x, y, perm) == record[key], "Per-task witness disagrees with bound")
        record[key + "_permutation"] = perm
    return record


def pairing_report(suite, baseline: str, candidate: str) -> dict:
    """Compute both sharp stress ranges without changing existing scores or pairing keys."""
    validate_suite(suite)
    runs = {r["name"]: r for r in suite["runs"]}
    _check(all(isinstance(name, str) and name in runs for name in (baseline, candidate))
           and baseline != candidate, "Select two distinct, existing configuration names")
    a, b = runs[baseline], runs[candidate]
    n = suite["repeats"]
    rows = [_task(x, y) for x, y in zip(a["rows"], b["rows"], strict=True)]
    cost = [[0] * n for _ in range(n)]
    for row in rows:
        failed = [j for j, ok in enumerate(row["candidate"]) if not ok]
        for i, hit in enumerate(row["baseline"]):
            if hit:
                for j in failed:
                    cost[i][j] += 1
    minimum, maximum = _assignment(cost), _assignment(cost, maximize=True)
    observed = sum(row["recorded"] for row in rows)
    _check(observed == sum(cost[i][i] for i in range(n)), "Recorded loss count changed")
    lo, hi = (sum(row[key] for row in rows) for key in ("min", "max"))
    _check(lo <= minimum["losses"] <= observed <= maximum["losses"] <= hi,
           "The nested matching assumptions gave inconsistent endpoints")
    old, new = (sum(sum(row[key]) for row in rows) for key in ("baseline", "candidate"))
    return {
        "schema_version": 1, "kind": "repeat_pairing_sensitivity",
        "domain": suite["domain"], "source": suite["source"],
        "baseline": baseline, "candidate": candidate, "repeats": n,
        "tasks": len(rows), "pairs": len(rows) * n,
        "baseline_passes": old, "candidate_passes": new, "net": new - old,
        "recorded_losses": observed, "recorded_gains": observed + new - old,
        "ranges": {"recorded": [observed, observed],
                   "global": [minimum["losses"], maximum["losses"]], "task": [lo, hi]},
        "global": {"cost": cost, "min": minimum, "max": maximum},
        "variable_tasks": sum(row["min"] < row["max"] for row in rows),
        "rows": rows,
        "registered_key": ["task_id", "trial"] if suite["source"] == "tau2" else ["case_id", "repeat"],
        "pairing_note": (
            "τ² 的导入协议包含逐格模拟种子。相同模拟种子不能证明模型内部的随机抽样相同。"
            if suite["source"] == "tau2" else
            "OrderOps 的种子用于调度。重复编号标识同一任务的运行轮次，不能证明模型内部的随机抽样相同。"
        ),
        "evidence": {"baseline_sha256": a["source_sha256"], "candidate_sha256": b["source_sha256"],
                     "protocol_sha256": a["protocol_sha256"], "grid_sha256": fingerprint(suite)},
        "scope": "Finite binary table. Only recorded preserves the original repeat keys. "
                 "Other matches are stress tests, not confidence intervals or deployment approval.",
    }


def _swap(cost, observed, limit):
    """Find a single transposition that flips this cap, if one exists."""
    best = None
    for i, j in combinations(range(len(cost)), 2):
        losses = observed - cost[i][i] - cost[j][j] + cost[i][j] + cost[j][i]
        if (losses <= limit) != (observed <= limit):
            candidate = (abs(losses - observed), i, j, losses)
            if best is None or candidate < best:
                best = candidate
    if best is None:
        return None
    _, i, j, losses = best
    return {"columns": [i, j], "losses": losses}


def _swap_trace(report, swap):
    """Trace one transposition to all affected tasks and a minimal two-pair witness."""
    if swap is None:
        return None
    i, j = swap["columns"]
    changed = {-1: [], 1: []}
    for row in report["rows"]:
        a, b = row["baseline"], row["candidate"]
        delta = (a[i] - a[j]) * (b[i] - b[j])
        if delta:
            changed[delta].append(row)
    net = swap["losses"] - report["recorded_losses"]
    _check(net == len(changed[1]) - len(changed[-1]), "Swap does not explain all changed tasks")
    # Prefer a task with identical outcomes before the swap. Break ties in source grid order.
    task = min(changed[1 if net > 0 else -1], key=lambda row: row["baseline"] != row["candidate"])
    pair = {field: [task[field][i], task[field][j]]
            for field in ("baseline", "candidate", "baseline_indices", "candidate_indices")}
    return {"increased": [row["id"] for row in changed[1]], "decreased": [row["id"] for row in changed[-1]],
            "example": {"task_id": task["id"], **pair,
                        "before": _losses(pair["baseline"], pair["candidate"], (0, 1)),
                        "after": _losses(pair["baseline"], pair["candidate"], (1, 0))}}


def assess_cap(report, match: str, cap: int) -> dict:
    """Check only a caller-specified loss cap on a pairing_report result."""
    _check(match in SCOPES, "Select recorded, global or task matching")
    _check(type(cap) is int and 0 <= cap <= report["pairs"], "Cap must be an integer between 0 and pair count")
    lo, hi = report["ranges"][match]
    if hi <= cap:
        verdict, reason = "within_limit", f"允许的配对最多退化 {hi} 次，未超过上限 {cap}。"
    elif lo > cap:
        verdict, reason = "over_limit", f"允许的配对至少退化 {lo} 次，超过上限 {cap}。"
    else:
        verdict, reason = "pairing_sensitive", f"存在退化 {lo} 次和 {hi} 次的配对，上限 {cap} 会给出相反结论。"
    swap = _swap(report["global"]["cost"], report["recorded_losses"], cap) if match != "recorded" else None
    return {"match": match, "cap": cap, "status": verdict, "reason": reason,
            "single_swap": swap, "swap_trace": _swap_trace(report, swap), "release_decision": False}


def render_html(reports, *, match, cap, example=False):
    """Inert, self-contained visualization. Identifiers are rendered as text."""
    from importlib.resources import files

    _check(bool(reports), "No comparisons supplied")
    for report in reports:
        assess_cap(report, match, cap)
    data = canonical({"reports": reports, "match": match, "cap": cap, "example": example})
    template = files("evalanchor").joinpath("templates/pairing.html").read_text(encoding="utf-8")
    _check(template.count("__PAIRING_DATA__") == 1, "Unexpected template marker count")
    return template.replace("__PAIRING_DATA__", data.replace("<", "\\u003c"))
