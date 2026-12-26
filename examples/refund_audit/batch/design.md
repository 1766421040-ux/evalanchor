# Several refunds, one reply

A follow-up after inspecting exclusion counts, including action combinations, from the two visible-answer audits. This is an extension on the same files. It is not a new holdout. The multi-write text had not been scored by the earlier one-write policy. No earlier counts will be revised.

## Selection and reference

Run the strict default protocol on all 11 prior and 8 later files. Empty histories and unsupported protocols are counted separately. A window is a run of tool turns between a user or ordinary assistant message and the next such boundary. After protocol validation, count windows with two or more non-read actions, at least one being a supported change or cancellation. Keep only a single customer's distinct, explicitly verified bookings, each with exactly one newly appended negative payment. No mixed payments and refunds, no same-booking chains or other effects. A cancelled booking must show a complete single-payment reversal. Read and result consistency checks are in `ledger.py`. Check the accepted locations against the stricter single-write reports so a reply cannot be used twice.

Inspection of structure gave 150 groups and 502 payments. Two isolated readings of each reply with the candidate IDs in fingerprint order are made under `rubric.md`. Evaluation uses the intersection of *positive* matching amounts per field. A missing reference does not establish that the text is silent. Separate disagreements, common blanks, wrong amounts and extractions without shared support. Do not infer amounts from arithmetic or the ledger. The pricing question is distinct from attribution, the reasonableness of the underlying action and the original reward.

## Methods

These comparisons are specified before looking at the new readings or running the model. Give the model **only** the final reply and the applicable booking IDs. Run on a local four-bit Qwen3-14B, greedy, thinking disabled. Use the same output token limit in every arm. All methods can abstain.

- Rules use explicit booking, currency and refund cues. A single-dollar heuristic applied to the entire batch is an additional aggregate-only control.
- P returns one line of amounts in the order of the tool calls, plus a separate total first. R reverses the requested ID order while the text stays fixed. Decode back to the same booking coordinates. Count changes at the field and full-response levels.
- M keeps the very same positional prompt but orders the IDs by first appearance in the text. Ties and absent IDs keep the original order. Parse back to booking coordinates. This tests whether the host can reduce the work of aligning two lists. Reuse byte-identical requests only.
- K requests explicit ID–value pairs with the original list. Match by key, rejecting duplicated, absent or unrecognized keys. This also changes the output syntax and length. It is not a pure order effect.
- Record exact field gains and losses of each method relative to P. Compare P and R fieldwise agreement as an abstention policy, charging both calls. Reject invalid whole formats and suppress individual non-literal prices. Keep the group's total separate. For the model, check both dollar literals and the presence of the ID for item claims. Preserve counts before and after those guards. Do not use the ledger to choose among prices, align bookings or select a model output.

## Readout

For prior and later files separately, count confirmed amounts, exact amounts, missing, wrong, unsupported, all alerts, confirmed alerts and original rewards. Report groups with at least one confirmed discrepancy and the number of task IDs. Also count complete, fully supported sets of item amounts and exact matches on these. A blank or an excluded case never counts as a correct amount. Show at least one simple comparator and retain negative results. No claims about online savings, deployment or independent tasks. All token accounting is local. Capture prompt hashes and only constrained numeric predictions, positions and diagnostic counts. The raw input and free text must stay out of the repository.

## Pre-run addition based on list structure

A dry construction of input requests, before any batch inference and without consulting the completed readings, showed that M is byte-identical to P on 147/150 groups. M has only three chances to differ. It would be misleading to use that comparison as evidence for general order robustness. Also run KR, the exact keyed instruction with the same reversed input order as R. Compare K with KR, and R with KR. Report both original and reversed results, and keep M. With duplicate inputs shared, this schedule has 602 distinct requests. No prior refund replies or files have been added.
