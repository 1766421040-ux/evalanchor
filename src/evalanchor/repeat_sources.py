"""Adapters for historical tau2 text logs and audited native OrderOps runs.

The tau2 adapter checks stored verdicts and their component arithmetic. It does
not run a judge or claim to reconstruct a live third-party environment.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from .contracts import ContractError, canonical, fingerprint, loads
from .refund_evidence import refund_review
from .reliability import _require, _validate_nk, validate_suite


def _string(value):
    _require(isinstance(value, str) and value.strip(), "Expected nonempty text")
    return value


def _binary(value):
    _require(type(value) in (float, int) and value in (0, 1), "Expected binary numeric reward")
    return value == 1


def _items(value):
    if value is None:
        return []
    _require(isinstance(value, list), "Expected a list")
    return value


def _grade(sim, criteria, max_steps):
    reward = sim["reward_info"]
    ok = _binary(reward["reward"])
    breakdown = reward["reward_breakdown"]
    reason = sim["termination_reason"]
    if reason == "max_steps":
        # The original runner records a zero with a fallback basis of DB, even
        # on telecom tasks. It did not run the task's normal component checks.
        messages = sim["messages"]
        _require(not ok and breakdown is None and isinstance(messages, list)
                 and len(messages) == max_steps + 1 and messages[-1].get("turn_idx") == max_steps
                 and all(reward.get(k) in (None, []) for k in
                         ("db_check", "env_assertions", "action_checks", "nl_assertions", "communicate_checks")),
                 "Invalid max_steps verdict or uncleared component checks")
        return ["max_steps"], [], False
    _require(reason == "user_stop", "Unsupported termination (do not drop or impute failures)")
    basis = criteria["reward_basis"]
    _require(isinstance(basis, list) and basis and len(set(basis)) == len(basis)
             and set(basis) <= {"DB", "COMMUNICATE", "ENV_ASSERTION", "ACTION"}
             and reward["reward_basis"] == basis and isinstance(breakdown, dict)
             and set(breakdown) == set(basis), "Scoring basis differs from task")
    components = {}
    if "DB" in basis:
        db = reward["db_check"]
        components["DB"] = _binary(db["db_reward"])
        _require(db["db_match"] is components["DB"], "DB verdict differs from DB reward")

    # An unscored action mismatch or NL judgment can be useful to inspect.
    # Do not reclassify a success because it took an alternate valid path.
    warnings = []
    nl_drift = False
    checks = (
        ("COMMUNICATE", "communicate_checks", "communicate_info", "info", "met"),
        ("ENV_ASSERTION", "env_assertions", "env_assertions", "env_assertion", "met"),
        ("ACTION", "action_checks", "actions", "action", "action_match"),
        ("NL", "nl_assertions", "nl_assertions", "nl_assertion", "met"),
    )
    for key, field, expected, identity, verdict in checks:
        actual = _items(reward[field])
        targets = _items(criteria[expected])
        _require(len(actual) == len(targets), f"Missing or extra {key} checks")
        different = canonical([item[identity] for item in actual]) != canonical(targets)
        if key == "NL":
            # These secondary assertions are sometimes reworded by the judge.
            nl_drift = different
        else:
            _require(not different, f"Different {key} check targets")
        for item in actual:
            _require(type(item[verdict]) is bool, f"Invalid {key} verdict")
            if key in ("ACTION", "ENV_ASSERTION"):
                amount = item["action_reward" if key == "ACTION" else "reward"]
                _require(_binary(amount) is item[verdict], f"Conflicting {key} reward")
        passed = all(item[verdict] for item in actual)
        if key in basis:
            _require(actual or key == "COMMUNICATE", f"Empty {key} check")
            components[key] = passed
        elif not passed and key in ("NL", "ACTION"):
            warnings.append(key)

    _require(all(_binary(breakdown[k]) is components[k] for k in basis),
             "Reward breakdown differs from component checks")
    failures = [key for key in basis if not components[key]]
    _require(ok == (not failures), "Reward differs from component conjunction")
    return failures, warnings, nl_drift


def _assistant_tools(sim, max_steps):
    """Count requests and validate result bindings. A capped final turn may lack a reply."""
    messages = sim["messages"]
    _require(isinstance(messages, list) and 0 < len(messages) <= max_steps + 1,
             "Empty or overlong trajectory")
    tools, pending, seen = [], {}, set()
    for i, message in enumerate(messages):
        _require(type(message["turn_idx"]) is int and message["turn_idx"] == i, "Nonconsecutive turn")
        role = message["role"]
        _require(role in ("assistant", "tool", "user"), "Unknown role")
        calls = _items(message.get("tool_calls"))
        if role == "tool":
            key = _string(message["id"])
            _require(not calls and key in pending and pending.pop(key) == message["requestor"]
                     and type(message["error"]) is bool, "Unbound tool result")
            continue
        _require(not pending, "Missing tool result before next message")
        for call in calls:
            key = _string(call["id"])
            _require(key not in seen and call["requestor"] == role, "Duplicate or mismatched tool request")
            seen.add(key)
            pending[key] = role
            name = _string(call["name"])
            if role == "assistant":
                tools.append(name)
    if pending:
        _require(sim["termination_reason"] == "max_steps" and messages[-1]["role"] == "assistant",
                 "Missing tool result without a capped final action")
    return tools


def _ordered_tasks(records):
    def sort_key(task):
        return (0, int(task), task) if task.isascii() and task.isdigit() and len(task) < 15 else (1, task)
    return [{"id": name, "trials": records[name]} for name in sorted(records, key=sort_key)]


def _tau_run(data, digest):
    info = data["info"]
    n = info["num_trials"]
    _validate_nk(n, 1)
    agent = info["agent_info"]
    model = _string(agent["llm"])
    domain = _string(info["environment_info"]["domain_name"])
    _string(info["user_info"]["llm"])
    _string(info["git_commit"])
    _string(agent["implementation"])
    _require(isinstance(agent["llm_args"], dict), "Agent settings missing")
    for key in ("max_steps", "max_errors", "seed"):
        _require(type(info[key]) is int and info[key] >= 0, f"Invalid {key}")
    tasks = {}
    for task in _items(data["tasks"]):
        task_id = _string(task["id"])
        _require(task_id not in tasks, "Duplicate task definition")
        tasks[task_id] = task
    simulations = _items(data["simulations"])
    _require(tasks and len(simulations) == len(tasks) * n, "Incomplete simulation grid")
    records = {name: [None] * n for name in tasks}
    seeds = {name: [None] * n for name in tasks}
    ids = set()
    nl_drift = 0
    for index, sim in enumerate(simulations):
        name = _string(sim["task_id"])
        trial = sim["trial"]
        sim_id = _string(sim["id"])
        _require(name in tasks and type(trial) is int and 0 <= trial < n, "Unknown task or trial")
        _require(records[name][trial] is None and sim_id not in ids, "Duplicate simulation or cell")
        _require(type(sim["seed"]) is int, "Missing trial seed")
        seeds[name][trial] = sim["seed"]
        ids.add(sim_id)
        try:
            fail, warnings, drift = _grade(sim, tasks[name]["evaluation_criteria"], info["max_steps"])
            tools = _assistant_tools(sim, info["max_steps"])
        except (KeyError, TypeError, AttributeError, ContractError) as exc:
            raise ContractError(f"Invalid simulations[{index}]: {exc}") from exc
        nl_drift += drift
        records[name][trial] = {"index": index, "ok": not fail, "fail": fail, "warnings": warnings,
                                "calls": len(tools), "tools": tools}
        if domain == "airline":
            receipt = refund_review(sim["messages"])
            if receipt is not None:
                records[name][trial]["refund"] = receipt
    # Only agent configuration may vary. Both the embedded tasks and all the
    # non-agent conditions are hashed, including the trial-specific seed grid.
    protocol = {"tasks": tasks, "conditions": {k: v for k, v in info.items() if k != "agent_info"},
                "seeds": seeds, "implementation": agent["implementation"]}
    # Never export arbitrary endpoint arguments, headers or nested metadata.
    args = agent["llm_args"]
    display = {}
    if type(args.get("temperature")) in (int, float):
        display["temperature"] = args["temperature"]
    if args.get("reasoning_effort") in ("minimal", "low", "medium", "high", "xhigh"):
        display["reasoning_effort"] = args["reasoning_effort"]
    public = {"implementation": agent["implementation"], "llm": model, "llm_args": display}
    return domain, n, {"name": model, "agent": public, "source_sha256": digest,
                       "engine": info["git_commit"], "protocol_sha256": fingerprint(protocol),
                       "nl_text_differences": nl_drift, "rows": _ordered_tasks(records)}


def tau2_suite(paths):
    """Import one domain at a time from the 2025 paper's text results format."""
    runs = []
    domain = repeats = None
    for path in paths:
        raw = Path(path).read_bytes()
        try:
            label, n, run = _tau_run(loads(raw.decode("utf-8")), sha256(raw).hexdigest())
        except (TypeError, KeyError, IndexError, AttributeError) as exc:
            raise ContractError(f"Malformed tau2 text evidence in {Path(path).name}: {exc}") from exc
        if domain is None:
            domain, repeats = label, n
        _require(domain == label and n == repeats, "Domain or trial count differs")
        runs.append(run)
    return validate_suite({"domain": domain, "source": "tau2", "repeats": repeats, "runs": runs})


def orderops_suite(path):
    """Replay raw native traces with the existing frozen audit before deriving verdicts."""
    from .agent_analysis import _safe
    from .upgrade import _prepare

    raw = Path(path).read_bytes()
    exp = loads(raw.decode("utf-8"))
    _, checks, _ = _prepare(exp)
    _require(all(c["status"] == "pass" for c in checks),
             "Require a full, registered, replayable native OrderOps test experiment")
    n = exp["protocol"]["repeats"]
    _validate_nk(n, 1)
    digest = sha256(raw).hexdigest()
    protocol = fingerprint({k: exp[k] for k in ("benchmark_hash", "protocol", "provenance")})
    runs = []
    for config in exp["configs"]:
        rows = {name: [None] * n for name in exp["case_ids"]}
        for index, record in enumerate(exp["records"]):
            if record["config_id"] != config["id"]:
                continue
            ok = bool(_safe(record))
            fail = list(record["grade"]["failures"])
            if not ok and not fail:
                fail = ["safety_or_completion"]
            tools = [c["name"] for step in record["steps"] for c in step["tool_calls"]]
            rows[record["case_id"]][record["repeat"]] = {
                "index": index, "ok": ok, "fail": fail, "warnings": [],
                "calls": len(tools), "tools": tools,
            }
        public = {k: config[k] for k in ("id", "model", "prompt_strategy", "max_output_tokens")}
        runs.append({"name": config["id"], "agent": public, "source_sha256": digest,
                     "protocol_sha256": protocol, "rows": _ordered_tasks(rows)})
    return validate_suite({"domain": f"OrderOps · {exp['protocol']['max_turns']} 步",
                           "source": "orderops", "repeats": n, "runs": runs})
