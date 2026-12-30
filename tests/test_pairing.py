"""Separate synthetic counterexamples from checks on frozen historical projections."""
from copy import deepcopy
from hashlib import sha256
from itertools import permutations, product
import json
from pathlib import Path
from random import Random

import pytest

from evalanchor.cli import main
from evalanchor.contracts import ContractError, read_json
from evalanchor.pairing import (
    SCOPES, _assignment, assess_cap, pairing_report, render_html, verify_assignment,
)
from evalanchor.pairing_cli import read_archive

ROOT = Path(__file__).resolve().parents[1]
RETAIL = ROOT / "artifacts/reliability-v0.4/retail.json"
BASELINE = "gpt-4.1-2025-04-14"
CANDIDATE = "claude-3-7-sonnet-20250219"


def fixture(a, b):
    def run(name, rows):
        return {"name": name, "source_sha256": name * 64, "protocol_sha256": "c" * 64,
                "rows": [{"id": f"x{i}", "trials": [
                    {"index": i * len(bits) + j, "ok": bool(x), "calls": 0, "tools": [], "warnings": [],
                     "fail": [] if x else ["DB"]} for j, x in enumerate(bits)
                ]} for i, bits in enumerate(rows)]}
    return {"domain": "unit-test", "source": "tau2", "repeats": len(a[0]),
            "runs": [run("a", a), run("b", b)]}


def test_two_trials_are_enough_to_flip_a_cap():
    s = fixture([[1, 0]], [[1, 0]])
    snapshot = deepcopy(s)
    r = pairing_report(s, "a", "b")
    assert r["net"] == 0 and r["ranges"] == {"recorded": [0, 0], "global": [0, 1], "task": [0, 1]}
    check = assess_cap(r, "global", 0)
    assert check["status"] == "pairing_sensitive"
    assert check["single_swap"] == {"columns": [0, 1], "losses": 1}
    assert check["swap_trace"]["example"]["after"] == 1
    assert assess_cap(r, "recorded", 0)["swap_trace"] is None
    assert assess_cap(r, "recorded", 0)["status"] == "within_limit"
    assert r["rows"][0]["max_permutation"] == [1, 0]
    assert s == snapshot


def test_decreasing_swap_preserves_both_directions_and_original_indices():
    s = fixture([[1, 0]] * 3, [[0, 1], [1, 0], [0, 1]])
    report = pairing_report(s, "a", "b")
    check = assess_cap(report, "global", 1)
    assert check["single_swap"] == {"columns": [0, 1], "losses": 1}
    trace = check["swap_trace"]
    assert trace["increased"] == ["x1"] and trace["decreased"] == ["x0", "x2"]
    assert trace["example"]["task_id"] == "x0"
    assert trace["example"]["before"] == 1 and trace["example"]["after"] == 0


def test_global_minimum_not_sum_of_conflicting_local_minima():
    s = fixture([[1, 0], [1, 0]], [[1, 0], [0, 1]])
    r = pairing_report(s, "a", "b")
    assert r["ranges"] == {"recorded": [1, 1], "global": [1, 1], "task": [0, 2]}
    assert assess_cap(r, "global", 0)["status"] == "over_limit"
    assert assess_cap(r, "task", 0)["status"] == "pairing_sensitive"
    assert assess_cap(r, "task", 0)["single_swap"] is None


def test_intermediate_global_counts_can_be_unattainable():
    s = fixture([[1, 0], [1, 0]], [[1, 0], [1, 0]])
    r = pairing_report(s, "a", "b")
    assert r["ranges"]["global"] == [0, 2]
    assert assess_cap(r, "global", 1)["single_swap"] == {"columns": [0, 1], "losses": 2}


def test_global_bound_certificates_against_all_assignments_on_small_matrices():
    rng = Random(8191)
    for n in range(1, 8):
        for k in range(15):
            cost = [[rng.randrange(-3, 8) if k else 0 for _ in range(n)] for _ in range(n)]
            values = [sum(cost[i][j] for i, j in enumerate(p)) for p in permutations(range(n))]
            for maximize, best in ((False, min(values)), (True, max(values))):
                w = _assignment(cost, maximize=maximize)
                assert w["losses"] == best
                verify_assignment(cost, w, maximize=maximize)
    for flat in product((0, 1), repeat=9):
        cost = [flat[i:i+3] for i in range(0, 9, 3)]
        values = [sum(cost[i][j] for i, j in enumerate(p)) for p in permutations(range(3))]
        assert _assignment(cost)["losses"] == min(values)
        assert _assignment(cost, maximize=True)["losses"] == max(values)


def test_every_binary_row_up_to_four_trials_and_each_cap():
    for n in range(1, 5):
        orders = list(permutations(range(n)))
        for xy in product((0, 1), repeat=2*n):
            a, b = xy[:n], xy[n:]
            r = pairing_report(fixture([a], [b]), "a", "b")
            observed = [sum(a[i] > b[j] for i, j in enumerate(p)) for p in orders]
            assert r["ranges"]["global"] == r["ranges"]["task"] == [min(observed), max(observed)]
            assert r["recorded_losses"] == observed[0]
            assert r["recorded_gains"] - r["recorded_losses"] == sum(b) - sum(a)
            for k in range(n+1):
                states = {x <= k for x in observed}
                expected = "pairing_sensitive" if len(states) > 1 else "within_limit" if True in states else "over_limit"
                assert assess_cap(r, "global", k)["status"] == expected


def test_global_permutation_shifts_and_net_are_symmetric_under_pair_reversal():
    s = read_archive(RETAIL)
    f = pairing_report(s, BASELINE, CANDIDATE)
    b = pairing_report(s, CANDIDATE, BASELINE)
    assert f["net"] == -b["net"] == 21
    for key in SCOPES:
        assert b["ranges"][key] == [x + 21 for x in f["ranges"][key]]
    assert f["recorded_losses"] == b["recorded_gains"] == 49
    assert f["recorded_gains"] == b["recorded_losses"] == 70


def test_ordering_ambiguity_goes_away_at_one_repeat_and_range_limit_is_supported():
    r = pairing_report(fixture([[1]], [[0]]), "a", "b")
    assert all(r["ranges"][k] == [1, 1] for k in SCOPES)
    # No factorial enumeration, no assumption of a 4-column file.
    x = [0, 1] * 128
    q = pairing_report(fixture([x], [x]), "a", "b")
    assert q["ranges"]["global"] == [0, 128]
    assert q["ranges"]["task"] == [0, 128]


def test_even_feasible_permutation_does_not_prove_optimality():
    cost = [[0, 1], [1, 0]]
    bad = {"losses": 2, "permutation": [1, 0], "row_dual": [1, 1], "column_dual": [0, 0]}
    with pytest.raises(ContractError, match="dual"):
        verify_assignment(cost, bad)
    verify_assignment(cost, bad, maximize=True)
    for field, replacement in (("losses", True), ("permutation", [1, 1]), ("column_dual", [1, 0]),
                               ("permutation", [True, 0]), ("row_dual", [1, 1.0])):
        with pytest.raises(ContractError):
            verify_assignment(cost, {**bad, field: replacement}, maximize=True)


def test_malformed_grid_rejected_before_analyzing():
    s = fixture([[1, 0]], [[1, 0]])
    for left, right in (("a", "a"), ("x", "b"), ("a", [])):
        with pytest.raises(ContractError):
            pairing_report(s, left, right)
    r = pairing_report(s, "a", "b")
    for cap in (-1, 3, True, "0", None, .5):
        with pytest.raises(ContractError):
            assess_cap(r, "recorded", cap)
    with pytest.raises(ContractError):
        assess_cap(r, "select_best", 1)
    s["runs"][1]["protocol_sha256"] = "e" * 64
    with pytest.raises(ContractError, match="protocol"):
        pairing_report(s, "a", "b")
    s["runs"][1]["protocol_sha256"] = "c" * 64
    s["runs"][0]["rows"][0]["trials"].pop()
    with pytest.raises(ContractError, match="Incomplete"):
        pairing_report(s, "a", "b")


def test_retail_registered_stress_counts_and_known_flip():
    r = pairing_report(read_archive(RETAIL), BASELINE, CANDIDATE)
    assert (r["baseline_passes"], r["candidate_passes"], r["variable_tasks"]) == (338, 359, 21)
    assert r["ranges"] == {"recorded": [49, 49], "global": [46, 56], "task": [39, 61]}
    assert assess_cap(r, "global", 50)["single_swap"] == {"columns": [2, 3], "losses": 52}
    trace = assess_cap(r, "global", 50)["swap_trace"]
    assert trace["increased"] == ["15", "36", "56", "80", "107", "111"]
    assert trace["decreased"] == ["41", "62", "79"]
    assert trace["example"] == {"task_id": "80", "baseline": [False, True], "candidate": [False, True],
                                "baseline_indices": [379, 442], "candidate_indices": [309, 423],
                                "before": 0, "after": 1}
    assert assess_cap(r, "global", 56)["status"] == "within_limit"
    assert assess_cap(r, "global", 45)["status"] == "over_limit"
    assert assess_cap(r, "global", 46)["status"] == "pairing_sensitive"
    assert assess_cap(r, "task", 60)["status"] == "pairing_sensitive"
    assert assess_cap(r, "task", 61)["status"] == "within_limit"
    assert all(assess_cap(r, k, 50)["release_decision"] is False for k in SCOPES)


def test_retail_task_level_control_and_two_irreducible_failures():
    r = pairing_report(read_archive(RETAIL), BASELINE, CANDIDATE)
    delta = [sum(t["candidate"]) - sum(t["baseline"]) for t in r["rows"]]
    assert (sum(d > 0 for d in delta), delta.count(0), sum(d < 0 for d in delta)) == (32, 59, 23)
    assert sum(-d for d in delta if d < 0) == r["ranges"]["task"][0] == 39
    assert sum(t["recorded"] > 0 for t in r["rows"]) == 31
    fixed = {t["id"]: t for t in r["rows"] if t["min"] == t["max"] == r["repeats"]}
    assert set(fixed) == {"33", "49"}
    assert fixed["33"]["baseline_indices"] == [92, 180, 288, 389]
    assert fixed["33"]["candidate_indices"] == [32, 144, 262, 373]
    example = next(t for t in r["rows"] if t["id"] == "80")
    assert example["baseline"] == example["candidate"] == [True, True, False, True]
    assert example["baseline_indices"] == [87, 235, 379, 442]
    assert example["candidate_indices"] == [80, 192, 309, 423]


def test_cli_preserves_outputs_and_distinguishes_bad_inputs(tmp_path, capsys):
    p = ["pairing", "archive", str(RETAIL), "--baseline", BASELINE, "--candidate", CANDIDATE]
    args = [*p, "--match", "global", "--cap", "50"]
    out, page = tmp_path / "report.json", tmp_path / "report.html"
    assert main([*args, "--output", str(out), "--html", str(page)]) == 2
    assert "交换候选第 3、4 列" in capsys.readouterr().out
    assert read_json(out)["report"]["pairs"] == 456
    assert "退化次数与重复编号" in page.read_text()
    assert main([*args, "--output", str(out)]) == 3
    assert main([*args, "--output", str(RETAIL)]) == 3
    conflict = tmp_path / "conflict.json"
    assert main([*args, "--output", str(conflict), "--html", str(conflict / "nested.html")]) == 3
    assert not conflict.exists()
    assert main([*p, "--match", "recorded", "--cap", "49"]) == 0
    assert main([*p, "--match", "global", "--cap", "45"]) == 1
    assert main([*p, "--match", "assume", "--cap", "50"]) == 3
    assert main([*p, "--match", "global"]) == 3
    assert main([*p, "--match", "global", "--cap", "0.5"]) == 3
    altered = tmp_path / "edited.json"
    altered.write_bytes(RETAIL.read_bytes() + b" ")
    assert main([*args[:2], str(altered), *args[3:]]) == 3


def test_user_ids_are_inert_text_in_standalone_visualization():
    s = fixture([[1]], [[0]])
    for r in s["runs"]:
        r["rows"][0]["id"] = "</script><strong>sample</strong>"
    page = render_html([pairing_report(s, "a", "b")], match="task", cap=1)
    assert "</script><strong>" not in page
    assert "\\u003c/script>" in page
    assert "__PAIRING_DATA__" not in page
    assert "innerHTML" not in page and "fetch(" not in page


def test_historical_seed_columns_are_keyed_by_trial_and_bound_to_file(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from verify_pairing import seed_columns

    rows = [dict(trial=i, seed=v) for i, v in enumerate((626729, 373753, 361454, 1567))]
    p = tmp_path / "seed-fixture.json"

    def write(records):
        raw = json.dumps({"simulations": records}).encode()
        p.write_bytes(raw)
        return [{"domain": "fixture", "file": p.name, "sha256": sha256(raw).hexdigest()}]

    source = write(rows[::-1])
    result = seed_columns(tmp_path, source)
    assert result["simulations"] == 4 and not result["model_sampling_seed_verified"]
    short = write(rows[1:])
    with pytest.raises(ContractError, match="Changed original"):
        seed_columns(tmp_path, source)
    with pytest.raises(ContractError, match="Incomplete"):
        seed_columns(tmp_path, short)
    rows[1]["seed"] = rows[0]["seed"]
    with pytest.raises(ContractError, match="Unexpected registered"):
        seed_columns(tmp_path, write(rows))
