# When two real tool lists disagree

This is a **supplement**. The original design, arms, model run and readers stay unchanged. At the time of choosing the contrasts we had inspected the input structure, both reference files and the rule baseline. Main inference was running. The new arms use the existing reply text and the same verified group boundaries.

## Inputs

A list from the booking queries need not be in the same order as a list from the refund operations. Sort by the recorded message index of the matched pre-action lookup **result**, not by when the query began. In 58 of 150 groups this differs from the write-call order. In 46 of these it gives the reversed list, in another 12 neither list. The order of the write responses matches the order of the writes here. The new inputs are a constructed choice of context from those logs, not a claim about how any logged model assembled a prompt.

- Q uses the lookup order in the original positional prompt. QK uses the same order in the keyed prompt.
- C uses the positional prompt and a fixed host-side order. Sort explicitly mentioned IDs by the position of their first exact mention, then sort the other IDs by their exact ASCII spelling. The reply, the unordered set of requested IDs and their original spelling must be fixed. Map values back by ID before comparing. In M the order of absent IDs could depend on the caller.
- Use the existing guards and defaults unchanged. Match a request by its entire input digest. Of 450 requests across these three additional arms, 413 already occur in the 602-request main run. Generate the 37 new requests once. Keep generation separate from scoring. No reference, ledger amount or other model output can select a different method.

## Diagnostics

Check the normalization function on all 36,148 permutations of the 150 ID lists. This counts CPU transformations, not model calls. Equal requests imply equal mapped values when the output itself is held fixed. This is a property of the input and decoding procedure. It does not imply that the model understood the reply, or that re-running a backend is deterministic.

Compare Q to P, QK to K, Q to QK, Q to C, and C to M on all fields after mapping back. Show totals and bookings separately. Include per-period counts and a slice confined to the 58 groups with different lookup and write orders (68 supported individual amounts). Account for input and output tokens, missing fields, unsupported guesses, format failures and whole-group performance. Retain negative results. Task 18 has 170 of the 277 supported amounts and its lookup order always agrees with the write list. The sensitivity script separately drops one task number at a time. No new independent examples are introduced.
