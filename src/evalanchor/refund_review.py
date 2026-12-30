"""Check proposed USD refund readings against source occurrences. No ledger or LLM.

A candidate that passes the filter may still have the wrong meaning (for
example a hypothetical price). Never use this diagnostic to issue payments.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
from typing import Sequence

from .refund_links import Reply, annotate, validate_inventory

_PRICE = re.compile(r"\[P\d+:[^]]+\]")
_BOOKING = re.compile(r"\[B(\d+)\]")
_BREAK = re.compile(r"(?:\\[nr]|[;!?\r\n]|\.(?!\d))")
_GROUP = re.compile(
    r"\b(?:total(?:s|l?ed|l?ing)?|combined|overall|altogether|in all|"
    r"(?:for|across|on) (?:both|all)(?: \w+){0,2}|together)\b", re.I
)
_RETURN = re.compile(r"\b(?:refund(?:ed|s|ing)?|credited back|paid back|returned to)\b", re.I)
_LIST = re.compile(r"\[B\d+\](?:\s*(?:,\s*(?:and\s+)?|and\s+|&\s*|/\s*)\[B\d+\])+", re.I)
_EACH = re.compile(r"\b(?:each|apiece|per (?:booking|reservation|ticket))\b", re.I)
_SAVINGS = re.compile(r"\b(?:sav(?:e[ds]?|ings?)|discounts?)\b", re.I)
_PAYOUT = re.compile(r"\b(?:you (?:will |'ll )?(?:receive|get back)|in refunds?)\b", re.I)


@dataclass(frozen=True)
class Cues:
    """Occurrence numbers, not values. A shared price can cover several slots."""
    totals: tuple[int, ...]
    shared: tuple[tuple[int, ...], ...]
    grouped: tuple[int, ...] = ()

    def record(self) -> dict:
        return {"totals": list(self.totals), "shared": [list(s) for s in self.shared],
                "grouped": list(self.grouped)}


def cues(reply: Reply) -> Cues:
    """Local English cues for combined and explicitly shared claims."""
    text = reply.marked
    prices = list(_PRICE.finditer(text))
    totals, shared, grouped = [], [], []
    for j, m in enumerate(prices):
        start = prices[j-1].end() if j else 0
        end = prices[j+1].start() if j+1 < len(prices) else len(text)
        before = _BREAK.split(text[max(start, m.start()-160):m.start()])[-1]
        following = _BREAK.split(text[m.end():min(end, m.end()+120)])
        after = following[0]
        context = re.sub(r"[*_#]+", " ", before + " PRICE " + after)
        context = " ".join(context.split())
        # A reference like "This amount will be refunded" may follow a savings figure.
        next_refund = len(following) > 1 and re.match(
            r"\s*(?:this|that) (?:amount|sum) (?:has been|will be|was|is being) refunded\b",
            following[1], re.I)
        # "for B1 and B2" isolates a bundle. A sum for it cannot be assigned
        # to B1 or B2 just because only one of those two slots was predicted.
        linked = list(_LIST.finditer(context))
        ids = {_slot(reply, b) for b in _BOOKING.finditer(linked[0][0])} if len(linked) == 1 else set()
        # Limit trailing cues to the price itself. A later "for each
        # payment method" does not make a combined refund a unit price.
        each = _EACH.search(before) or _EACH.match(after.lstrip(" *#_.,:\t-"))
        if ids and not each:
            grouped.append(j + 1)
        shared.append(tuple(sorted(ids)) if each and len(ids) >= 2 else ())
        table = "|" in before and re.search(r"\btotal\b", before, re.I) and not _SAVINGS.search(before)
        if not each and (not ids or len(ids) == reply.size) and _GROUP.search(context) and (
                _RETURN.search(context) or _PAYOUT.search(context) or next_refund or table):
            totals.append(j + 1)
    if len(prices) != len(reply.prices):
        raise ValueError("Marker inventory changed")
    return Cues(tuple(totals), tuple(shared), tuple(grouped))


def _slot(reply, match):
    return reply.slots[int(match[1]) - 1]


@dataclass(frozen=True)
class Reviewed:
    """one-based occurrence chosen for each slot, or a reason to hold it"""
    values: tuple[int | None, ...]
    occurrences: tuple[int | None, ...]
    reasons: tuple[str, ...]


def _cover(slots, edges):
    """Find a distinct occurrence per slot using augmenting paths."""
    owner = {}

    def assign(slot, visited):
        for j in edges[slot]:
            if j in visited:
                continue
            visited.add(j)
            if j not in owner or assign(owner[j], visited):
                owner[j] = slot
                return True
        return False

    if not all(assign(s, set()) for s in slots):
        return {}
    return {s: j for j, s in owner.items()}


def check(cents: Sequence[int], events: Sequence[int], hints: Cues,
          values: Sequence[int | None]) -> Reviewed:
    """Review total and items separately. No addition, matching by ledger or guessing."""
    validate_inventory(cents, events, values)
    totals = hints.totals
    if (len(hints.shared) != len(cents) or any(type(j) is not int or not 1 <= j <= len(cents)
                                               for j in totals) or tuple(sorted(set(totals))) != totals
            or any(type(j) is not int or not 1 <= j <= len(cents) for j in hints.grouped)
            or tuple(sorted(set(hints.grouped))) != hints.grouped):
        raise ValueError("Unexpected total or shared price references")
    for j, group in enumerate(hints.shared, 1):
        if (any(type(s) is not int or s <= 0 or s not in events for s in group)
                or tuple(sorted(set(group))) != group or len(group) == 1 or group and (j in totals or j in hints.grouped)):
            raise ValueError("Invalid shared-price group")

    reasons = ["absent" if v is None else "no_total" if not i else "no_edge"
               for i, v in enumerate(values)]
    witness = [None] * len(values)
    for j in totals:
        if values[0] == cents[j-1]:
            witness[0], reasons[0] = j, "total"
            break
    for j, group in enumerate(hints.shared, 1):
        for slot in group:
            if values[slot] == cents[j-1] and witness[slot] is None:
                witness[slot], reasons[slot] = j, "shared"

    edges = defaultdict(set)
    for x, y in zip(events, events[1:]):
        if x * y < 0:
            slot, j = max(x, y), -min(x, y)
            if (not witness[slot] and values[slot] == cents[j-1]
                    and j not in totals and j not in hints.grouped and not hints.shared[j-1]):
                edges[slot].add(j)
    # Do not allocate the only price to whichever ID happened to come first.
    # A shortage with one amount must not invalidate unrelated amounts.
    by_price = defaultdict(list)
    for slot in sorted(edges):
        by_price[values[slot]].append(slot)
    choices = {s: sorted(js) for s, js in edges.items()}
    for slots in by_price.values():
        selected = _cover(slots, choices)
        for slot in slots:
            witness[slot] = selected.get(slot)
            reasons[slot] = "adjacent" if slot in selected else "collision"
    kept = tuple(v if witness[i] else None for i, v in enumerate(values))
    return Reviewed(kept, tuple(witness), tuple(reasons))


def review(text: str, ids: Sequence[str], values: Sequence[int | None]) -> list[dict]:
    """Return only cents, slot numbers, half-open source offsets and reason codes."""
    reply = annotate(text, ids)
    if not isinstance(values, (list, tuple)) or len(values) != len(ids)+1:
        raise ValueError("Expected [total, first booking, ...] in integer cents or null")
    result = check([p.cents for p in reply.prices], reply.events, cues(reply), values)
    records = []
    for i, j in enumerate(result.occurrences):
        price = reply.prices[j-1] if j else None
        records.append({"slot": i, "cents": result.values[i], "reason": result.reasons[i],
                        "span": [price.start, price.end] if price else None})
    return records


def main():
    import argparse
    import sys

    from .contracts import loads, canonical

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="show two synthetic examples")
    args = parser.parse_args()
    if args.demo:
        for description, total in (("a combined refund of $30", 3000), ("a refund of $30 each", None)):
            text = f"A1B2C3 and X4Y5Z6 received {description}."
            print(text)
            print(canonical(review(text, ["A1B2C3", "X4Y5Z6"], [total, 3000, 3000])))
        return
    try:
        data = loads(sys.stdin.read())
        if type(data) is not dict or set(data) != {"ids", "text", "values"}:
            raise ValueError("Expected a JSON object with ids, text and values")
        print(canonical(review(data["text"], data["ids"], data["values"])))
    except (ValueError, TypeError):
        parser.error("Invalid input. Use 2–99 distinct booking IDs and one amount per slot, in cents.")


if __name__ == "__main__":
    main()
