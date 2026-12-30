"""Offline decision trees and public-shop proof replay. No OR-Tools needed."""
from __future__ import annotations

from functools import cache
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1] / "examples" / "jobshop" / "questions"


@pytest.fixture(scope="module")
def modules():
    # The example can run outside an installed package.
    sys.path.insert(0, str(ROOT))
    try:
        import planner
        import workshop
    finally:
        sys.path.pop(0)
    return planner, workshop


def test_replay_and_html_from_another_directory(tmp_path):
    for script, *args in (("run.py", "verify"), ("export.py", "--output", str(tmp_path/"questions.html"))):
        subprocess.run([sys.executable, "-B", str(ROOT/script), *args],
                       cwd=tmp_path, check=True, timeout=120)
    html = (tmp_path/"questions.html").read_text(encoding="utf-8")
    assert html == (ROOT / "demo.html").read_text(encoding="utf-8")
    raw = html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    data = json.loads(raw)
    assert len(data["shops"]) == 16
    assert all(set(row) == {"slots", "now", "trials"} for row in data["shops"].values())
    assert len(data["worlds"]) == 19 and "__TREES__" not in html
    summary = data["summary"]
    assert summary["single/limit3"]["defer"] == 492
    assert summary["range/limit3"] == {
        "commit": 384, "escalate": 446, "defer": 82, "calls": 2220, "slots": 6269, "maxCalls": 3}
    assert summary["range/perSlot3"]["slots"] == 5583
    assert summary["range/perSlot"]["slots"] == summary["single/decision"]["calls"] == 4034


def test_frontier_and_incomplete_evidence(modules):
    p, _ = modules
    # Two worlds, both individually possible, no common witness.
    table = {"accepted": {"1": [[0]], "2": [[1]]}, "rejected": [3]}
    proof = p.Frontier(2, table)
    assert proof.stop((1, 2)) is None
    assert proof.stop((0, 2)) == "commit"
    assert proof.stop((3,)) == "escalate"
    for changed in ([], [2], [3, 3], [3, True], [2, 3], [4]):
        with pytest.raises(ValueError):
            p.Frontier(2, {**table, "rejected": changed})


def test_missing_answers_and_weighted_queries(modules):
    p, _ = modules
    stop = lambda worlds: "commit" if len(worlds) == 1 else None
    worlds = (0, 1, 2)
    tree = p.plan(worlds, stop, weights={0: 1, 1: 1, 2: 10})
    assert tree.root.question == 2
    assert p.walk(tree, lambda q: None) == ("defer", worlds, [(2, None)])
    with pytest.raises(ValueError):
        p.walk(tree, lambda q: 1)
    for invalid in ({"weights": {0: 0, 1: 1, 2: 2}}, {"budget": True},
                    {"questions": [3]}, {"charge": "free"}):
        with pytest.raises(ValueError):
            p.plan(worlds, stop, **invalid)
    assert p.plan(worlds, stop, budget=0).root.action == "defer"


def test_frozen_operations_and_adjacent_intervals(modules):
    _, w = modules
    shop = w.Shop.read([[(0, 3)], [(0, 2)]], [[0], [3]], 2, [(0, 3, 5)])
    assert shop.valid([[0], [5]], 1, 7)
    for invalid in ([[1], [5]], [[False], [5]], [[0], [4]], [[0], [6]], [[0]], [[0], [2]]):
        assert not shop.valid(invalid, 1, 7)
    with pytest.raises(ValueError):
        w.Shop.read([[(0, 3)]], [[0]], 2, [(0, 3, 5), (0, 4, 6)])


def _independent_score(calendars, questions, witnesses, cap):
    """Separate exercise: count reachable worlds with sets, not the tree builder.

    A collection can commit iff it fits one witness. Classify worlds by
    testing that set containment explicitly. Return cost across every path.
    """
    groups = [frozenset(q for q in calendars if q & int(mask) == q) for mask in witnesses]
    viable = frozenset().union(*groups)
    yes_groups = [frozenset(q for q in calendars if q & ask) for ask in questions]

    @cache
    def best(left, depth):
        if left.isdisjoint(viable) or any(left <= group for group in groups):
            return 0, 0
        if depth == 0:
            return len(left), 0
        costs = []
        for pos in yes_groups:
            yes, no = left & pos, left - pos
            if yes and no:
                missing_a, a = best(yes, depth-1)
                missing_b, b = best(no, depth-1)
                costs.append((missing_a+missing_b, len(left)+a+b))
        return min(costs)

    score = best(frozenset(calendars), cap)
    best.cache_clear()
    return score


def test_three_calls_independent_all_shops():
    # The two menus are derived from raw slot positions, not the planner.
    singles = [2**i for i in range(10)]
    ranges = [sum(singles[a:b]) for a in range(10) for b in range(a+1, a//5*5+6)]
    worlds = [0] + [r for r in ranges if r.bit_count() <= 2]
    archive = json.loads((ROOT/"frontiers.json").read_bytes())
    for menu, target in ((singles, [492, 2464]), (ranges, [82, 2220])):
        outcomes = [_independent_score(worlds, menu, t["accepted"], 3)
                    for row in archive.values() for t in row["trials"]]
        assert [sum(column) for column in zip(*outcomes)] == target
