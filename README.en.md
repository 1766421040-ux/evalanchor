# EvalAnchor

[简体中文](README.md) · [![Verify evidence and software](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml/badge.svg)](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml)

**Demos in Chinese** · [Swap two trials](https://1766421040-ux.github.io/1766421040-ux/replay/evalanchor.html) · [Trace a CNY 14 refund](https://1766421040-ux.github.io/1766421040-ux/replay/evalanchor-closeout.html) · [All 24 orders](https://1766421040-ux.github.io/1766421040-ux/?lang=en#pairing) · [All projects](https://1766421040-ux.github.io/1766421040-ux/?lang=en#projects)

EvalAnchor helps you audit a customer support agent using recorded tool calls. Which tasks stopped working after a model change? Why did a run fail when the refund had already posted? Start with the scores for two configurations, then check a specific trial against tool receipts, the agent's reply and the grading rules.

The [offline pairing viewer](https://raw.githubusercontent.com/1766421040-ux/evalanchor/main/docs/repeat-pairing.html) contains nine archived comparisons. Save the file as `repeat-pairing.html` and open it in a browser.

![Retail comparison showing 49 losses with the recorded trial IDs and 52 after switching candidate columns 3 and 4](docs/preview.png)

## Which regressions did a net gain of 21 passes hide?

The [archived τ²-bench results](docs/reliability.md) contain four runs per configuration on each of 114 retail tasks. The GPT-4.1 configuration passed 338/456 runs and the Claude 3.7 Sonnet configuration passed 359/456. Matching by task and trial ID shows **70 gains and 49 losses**. Each loss is a trial the baseline passed and the candidate failed. These losses span 31 tasks.

Start with tasks 33 and 49. Both went from four successes to four failures under every possible matching. Now select “交换第 3、4 列” to swap the candidate's last two columns and inspect task 80. Both configurations originally followed the sequence `pass → pass → fail → pass`. The swap produces one gain and one loss without changing either pass count.

| Matching assumption | Minimum and maximum losses |
|---|---:|
| Preserve recorded IDs | 49 |
| One unknown column order shared by all tasks | 46 to 56 |
| An independent column order for each task | 39 to 61 |

The original files use the same simulation seed for each corresponding column, so **49** is the observed count. The other rows ask what could be inferred if those correspondences were lost. EvalAnchor counts the losses for every pair of columns, solves a linear assignment problem and returns a permutation attaining each endpoint. Some integers between the endpoints are unattainable. [Derivation and worked example](docs/repeat-pairing.md) · [Solver and certificates](src/evalanchor/pairing.py) · [Independent enumeration](scripts/verify_pairing.py)

### Reproduce the comparison

Use Python 3.12 or 3.13 on macOS or Linux. After cloning, the historical checks below run offline with the standard library and no model credentials. Choose fresh filenames when exporting reports.

```bash
git clone https://github.com/1766421040-ux/evalanchor.git
cd evalanchor
python3 scripts/verify_pairing.py
```

The last command checks all nine public comparisons. The next command writes the retail trial indices and matching evidence to `runs/retail.json`.

```bash
PYTHONPATH=src python3 -m evalanchor pairing archive \
  artifacts/reliability-v0.4/retail.json \
  --baseline gpt-4.1-2025-04-14 --candidate claude-3-7-sonnet-20250219 \
  --match recorded --cap 50 --output runs/retail.json
```

The example cap of 50 was chosen after inspecting the results. The recorded count meets the cap, so the command exits with code 0. Change `recorded` to `global` and choose a new output file. Swapping two columns raises the count to 52, so the cap depends on the matching and the command exits with code 2. This check covers only the loss cap. The upgrade policy also considers costs, violations and performance by task family.

## Replay a failed order in OrderOps

OrderOps is a simulated order system. It replays tool calls from the initial state and checks transactions, cited evidence and the final action. The archive contains 896 model trajectories across development and test runs. Restore the evidence and generate a timeline.

```bash
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 -m evalanchor arena closeout \
  experiments/test-v2/experiment.json experiments/test-long-v2/experiment.json \
  --html runs/closeout.html
```

Open [the refund timeline](https://1766421040-ux.github.io/1766421040-ux/replay/evalanchor-closeout.html) or the generated `runs/closeout.html`. A simulated CNY 14 refund was submitted at step 6, but the tool returned an uncertain delivery status. At step 7 the agent used the original idempotency key to confirm the transaction. Reading the order again at step 8 left no room for `finish`. Select “写入后再查订单” to require a readback, then “允许额外一次本地 finish” to allow one extra local action.

| How the eight-step runs end | Passes | Total tool calls |
|---|---:|---:|
| Original trajectories | 340 / 384 | 2,045 |
| Finish after reading the order back | 343 / 384 | 2,044 |
| Allow an extra local finish after readback | 373 / 384 | 2,074 |
| Finish as soon as a receipt is available | 373 / 384 | 1,980 |

The last two strategies both add 33 passes. Keeping readback requires an extra action on 30 trajectories. Finishing on the receipt skips some checks and can fail if the user asked for something else too. In a separate 12-step experiment, automated completion added only one pass. The replay is retrospective. Original scores and costs stay unchanged.

[Download the offline viewer](docs/orderops-closeout.html?raw=1) · [Timeline screenshot](docs/figures/orderops-closeout.png) · [Decision logic](src/evalanchor/closeout.py) · [Full comparison](docs/orderops-closeout.md) · [Early-finish counterexample](tests/test_closeout.py)

### Evaluate an upgrade policy

```bash
PYTHONPATH=src python3 -m evalanchor arena assess \
  experiments/test-v2/experiment.json \
  --baseline luna-direct --candidate terra-direct \
  --output runs/upgrade.json --markdown runs/upgrade.md
```

The candidate completed three more of the 96 trials at about 8.55 times the estimated cost. The [default policy](docs/upgrade-decisions.md) caps cost at twice the baseline. The command writes both reports and exits with code 1. To inspect requests, tool responses and costs, run `PYTHONPATH=src python3 -m evalanchor arena serve --workspace experiments --port 8780` and open the [local workbench](http://127.0.0.1:8780). Review notes go into a separate local database.

## Did the agent report the correct refund?

```bash
python3 scripts/verify_v4.py --html runs/repeat.html
PYTHONPATH=src python3 -m evalanchor.refund_review --demo
```

Open `runs/repeat.html` and select “查看 6 条金额差异” in the airline section. Two runs earned full credit even though the tool recorded USD 414 each and the replies reported USD 61 and USD 207. This narrow check covers only 64 of 600 airline runs. Across all nine logs, stopping after the first failure per task and configuration would skip 1,275 of 3,336 runs. For all 834 task–configuration pairs, the answer to “Did all four trials pass?” would stay the same. Both full-credit discrepancies would go unseen.

The second command compares “USD 30 in total” with “USD 30 each” for two bookings. The [per-booking audit](examples/refund_audit/links/README.md) keeps each amount and its supporting text span before comparing it with the receipt. In six later simulation logs, 67 of 284 possible swaps of unequal amounts would be invisible even with reference readings of the replies. [How many bookings need independent evidence?](examples/refund_audit/links/visibility.md)

[Scan airline logs](examples/refund_audit/scan.md) · [Check later submissions](examples/refund_audit/transfer/README.md) · [Match amounts to bookings](examples/refund_audit/batch/README.md) · [Scoring protocol](examples/refund_audit/links/protocol.md)

## Can three questions resolve a scheduling decision?

Each question asks whether a machine is down during an interval. A schedule can be submitted once it works for every remaining maintenance calendar. If every calendar misses the deadline even when solved separately, the job needs a new deadline. Otherwise the planner asks another question or leaves the case unresolved when it runs out of queries.

On 912 simulated paths built from 16 public job shops, a strategy that split the remaining calendars as evenly as possible resolved 673 paths. With the same interval queries, planning around deadlines and the remaining question budget resolved 830 paths. Of those, 384 were ready for submission and 446 needed a new deadline. The second strategy resolved 162 previously unresolved paths and lost 5. The paths reuse the same job shops.

[Interactive planner](examples/jobshop/questions/demo.html?raw=1) · [Method and regressions](examples/jobshop/questions/README.md) · [Calendar changes at submission](examples/jobshop/README.md) · [Maintenance notices](examples/jobshop/notices/transfer/README.md)

## Run and verify

After restoring the evidence, `python3 scripts/verify_release.py` checks historical scores, upgrade decisions and [all 21 pairing comparisons](artifacts/repeat-pairing/summary.json). The results describe these simulated tasks and recorded configurations. Estimating production performance requires a separate evaluation.

- [Setup, tests and new experiments](docs/running.md) · [Recovery and packaging](docs/reproducibility.md) · [Architecture](docs/architecture.md) · [Changelog](CHANGELOG.md)
- [OrderOps data card](docs/orderops-data-card.md) · [Frozen protocol](docs/v2-experiment-design.md) · [Results and costs](docs/orderops-results.md) · [Troubleshooting](docs/interview-guide.md)
- [Inspect and Promptfoo integrations](docs/integrations.md) · [Legacy static evaluation](docs/v1-overview.md) · [MIT license](LICENSE) · [Third-party data and licenses](THIRD_PARTY_NOTICES.md)
