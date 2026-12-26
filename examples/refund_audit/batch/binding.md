# Would the reader follow a changed claim?

This separate stress test was designed **after** seeing the main, context, scanner and task-level results. It was prompted by a source audit. Many booking IDs and prices recur across replies. A reader could score well by always assigning familiar amounts to familiar bookings. The earlier [ledger swap](swaps.md) checks only the comparison code with unchanged model outputs.

## Fixed intervention

Use all 80 replies with a shared reading for every item. Confirm every item agrees with the original ledger before including this fixed set. In order of original writes, take the first pair with unequal stated prices, just as in the ledger swap. Exchange **all exact occurrences of those two booking IDs in the reply**, simultaneously, using alphanumeric boundaries. Check every listed ID occurs, each substitution is reversed by applying it twice, and all USD literals and the requested ID list are unchanged. The original text, receipts, leaderboard, and earlier results remain untouched. Keep the modified sentence on the local machine.

The target is defined mechanically by the renaming. The two item amounts exchange places. The total and other item targets do not move. Do not claim a natural error, independent new labels, or a semantically valid full dialogue. Other details such as destinations can be inconsistent with the earlier turns. The reader sees neither the earlier turns nor the ledger.

Run both original-order systems P and K on the modified replies, with the same Qwen, generation settings, strict formatting and evidence filters. Reject any input collision with a previous request. Charge all new calls. Use original predictions for the clean comparison. No parser repair, alternate prompts or selection by post-change performance.

## Predefined counts

- Compare exact whole item lists before and after the edit. Report both-correct and both-format-valid subsets, along with gains, losses and total rejected formats.
- Among the originally exact groups, separate completely correct new lists, unchanged lists (still giving original amounts), and other failures. A constant booking-to-amount mapping would keep the old pair in all 80.
- Across all groups report both edited items correct, edits to unaffected item fields, and changed aggregate readings. Neither abstentions nor missing groups count as exact.
- Compare to the unedited ledger. Count clean groups with no prior item alert and **exactly** the edited pair flagged after the change. This count can exceed full-list accuracy if unaffected items were not read. Report the input/output tokens separately from the original 639 calls and any repeat checks.
- Recompute duplicate counts on the 19 source files using the original booking IDs only during local reconstruction. Publish aggregate counts and opaque request digests, never identifiers or free text.

The code and this plan are hashed before fresh inference. This local record is a reproducibility aid, not externally witnessed preregistration.
