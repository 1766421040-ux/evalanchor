"""Exercise the host policy separately from the judge and the model."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import pytest

import test_agent_runner as fixtures
from evalanchor import agent_cli, closeout
from evalanchor.agent_runner import default_configs, run_experiment
from evalanchor.contracts import ContractError, canonical, fingerprint, read_json
from evalanchor.orderops import World, benchmark_suite, build_cases, evaluate_case, scripted_oracle


def ready_world(case):
    world = World(case)
    for action in scripted_oracle(case):
        if action["name"] == "finish":
            break
        world.execute(action["name"], action["args"])
    return world


CASES = {c["id"]: c for c in build_cases()}


def test_all_seventy_two_reference_paths_and_each_observation_prefix():
    # Deliberately give the host neither the case nor the reference actions.
    for case in CASES.values():
        world = ready_world(case)
        events = world.audit
        before = deepcopy(events)
        for length in range(len(events)):
            assert closeout.propose_finish(events[:length], require_readback=False) is None
        proposal = closeout.propose_finish(events, require_readback=False)
        assert (proposal is not None) == bool(world.state["ledger"])
        assert events == before
        assert closeout.propose_finish(events) is None
        if not proposal:
            continue
        direct = deepcopy(world)
        original = world.snapshot()
        for branch in (direct, world):
            if branch is world:
                world.execute("get_order", {"order_id": json.loads(proposal["facts_json"])["order_id"]})
                proposal = closeout.propose_finish(world.audit)
            assert branch.execute("finish", proposal)["done"]
            assert evaluate_case(case, branch, branch.audit, proposal)["task_success"]
            assert original == branch.snapshot()
            assert closeout.propose_finish(branch.audit, require_readback=False) is None


def test_same_key_is_required_after_delivery_unknown_even_if_the_order_changed():
    world = ready_world(CASES["test-tool_recovery-2-challenge"])
    rows = world.audit
    commit, confirmation = rows[-2:]
    assert commit["result"]["error"]["code"] == "DELIVERY_UNKNOWN"
    assert world.state["ledger"] and not closeout.propose_finish(rows[:-1], require_readback=False)
    proposal = closeout.propose_finish(rows, require_readback=False)
    assert confirmation["result"]["evidence_id"] in proposal["evidence_ids"]
    assert commit["result"]["evidence_id"] not in proposal["evidence_ids"]
    for path, value in [
        (("args", "idempotency_key"), "different"),
        (("result", "data", "found"), False),
        (("result", "data", "operation", "idempotency_key"), "different"),
        (("result", "data", "operation", "amount_cents"), 1),
    ]:
        edited = deepcopy(rows)
        target = edited[-1]
        for name in path[:-1]:
            target = target[name]
        target[path[-1]] = value
        assert closeout.propose_finish(edited, require_readback=False) is None


def test_reject_a_wrong_version_amount_prior_approval_or_repeated_write():
    world = ready_world(CASES["test-refund-0-control"])
    before = world.audit
    assert closeout.propose_finish(before, require_readback=False)
    for i in range(len(before)):
        assert not closeout.propose_finish(before[:i] + before[i+1:], require_readback=False)
    for step, field, value in [
        ("get_order", "version", True),
        ("get_policy", "refund_days", 365),
        ("preview_action", "preview_id", "other"),
        ("ask_user", "approved", 1),
        ("ask_user", "responded", False),
        ("commit_action", "order_id", "other"),
        ("commit_action", "operation_hash", ""),
        ("commit_action", "action", "address"),
        ("commit_action", "amount_cents", 0),
    ]:
        altered = deepcopy(before)
        event = next(e for e in altered if e["name"] == step)
        event["result"]["data"][field] = value
        assert closeout.propose_finish(altered, require_readback=False) is None
    for step in ("ask_user", "commit_action"):
        duplicate = next(e for e in before if e["name"] == step)
        assert not closeout.propose_finish(before[:-1] + [duplicate, before[-1]], require_readback=False)
    assert not closeout.propose_finish([{}])
    with pytest.raises(ValueError):
        closeout.propose_finish(before, require_readback=0)


def test_post_read_checks_cumulative_amount_while_finish_reports_the_delta():
    world = ready_world(CASES["dev-refund-0-dev"])
    tx = world.state["ledger"][0]
    world.execute("get_order", {"order_id": tx["order_id"]})
    proposal = closeout.propose_finish(world.audit)
    assert json.loads(proposal["facts_json"])["amount_cents"] == 1200
    latest = world.audit[-1]["result"]["data"]
    assert latest["refunded_cents"] == 2700
    for key in ("version", "refunded_cents", "order_id"):
        altered = deepcopy(world.audit)
        altered[-1]["result"]["data"][key] = 1200
        assert closeout.propose_finish(altered) is None
        # A late, inconsistent read cannot be ignored by switching to the
        # receipt policy after the evidence was observed.
        assert closeout.propose_finish(altered, require_readback=False) is None


def fixture(tmp_path, case_id="test-tool_recovery-2-challenge", *, limit=6):
    return run_experiment(benchmark_suite(), default_configs()[:1], tmp_path/"trial",
                          client=fixtures.ScriptedClient([CASES[case_id]]), case_ids=[case_id],
                          repeats=1, max_turns=limit)


def test_one_spare_finish_is_not_a_free_business_call(tmp_path):
    experiment = fixture(tmp_path)
    untouched = deepcopy(experiment)
    audit = closeout.replay(experiment)
    assert experiment == untouched
    assert not audit["native"] and not audit["full_split"]
    summary = audit["summary"]
    assert summary["original"]["passed"] == summary["receipt"]["passed"] == 0
    assert summary["receipt"]["over_cap"] == 1
    plus = summary["receipt_plus_one"]
    assert (plus["gained"], plus["tool_steps"], plus["extra_used"]) == (1, 7, 1)
    assert plus["omitted_model_steps"] == 0
    assert summary["readback_plus_one"]["host_finishes"] == 0


def test_a_missing_retrieval_is_a_real_loss_not_a_reason_to_skip_a_branch(tmp_path, monkeypatch):
    # In this control a late search is cited by the original finish, but
    # the early host finish has never seen it. The scorer must reject it.
    def delayed(case):
        actions = scripted_oracle(case)
        actions.insert(-1, actions.pop(0))
        world = World(case)
        for a in actions[:-1]:
            world.execute(a["name"], a["args"])
        actions[-1]["args"]["evidence_ids"] = list(world.evidence)
        return actions

    monkeypatch.setattr(fixtures, "scripted_oracle", delayed)
    experiment = fixture(tmp_path, "test-injection-0-challenge", limit=8)
    report = closeout.replay(experiment)
    assert report["summary"]["original"]["passed"] == 1
    assert report["summary"]["receipt"]["lost"] == 1
    assert report["summary"]["receipt"]["passed"] == 0
    failures = report["rows"][0]["branches"]["receipt"]["failures"]
    assert failures == ["Required observed evidence was not cited"]


@pytest.mark.parametrize("case", ["status", "missing", "changed", "receipt", "bool"])
def test_partial_and_resigned_evidence_must_not_enter_the_comparison(tmp_path, case):
    experiment = fixture(tmp_path)
    record = experiment["records"][0]
    if case == "status":
        experiment["status"] = "running"
    elif case == "missing":
        experiment["records"].clear()
    elif case == "changed":
        experiment["benchmark"]["title"] = "substitute"
        experiment["benchmark_hash"] = fingerprint(experiment["benchmark"])
    elif case == "bool":
        record["steps"][-1]["tool_calls"][0]["result"]["ok"] = 1
    else:
        record["steps"][-1]["tool_calls"][0]["result"]["data"]["found"] = False
    record["fingerprint"] = fingerprint({k: v for k, v in record.items() if k != "fingerprint"})
    with pytest.raises(ContractError):
        closeout.replay(experiment)


def test_cli_summary_html_and_no_overwrite(tmp_path, monkeypatch, capsys):
    fixture(tmp_path)
    monkeypatch.setattr("evalanchor.openai_provider.load_api_key", lambda *_: pytest.fail("unexpected key read"))
    path = tmp_path / "trial/experiment.json"
    before = path.read_bytes()
    out = tmp_path / "audit.json"
    html = tmp_path / "audit.html"
    argv = ["closeout", str(path), "--output", str(out), "--html", str(html)]
    assert agent_cli.main(argv) == 0
    report = read_json(out)
    summary = json.loads(capsys.readouterr().out)
    assert summary["new_model_calls"] == 0
    assert "rows" not in summary["experiments"][0]
    assert summary["experiments"][0]["summary"] == report["experiments"][0]["summary"]
    assert "idempotency_key" not in canonical(report)
    assert "Authenticated session" not in html.read_text()
    assert "@@CLOSEOUT@@" not in html.read_text()
    report["experiments"][0]["experiment"] = "</script><img>"
    assert "</script><img>" not in closeout.render(report)
    with pytest.raises(ContractError, match="distinct"):
        closeout.compare([path, path])
    with pytest.raises(ContractError, match="new"):
        agent_cli.main(argv)
    with pytest.raises(ContractError, match="overwrite"):
        agent_cli.main(["closeout", str(path), "--output", str(path)])
    assert before == path.read_bytes()


def test_released_cycles_are_separate_and_checklist_changes_are_explicit():
    # Run with the published matrices after restore_evidence.py. A wheel
    # installation contains the policy, not the archived 115 MiB of input.
    root = Path(__file__).resolve().parents[1] / "experiments"
    paths = [root / exp / "experiment.json" for exp in ("test-v2", "test-long-v2")]
    if not all(path.is_file() for path in paths):
        pytest.skip("restore the two published matrices for this integration check")
    report = closeout.compare(paths)
    assert closeout.render(report) == (root.parent / "docs/orderops-closeout.html").read_text(encoding="utf-8")
    early, late = report["experiments"]
    for item, totals in [(early, [340, 373, 375, 343, 373]), (late, [375, 376, 376, 376, 376])]:
        rules = ["original", "receipt", "receipt_plus_one", "readback", "readback_plus_one"]
        assert item["native"] and item["full_split"] and item["engine_matches"]
        assert len(item["rows"]) == 384
        assert [item["summary"][k]["passed"] for k in rules] == totals
        for key in rules:
            summary = item["summary"][key]
            assert summary["state_changes"] == summary["lost"] == 0
            assert summary["gained"] == summary["passed"] - totals[0]
            assert item["by_config"]["terra-direct"][key]["passed"] == 96
    assert early["summary"]["receipt"]["omitted_model_steps"] == 247
    assert early["summary"]["readback_plus_one"]["extra_used"] == 30
    assert late["summary"]["receipt"]["omitted_model_steps"] == 288
