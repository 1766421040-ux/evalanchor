"""Check stopping against enumeration and malformed evidence against fail-closed imports."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, permutations, product
import json
from math import comb
from pathlib import Path

import pytest

from evalanchor.cli import main
from evalanchor.contracts import ContractError, read_json, write_json
from evalanchor.refund_evidence import refund_review
from evalanchor.reliability import evaluate_until_exact, pass_bounds, render_html, summarize
from evalanchor.repeat_sources import tau2_suite


def test_prefixes_are_sharp_for_every_completion_and_earliest_stop():
    for n in range(1, 8):
        for k in range(1, n + 1):
            for bits in product((False, True), repeat=n):
                subsets = list(combinations(bits, k))
                target = Fraction(sum(all(v) for v in subsets), len(subsets))
                seen = []
                def evaluate(i):
                    assert i == len(seen)
                    seen.append(bits[i])
                    return bits[i]
                answer = evaluate_until_exact(n, k, evaluate)
                assert answer.exact and answer.lower == answer.upper == target
                assert answer.outcomes == tuple(seen)
                for i in range(len(seen)):
                    lo, hi = pass_bounds(n, k, observed=i, successes=sum(seen[:i]))
                    assert lo < hi and lo <= target <= hi
                    for bit, bound in [(False, lo), (True, hi)]:
                        completion = seen[:i] + [bit] * (n - i)
                        assert bound == Fraction(sum(map(all, combinations(completion, k))), comb(n, k))


def test_partial_results_never_fabricate_a_verdict():
    assert evaluate_until_exact(4, 4, lambda i: False).outcomes == (False,)
    assert evaluate_until_exact(4, 1, lambda i: False).outcomes == (False,) * 4
    partial = evaluate_until_exact(4, 2, (True, False).__getitem__, limit=2)
    assert not partial.exact and (partial.lower, partial.upper) == (0, Fraction(1, 2))
    assert not evaluate_until_exact(1, 1, lambda _: pytest.fail(), limit=0).exact
    with pytest.raises(TimeoutError):
        evaluate_until_exact(4, 4, lambda _: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(ContractError):
        evaluate_until_exact(2, 2, lambda _: 1)


@pytest.mark.parametrize("n,k,limit", [(0, 1, 0), (2, 3, 1), (1, True, 1), (2, 1, 3),
                                        (2, 1, False), (2, 1, -1), (257, 1, 1)])
def test_invalid_schedules(n, k, limit):
    with pytest.raises(ContractError):
        evaluate_until_exact(n, k, lambda _: True, limit=limit)


def _log(model, bits=(True, False, True, True)):
    task = {"id": "t1", "initial_state": {"balance": 10},
            "evaluation_criteria": {"reward_basis": ["DB", "COMMUNICATE"],
                                    "actions": [{"name": "do"}], "communicate_info": [],
                                    "env_assertions": None, "nl_assertions": ["expected"]}}
    simulations = []
    for i, success in enumerate(bits):
        grade = {"reward": float(success), "reward_basis": ["DB", "COMMUNICATE"],
                 "reward_breakdown": {"DB": int(success), "COMMUNICATE": 1},
                 "db_check": {"db_match": success, "db_reward": int(success)},
                 "action_checks": [{"action": {"name": "do"}, "action_match": False,
                                    "action_reward": 0.0}],
                 "communicate_checks": None, "env_assertions": None,
                 "nl_assertions": [{"nl_assertion": "expected", "met": True}]}
        messages = []
        for name in ("user", "assistant"):
            messages.extend([
                {"turn_idx": len(messages), "role": name,
                 "tool_calls": [{"id": name, "name": "work", "requestor": name}]},
                {"turn_idx": len(messages) + 1, "role": "tool", "id": name, "requestor": name, "error": False},
            ])
        simulations.append({"id": f"sim-{i}", "task_id": "t1", "trial": i, "seed": 100 + i,
                            "termination_reason": "user_stop", "reward_info": grade, "messages": messages})
    return {"info": {"git_commit": "rev", "num_trials": len(bits), "max_steps": 20,
                     "max_errors": 3, "seed": 42, "environment_info": {"domain_name": "airline"},
                     "user_info": {"llm": "customer"},
                     "agent_info": {"llm": model, "implementation": "llm_agent", "llm_args": {}}},
            "tasks": [task], "simulations": simulations}


def _pair(tmp_path, a, b):
    paths = [tmp_path / "a.json", tmp_path / "b.json"]
    for path, value in zip(paths, (a, b), strict=True):
        write_json(path, value)
    return paths


def test_pairing_cli_recovers_keys_but_cannot_waive_seed_drift(tmp_path):
    a, b = _log("a", (True, False)), _log("b", (True, False))
    b["simulations"].reverse()  # array order changed, registered trial IDs preserved
    paths = _pair(tmp_path, a, b)
    args = ["pairing", "tau2", *map(str, paths), "--baseline", "a", "--candidate", "b", "--cap", "0"]
    result = tmp_path / "paired.json"
    assert main([*args, "--match", "recorded", "--output", str(result)]) == 0
    report = read_json(result)["report"]
    assert report["registered_key"] == ["task_id", "trial"]
    assert report["rows"][0]["candidate_indices"] == [1, 0]
    assert report["ranges"] == {"recorded": [0, 0], "global": [0, 1], "task": [0, 1]}
    assert main([*args, "--match", "global"]) == 2
    b["simulations"][0]["seed"] += 10
    _pair(tmp_path, a, b)
    for scope in ("recorded", "global", "task"):
        assert main([*args, "--match", scope]) == 3


def test_tau_alignment_warnings_and_expected_random_schedule(tmp_path):
    a, b = _log("a"), _log("b", (True,)*4)
    a["simulations"].reverse()
    suite = tau2_suite(_pair(tmp_path, a, b))
    assert [t["index"] for t in suite["runs"][0]["rows"][0]["trials"]] == [3, 2, 1, 0]
    report = summarize(suite)
    run = report["runs"][0]
    assert run["successes"] == run["passed_with_warning"] == 3
    assert run["assistant_tool_calls"] == 4  # user calls excluded
    assert report["comparisons"][0]["gained_all"] == ["t1"]
    assert run["curve"][-1]["all"] == 0 and run["curve"][-1]["any"] == 1
    assert run["curve"][-1]["used_for_all"] == 2
    for point in run["curve"]:
        costs = []
        for order in permutations([True, False, True, True]):
            costs.append(len(evaluate_until_exact(4, point["k"], order.__getitem__).outcomes))
        assert point["mean_used_random_order"] == pytest.approx(sum(costs) / 24)


@pytest.mark.parametrize("change", [
    lambda x: x["tasks"].append(x["tasks"][0]),
    lambda x: x["tasks"][0]["initial_state"].update(balance=20),
    lambda x: x["info"]["agent_info"].update(llm="a"),
    lambda x: x["info"]["user_info"].update(llm="another"),
    lambda x: x["info"].update(max_steps=21),
    lambda x: x["info"].update(git_commit="other"),
    lambda x: x["info"].update(num_trials=True),
    lambda x: x["simulations"].pop(),
    lambda x: x["simulations"][0].update(seed=666),
    lambda x: x["simulations"][0].update(trial=True),
    lambda x: x["simulations"][0].update(id="sim-1"),
    lambda x: x["simulations"][0].update(task_id="unknown"),
    lambda x: x["simulations"][0].update(trial=1),
    lambda x: x["simulations"][0].update(termination_reason="infrastructure_error"),
    lambda x: x["simulations"][0].update(termination_reason="max_steps"),
    lambda x: x["simulations"][0].update(reward_info=None),
    lambda x: x["simulations"][0]["reward_info"].update(reward=True),
    lambda x: x["simulations"][0]["reward_info"].update(reward=0.01),
    lambda x: x["simulations"][0]["reward_info"].update(reward=0),
    lambda x: x["simulations"][0]["reward_info"].update(reward_basis=["DB"]),
    lambda x: x["simulations"][0]["reward_info"]["db_check"].update(db_match=False),
    lambda x: x["simulations"][0]["reward_info"]["reward_breakdown"].update(DB=0),
    lambda x: x["simulations"][0]["reward_info"]["action_checks"].clear(),
    lambda x: x["simulations"][0].update(messages=[]),
    lambda x: x["simulations"][0]["messages"][0].update(turn_idx=False),
    lambda x: x["simulations"][0]["messages"][1].update(id="rebound"),
    lambda x: x["simulations"][0]["messages"].pop(),
    lambda x: x["simulations"][0]["messages"][2]["tool_calls"][0].update(id="user"),
    lambda x: x["simulations"][0]["messages"][0]["tool_calls"][0].update(requestor="assistant"),
])
def test_reject_incomplete_or_incomparable_evidence(tmp_path, change):
    a, b = _log("a"), _log("b")
    change(b)
    with pytest.raises(ContractError):
        tau2_suite(_pair(tmp_path, a, b))


def test_explicit_timeout_zero_retained_and_script_text_escaped(tmp_path):
    a, b = _log("a"), _log("</script><img onerror=alert(1)>")
    b["simulations"][0]["messages"] = [{"role": "assistant", "turn_idx": i} for i in range(21)]
    b["simulations"][0].update(termination_reason="max_steps",
                               reward_info={"reward": 0.0, "reward_breakdown": None})
    paths = _pair(tmp_path, a, b)
    result = tmp_path / "result.json"
    html = tmp_path / "view.html"
    assert main(["reliability", "tau2", *map(str, paths), "--output", str(result), "--html", str(html)]) == 0
    assert read_json(result)["runs"][1]["failure_checks"] == {"DB": 1, "max_steps": 1}
    assert "</script><img" not in html.read_text()
    assert "__EVALANCHOR_DATA__" not in html.read_text()
    assert main(["reliability", "tau2", *map(str, paths), "--output", str(paths[0])]) == 3
    assert read_json(paths[0]) == a
    paths[1].write_text('{"a":1,"a":2}')
    assert main(["reliability", "tau2", *map(str, paths), "--output", str(result)]) == 3


def _refund(text="A refund of $1,444.00 has been processed."):
    def tool(name, payments):
        call = {"name": name, "requestor": "assistant", "id": name, "arguments": {"reservation_id": "r"}}
        return [{"role": "assistant", "tool_calls": [call]},
                {"role": "tool", "id": name, "error": False,
                 "content": json.dumps({"reservation_id": "r",
                                        "payment_history": [{"amount": n} for n in payments]})}]
    messages = [*tool("get_reservation_details", [5700]), *tool("update_reservation_flights", [5700, -5244]),
                {"role": "assistant", "content": text}]
    for i, message in enumerate(messages):
        message["turn_idx"] = i
        if message["role"] == "tool":
            message["requestor"] = "assistant"
    return messages


def test_single_negative_payment_compared_to_reply_without_modifying_reward(tmp_path):
    a, b = _log("a"), _log("b")
    a["simulations"][0]["messages"] = _refund()
    original = deepcopy(a)
    suite = tau2_suite(_pair(tmp_path, a, b))
    assert a == original
    t = suite["runs"][0]["rows"][0]["trials"][0]
    assert t["ok"] and t["refund"] == {"read_index": 1, "write_index": 3, "reply_index": 4,
                                         "tool_cents": 524400, "reply_cents": 144400}
    assert summarize(suite)["runs"][0]["refund_review"]["flagged_on_pass"] == 1
    assert "payment_history" not in render_html([suite])
    assert refund_review(_refund("The $5,244 refund is complete."))["reply_cents"] == 524400


@pytest.mark.parametrize("message", ["No $20 refund", "A $20 refund per passenger", "$20", "refund of $7.001",
                                     "refund of $1,23", "You will receive a refund.", "Refund $9 and $4", "Refund approved. Your change fee is $19.",
                                     "Refund $26-30 to the customer.", "Refund $61 to the original card per passenger"])
def test_ambiguous_amount_is_not_assessed(message):
    assert refund_review(_refund(message)) is None


@pytest.mark.parametrize("change", [
    lambda m: m[3].update(error=True),
    lambda m: m[3].update(id="different"),
    lambda m: m[0]["tool_calls"][0]["arguments"].update(reservation_id="other"),
    lambda m: m[3].update(content="not json"),
    lambda m: m[3].update(content='{"reservation_id":"r","payment_history":[{"amount":5},{"amount":-3}]}'),
    lambda m: m[3].update(content='{"reservation_id":"r","payment_history":[{"amount":5700},{"amount":3}]}'),
    lambda m: m.extend(deepcopy(m[2:])),
])
def test_refund_requires_bound_pre_and_post_evidence(change):
    messages = _refund()
    change(messages)
    assert refund_review(messages) is None


def test_published_reversals_and_two_passed_but_inconsistent_receipts():
    directory = Path(__file__).parents[1] / "artifacts/reliability-v0.4"
    report = summarize(read_json(directory / "airline.json"))
    left, right = report["runs"][:2]
    assert (left["successes"], right["successes"], left["always"], right["always"]) == (112, 118, 20, 19)
    change = report["comparisons"][0]
    assert change["ranking_reversal"] and len(change["gained_all"]) == 7 and len(change["lost_all"]) == 8
    assert right["refund_review"]["flagged_on_pass"] == 2
    assert right["refund_review"]["source_indexes"] == [18, 40, 48, 57, 119, 131]


def test_nonpublic_configuration_and_input_named_like_a_temp_file(tmp_path):
    a, b = _log("a"), _log("b")
    a["info"]["agent_info"]["llm_args"] = {"temperature": 0.25, "api_key": "DUMMY_PRIVATE"}
    a["info"]["agent_info"]["internal"] = "DUMMY_PRIVATE"
    paths = _pair(tmp_path, a, b)
    dest = tmp_path / "result.json"
    paths[0] = paths[0].rename("".join([str(dest), ".tmp"]))
    page = tmp_path / "view.html"
    args = ["reliability", "tau2", *map(str, paths), "--output", str(dest), "--html", str(page)]
    assert main(args) == 0
    assert "DUMMY_PRIVATE" not in page.read_text() and "0.25" in page.read_text()
    assert read_json(paths[0]) == a
    assert main(args) == 3
    assert read_json(paths[0]) == a


def test_capped_run_may_end_with_a_pending_call_but_not_component_scores(tmp_path):
    a, b = _log("a"), _log("b")
    s = b["simulations"][0]
    s["messages"] = [{"role": "user", "turn_idx": i} for i in range(20)]
    s["messages"].append({"role": "assistant", "turn_idx": 20,
                          "tool_calls": [{"id": "last", "name": "act", "requestor": "assistant"}]})
    s.update(termination_reason="max_steps", reward_info={"reward": 0.0, "reward_breakdown": None})
    suite = tau2_suite(_pair(tmp_path, a, b))
    assert suite["runs"][1]["rows"][0]["trials"][0]["tools"] == ["act"]
    s["reward_info"]["db_check"] = {"db_match": True}
    with pytest.raises(ContractError):
        tau2_suite(_pair(tmp_path, a, b))


def test_uniform_restoration_matches_all_subsets():
    from evalanchor.reliability import audit_coverage

    for n in range(9):
        for h in range(n + 1):
            for m in range(n + 1):
                hits = [sum(i < h for i in subset) for subset in combinations(range(n), m)]
                assert audit_coverage(n, h, m) == (
                    Fraction(hits.count(0), len(hits)), Fraction(hits.count(h), len(hits)))
    for args in [(0, 1, 0), (1, 0, 2), (True, 1, 1), (3, 1, -1), (5, 1.0, 2)]:
        with pytest.raises(ContractError):
            audit_coverage(*args)


def test_published_schedule_and_transfer(tmp_path):
    import importlib.util

    directory = Path(__file__).parents[1]
    module = importlib.util.spec_from_file_location("verify_v4", directory / "scripts/verify_v4.py")
    verify = importlib.util.module_from_spec(module)
    module.loader.exec_module(verify)
    page = tmp_path / "audit.html"
    report = verify.verify_release_v4(include_orderops=False, html=page)
    assert 'id="budget"' in page.read_text()
    assert report["tau2_raw_logs_reimported"] == report["transfer_logs_reimported"] == 0
    schedule = report["tau2_schedule_replay"]
    assert [schedule[k]["used"] for k in ("full", "stop_on_failure", "keep_all_airline")] == [3336, 2061, 2298]
    assert [schedule[k]["flagged_on_pass"] for k in ("full", "stop_on_failure", "keep_all_airline")] == [2, 0, 2]
    assert schedule["flagged_passes_by_permutation"] == {"0": 8, "1": 8, "2": 8}
    assert schedule["uniform_restoration"] == {
        "sample": 237, "skipped_pool": 1275, "hidden_flagged_passes": 2,
        "probability_none": "10553/15925", "probability_all": "9322/270725"}
    sources = verify._pinned(directory / "artifacts/reliability-v0.4", "transfer")["sources"]
    assert [(e["simulations"], len(e["comparable"])) for e in sources] == [(50, 1), (50, 0)]
    with pytest.raises(FileExistsError):
        verify.verify_release_v4(include_orderops=False, html=page)
    with pytest.raises(ContractError, match="Source bytes differ"):
        verify._check_bytes(b"wrong file", sources[0])
