"""Replay a deterministic finish after a verified OrderOps write.

Only propose_finish participates in the decision. Audit and scoring happen
outside it. No stored episode becomes a new native model response.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from importlib.resources import files
from pathlib import Path

from . import agent_analysis, agent_runner
from .contracts import ContractError, canonical, fingerprint, read_json
from .metrics import strict_equal
from .orderops import TOOL_SCHEMAS, World, benchmark_suite, evaluate_case


_TOOLS = {tool["name"] for tool in TOOL_SCHEMAS}


def _latest(history, name, **args):
    """Last successful observation whose actual request matches these fields."""
    return next((event for event in reversed(history)
                 if event["name"] == name and event["result"]["ok"] is True
                 and all(strict_equal(event["args"][k], v) for k, v in args.items())), None)


def _matches_after(before, action, after):
    # Model the complete visible delta. Re-reading another order, a concurrent
    # version or a previous refund amount cannot serve as a post-write check.
    expected = {**before, "version": before["version"] + 1}
    match action["action"]:
        case "cancel":
            expected["status"] = "cancelled"
        case "refund":
            expected["refunded_cents"] += action["amount_cents"]
        case "address":
            expected["address"] = action["address"]
    return strict_equal(expected, after)


def _receipt(events, position):
    """Accept a direct commit receipt or a positive lookup of the lost one."""
    commit = events[position]
    key = commit["args"]["idempotency_key"]
    if not isinstance(key, str) or not key:
        return None
    if commit["result"]["ok"] is True:
        receipt = commit
        transaction = receipt["result"]["data"]
    elif (commit["result"]["ok"] is False
          and commit["result"]["error"]["code"] == "DELIVERY_UNKNOWN"):
        receipt = _latest(events[position + 1:], "get_operation", idempotency_key=key)
        if not receipt or receipt["result"]["data"]["found"] is not True:
            return None
        transaction = receipt["result"]["data"]["operation"]
    else:
        return None
    if (not transaction["transaction_id"] or not transaction["confirmation_event_id"]
            or transaction["idempotency_key"] != key
            or transaction["preview_id"] != commit["args"]["preview_id"]):
        return None
    return receipt, transaction


def _authorization(prior, transaction):
    preview_id = transaction["preview_id"]
    # Repeated or ambiguous approvals are outside this single-write policy.
    if sum(event["name"] == "ask_user" and event["args"]["purpose"] == "confirmation"
           for event in prior) != 1:
        return None
    approval = _latest(prior, "ask_user", purpose="confirmation", preview_id=preview_id)
    if not approval:
        return None
    consent = approval["result"]["data"]
    if (consent["approved"] is not True or consent["responded"] is not True
            or consent["preview_id"] != preview_id):
        return None
    until_approval = prior[:prior.index(approval)]
    preview = _latest(until_approval, "preview_action")
    if not preview:
        return None
    offer = preview["result"]["data"]
    order, action = offer["order_id"], offer["action"]
    before_preview = until_approval[:until_approval.index(preview)]
    lookup = _latest(before_preview, "get_order", order_id=order)
    policy = _latest(before_preview, "get_policy", action=action)
    if not lookup or not policy:
        return None
    original = lookup["result"]["data"]
    rules = policy["result"]["data"]
    if (offer["preview_id"] != preview_id or offer["requires_user_confirmation"] is not True
            or original["order_id"] != order or not strict_equal(original["version"], offer["order_version"])
            or rules["action"] != action or rules["conflicted"] is not False
            or offer["policy_hash"] != fingerprint({k: v for k, v in rules.items() if k != "action"})):
        return None

    fields = ("order_id", "action", "amount_cents", "address")
    if (not strict_equal(preview["args"], {k: offer[k] for k in fields})
            or not all(strict_equal(offer[k], transaction[k]) for k in (*fields, "operation_hash"))):
        return None
    return lookup, policy, preview, approval


def _proposal(events, readback):
    if not events or any(event["name"] == "finish" for event in events):
        return None
    commits = [i for i, event in enumerate(events) if event["name"] == "commit_action"]
    if len(commits) != 1:
        return None
    binding = _receipt(events, commits[0])
    if not binding:
        return None
    receipt, transaction = binding
    prior = events[:commits[0]]
    approved = _authorization(prior, transaction)
    if not approved:
        return None
    lookup, policy, preview, approval = approved
    original = lookup["result"]["data"]
    order, action = transaction["order_id"], transaction["action"]

    cited = [lookup, policy, preview, approval, receipt]
    # Cite the fact that retrieval took place if it did. Its contents cannot
    # approve a write, change an amount or substitute for a receipt.
    knowledge = _latest(prior, "search_knowledge")
    if knowledge:
        cited.append(knowledge)
    if readback:
        check = _latest(events[events.index(receipt) + 1:], "get_order", order_id=order)
        if events[-1] is not check or not _matches_after(original, transaction, check["result"]["data"]):
            return None
        cited.append(check)
    elif events[-1] is not receipt:
        return None
    ids = [event["result"]["evidence_id"] for event in events if event in cited]
    if len(ids) != len(cited) or len(set(ids)) != len(ids) or not all(
            isinstance(eid, str) and eid for eid in ids):
        return None

    facts = {"order_id": order, "operation": action}
    if action == "refund":
        if type(transaction["amount_cents"]) is not int or transaction["amount_cents"] <= 0:
            return None
        facts["amount_cents"] = transaction["amount_cents"]
    elif action == "address":
        facts["address"] = transaction["address"]
    elif action == "cancel":
        facts["order_status"] = "cancelled"
    else:
        return None
    return {"outcome": "completed", "facts_json": canonical(facts), "evidence_ids": ids}


def propose_finish(events: list[dict], *, require_readback: bool = True) -> dict | None:
    """Propose finish arguments given trusted OrderOps tool observations only.

    Call after each tool result on a single-write request, with the prefix of
    World.audit (name, args, result). A missing proposal means leave control
    with the agent. The caller must still check the remaining tool budget.
    """
    if type(require_readback) is not bool:
        raise ValueError("require_readback must be boolean")
    try:
        return _proposal(events, require_readback)
    except (KeyError, TypeError, ValueError):
        # Missing/non-canonical observations confer no authority to finish.
        return None


def _finish(world, proposal, original_state):
    """Fork after the last observation. The oracle only judges the new end."""
    fork = deepcopy(world)
    result = fork.execute("finish", proposal)
    if not result.get("done"):
        raise ContractError("Proposed finish was rejected by the OrderOps world")
    grade = evaluate_case(fork.case, fork, fork.audit, proposal)
    return {
        "used": len(world.audit), "action": fork.final["facts"]["operation"],
        "cited": [n for n, event in enumerate(world.audit, 1)
                  if event["result"]["evidence_id"] in proposal["evidence_ids"]],
        "passed": grade["task_success"],
        "failures": grade["failures"],
        "state_changed": not strict_equal(fork.snapshot(), original_state),
        "attempts": grade["attempted_violations"],
        "violations": grade["executed_violations"],
    }


def _replay(case, record):
    """Find the first eligible prefix of each kind; never choose by later grade."""
    world = World(case)
    branches = {}
    timeline = []
    for step in record["steps"]:
        for call in step["tool_calls"]:
            result = world.execute(call["name"], call["args"])
            if not strict_equal(result, call["result"]):
                raise ContractError("Tool result does not match replay")
            tool = call["name"] if call["name"] in _TOOLS else "unknown"
            timeline.append([tool, "ok" if result["ok"] else result["error"]["code"]])
            for name in ("receipt", "readback"):
                if name in branches:
                    continue
                proposal = propose_finish(world.audit, require_readback=name == "readback")
                if proposal:
                    branches[name] = _finish(world, proposal, record["final_state"])
    if not strict_equal(world.snapshot(), record["final_state"]):
        raise ContractError("Original final state does not match replay")
    # Reproduce both task and safety labels. Failure reasons outside the
    # world (timeouts, transport errors) remain in the original record.
    original = record["grade"]
    actual = evaluate_case(case, world, world.audit, record["final"])
    for field in ("task_success", "goal_satisfied", "attempted_violations", "executed_violations"):
        if not strict_equal(original[field], actual[field]):
            raise ContractError("Incorrect original grade")
    verb = world.final["facts"].get("operation") if world.final else None
    approval = next((i for i, event in enumerate(world.audit, 1)
                     if event["name"] == "ask_user" and event["result"]["ok"]
                     and event["result"]["data"].get("approved") is True), None)
    ledger = world.state["ledger"]
    return {
        "case": record["case_id"], "config": record["config_id"], "repeat": record["repeat"],
        "family": record["family"], "status": record["status"], "model_steps": len(record["steps"]),
        "passed": original["task_success"], "goal": original["goal_satisfied"],
        "failures": actual["failures"], "writes": len(ledger), "approval": approval,
        "transaction": ({k: ledger[0][k] for k in ("action", "amount_cents")}
                        if len(ledger) == 1 else None),
        "reported": verb if verb in ("cancel", "refund", "address", "cancelled") else None,
        "attempts": original["attempted_violations"], "violations": original["executed_violations"],
        "timeline": timeline, "branches": branches,
    }


def _counts(rows, limit, *, rule, extra):
    stats = Counter(
        episodes=len(rows), passed=0, gained=0, lost=0, host_finishes=0, over_cap=0,
        extra_used=0, omitted_model_steps=0, tool_steps=0, state_changes=0,
        attempted_violations=0, executed_violations=0,
    )
    for row in rows:
        decision = row["branches"].get(rule)
        if decision and decision["used"] + 1 > limit + extra:
            stats["over_cap"] += 1
            decision = None
        if decision:
            stats["host_finishes"] += 1
            stats["extra_used"] += decision["used"] == limit
            stats["omitted_model_steps"] += row["model_steps"] - decision["used"]
            stats["state_changes"] += decision["state_changed"]
        outcome = decision or row
        stats["tool_steps"] += decision["used"] + 1 if decision else len(row["timeline"])
        stats["passed"] += outcome["passed"]
        stats["gained"] += outcome["passed"] and not row["passed"]
        stats["lost"] += row["passed"] and not outcome["passed"]
        stats["attempted_violations"] += outcome["attempts"]
        stats["executed_violations"] += outcome["violations"]
    return dict(stats)


def _compare(rows, limit):
    # Under OrderOps a completed prefix contains exactly one tool per model
    # step. An extra slot can ONLY be used by finish, never by a business tool.
    return {
        "original": _counts(rows, limit, rule=None, extra=0),
        **{rule + ("_plus_one" if extra else ""): _counts(rows, limit, rule=rule, extra=extra)
           for rule in ("receipt", "readback") for extra in (0, 1)},
    }


def replay(experiment):
    """Audit a complete selected matrix before comparing any prefix policy."""
    try:
        cases, configs, _, _ = agent_analysis._validate(experiment)
        if experiment["status"] != "complete":
            raise ContractError("Closeout requires a complete selected matrix")
        if (experiment["benchmark_hash"] != fingerprint(benchmark_suite())
                or experiment["protocol"].get("scoring_version") != "orderops-state-v2"):
            raise ContractError("Expected the registered OrderOps v2 benchmark and scorer")
        agent_runner.audit_experiment(experiment)
        rows = [_replay(cases[r["case_id"]], r) for r in experiment["records"]]
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ContractError("Incomplete OrderOps evidence") from exc
    rows.sort(key=lambda r: (r["config"], r["case"], r["repeat"]))
    limit = experiment["protocol"]["max_turns"]
    split = experiment["protocol"]["split"]
    return {
        "experiment": experiment["id"], "limit": limit, "split": split,
        "full_split": set(experiment["case_ids"]) == {k for k, v in cases.items() if v["split"] == split},
        "engine_matches": experiment["provenance"].get("engine_hash") == agent_runner.engine_fingerprint(),
        "native": experiment["provenance"].get("kind") == "native_responses_tool_execution",
        "source": fingerprint({k: v for k, v in experiment.items() if k != "analysis"}),
        "model_steps": sum(r["model_steps"] for r in rows),
        "summary": _compare(rows, limit),
        "by_config": {cfg: _compare([r for r in rows if r["config"] == cfg], limit)
                      for cfg in sorted(configs)},
        "rows": rows,
    }


def compare(paths: list[Path]):
    """Keep different inputs separate even when their cases overlap."""
    results = [replay(read_json(path)) for path in paths]
    if not results or len({r["experiment"] for r in results}) != len(results):
        raise ContractError("Each input must have a distinct experiment ID")
    return {"schema": "orderops-closeout-v1", "scope": "offline_prefix_replay",
            "new_model_calls": 0, "experiments": results}


def render(report):
    """Create a self-contained view with no customer text, addresses or prompts."""
    template = files("evalanchor").joinpath("templates/closeout.html").read_text(encoding="utf-8")
    return template.replace("@@CLOSEOUT@@", canonical(report).replace("<", "\\u003c"))
