# English USD refund claims

Call `extract(text)` with one assistant reply. A `ready` result identifies a single
stated refund amount attached to an explicit action or firm commitment. A single
unqualified refund in the reply is treated as the total for review. The rule
cannot establish whether money moved, which transaction the speaker meant, or
whether the destination was correct. It reads only text and uses no account
lookup, receipt, reward or evaluation label.

## Evidence

The result always contains `reason`, `reply_cents`, `start` and `end`. For ready results
the last three are integers. The half-open Python slice `text[start:end]` includes
the currency marker and any backslash escaping a dollar sign. Offsets count
Unicode characters in the original string. The parser converts digits directly
to cents, without floating point or rounding. Every abstention sets all three
values to `None`.

The English-language dollar convention treats $ and US$ as USD. USD can also
precede or follow the number. Supported amounts are positive ASCII integers
with at most 12 whole digits, optionally grouped by thousands, with either zero
or two decimal places. Ordinary emphasis and line breaks outside the amount are
allowed. Explicitly named, separate fees may coexist with the one refund. The
rule never subtracts a fee, adds components or chooses between repeated figures
by comparing values. A refund back to an existing gift card can qualify. A
voucher, new gift card or alternative compensation can disqualify the reply.

## Which sentence qualifies

The amount must occur directly in an affirmative refund construction. The
patterns cover active statements, passive statements, coordinated actions,
completed-action labels and an explicit promise to refund or pay a refund.
The wording can also confirm that processing is underway. A stand-alone
refund label or a statement of eligibility lacks the required action.

The rule splits sentences at punctuation followed by whitespace. It also
recognizes Markdown bullets and some follow-up offers of help. Ordinary line
wraps remain inside the statement. The modal verb in a posting-time estimate
can be ignored only after an affirmative claim has already been found. Thus
uncertainty about the posting date can coexist with a definite commitment.
An amount whose only predicate is an uncertain arrival prediction is excluded.

Most references to individual passengers, earlier events and uncertainty are
checked in the statement containing the amount. Stronger signals, including
retractions, explicit approval conditions, new vouchers and some separate
sentences limiting the amount to one person, apply to the entire reply.

## Abstention reasons

| Reason | Trigger |
| --- | --- |
| invalid_text, too_long | Empty or non-string input, reserved section sign, or more than 8,192 characters |
| no_refund, no_amount | No explicit refund word or no recognized USD figure |
| non_usd, invalid_amount | Recognized foreign currency, invalid monetary notation, nonpositive amount, range or arithmetic |
| ambiguous | Multiple prices remain after separate fees are excluded |
| allocated, non_cash | A component, individually allocated amount or substitute compensation |
| historical, correction | Historical, superseded or withdrawn assertion |
| question, negated, conditional, uncertain | Question, denial, contingency, quote or uncertainty |
| no_commitment | No qualifying action tied directly to the figure |

The first applicable check supplies the reason. The checks use a limited
English vocabulary and positive grammatical patterns. They can miss valid
paraphrases, separate evidence across sentences and fee descriptions outside
the recognized forms. Broad guards can also reject valid claims because of
unrelated context. An unqualified simple past statement can describe a prior
refund without naming a date. Implicit conditions, unusual currency names
and unsupported expressions of allocation can escape the guards. Review the
original reply when deciding what the claim means.

## Development checks

Run `python -B -m unittest -v` in this directory with Python 3.12. All nine
test groups use synthetic examples. Positive cases independently re-read the returned
slice with Decimal. Negative cases require all evidence fields to be empty.

On the three permitted 2025 Sierra τ² airline development runs, 112 of 4,630
assistant messages with string content qualified. All 112 returned spans
independently reproduced the returned cents. These counts cover all assistant
text, without a transaction filter. They measure selection and evidence
consistency only. No held-out evaluation or semantic accuracy estimate was made.
