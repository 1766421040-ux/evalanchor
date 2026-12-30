# Static evaluation records (schema version 1)

The single-response evaluator compares two runs only after it has recomputed their scores from the original outputs. The OrderOps multi-turn evaluator uses a [separate protocol](v2-benchmark-design.md).

## Recompute the example

Run from the repository root with Python 3.12 or later. This example reads two checked-in files and does not send requests.

```bash
PYTHONPATH=src python3 - <<'PY'
from evalanchor import analysis, contracts

baseline = contracts.read_json("artifacts/demo/baseline/run.json")
candidate = contracts.read_json("artifacts/demo/candidate/run.json")
print(contracts.audit_run(candidate)["records"])
result = analysis.compare_runs(baseline, candidate)
print(result["decision"], result["overall"]["n_groups"])
print(sorted({row["group_id"] for row in result["pairs"] if row["delta"] < 0}))
PY
```

The fixture prints the following results.

```text
128
fail 16
['conflict_authorization', 'transfer_preview']
```

Here 128 is the number of observations, including repeats. Each of the 16 scenario groups contributes the same weight. Performance fell in both groups listed above. The [demo](demo.md) shows the original arguments and answers.

## Where checks run

| Entry point in [contracts.py](../src/evalanchor/contracts.py) | Checks |
|---|---|
| `load_suite(path)` / `validate_suite(suite)` | Schema version, suite ID, unique case IDs, group, tags, role and content, scorer and expected answer. Only `messages` enter the model input. |
| `validate_run(run)` | Protocol fingerprint, record types, repeat indices and scores. A complete run has one row per `(case_id, repeat)`. Errors keep their rows and score zero. |
| `audit_run(run, suite=None)` | The given suite or the embedded `suite_definition` must match the recorded suite fingerprint. Each record must match its case, group and tags. The scorer reads the unedited `output` and must reproduce the saved score. |
| `assert_comparable(baseline, candidate)` | Both runs must pass the audit, be complete and match on suite, protocol and sample identities. Changing the model is allowed. Dropping a failed row from either side invalidates the comparison. |

To distinguish validation from scoring, try changing a successful row's score in memory to `0.0`. A value in range can pass `validate_run`, but `audit_run` will raise `ContractError` if the output still earns full credit. These checks establish consistency with the recorded data. They cannot establish who generated an answer.

[analysis.compare_runs](../src/evalanchor/analysis.py) calls `assert_comparable` before it computes a difference. Its `decision` is `pass`, `fail` or `inconclusive`. The [statistical protocol](statistics.md) explains when the sampling assumptions permit inference beyond the observed groups.

## External logs and preference labels

[Inspect and Promptfoo adapters](integrations.md) export the bound suite with a repeat count. On import they check the original sample identity, keep native results where available and rescore the output locally. Native scores and local scores may differ.

[judge.audit_judgments](../src/evalanchor/judge.py) accepts one row per `case_id` with `winner_ab`, `winner_ba` and an optional `reference`. A verdict of `A` in the second presentation selects the **original B**. The audit reverses that ordering before counting disagreements. Invalid verdicts reduce coverage. Agreement is conditional on the supplied references and does not determine task correctness.
