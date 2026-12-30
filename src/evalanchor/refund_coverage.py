"""Which two-booking changes are invisible to the available evidence?

This describes a fixed, reviewed snapshot. The checked positions are known
independently of the proposed change. They cannot be inferred by comparing
an unverified model output to the payment record. Indices are zero-based.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal, Sequence

Fault = Literal["swap", "transfer"]


@dataclass(frozen=True)
class Coverage:
    faults: int
    visible: int
    both_endpoints: int
    blind: int
    supplement: tuple[int, ...]
    example: tuple[int, int] | None


def _swaps(values: Counter[int]) -> int:
    """Each pair with unlike amounts contributes once."""
    n = values.total()
    return (n * n - sum(c * c for c in values.values())) // 2


def _transfers(values: Counter[int]) -> int:
    """Move one cent from a positive balance to any other booking."""
    n = values.total()
    return (n - values[0]) * (n - 1)


def coverage(paid: Sequence[int], verified: Sequence[bool], fault: Fault) -> Coverage:
    """Count visible changes and give one smallest set of additional checks.

    Use the original ledger for `paid`, excluding the aggregate. Verification
    means that this exact slot has a trusted, correct comparison amount.
    A visible fault touches at least one such slot. This does not establish
    which second booking was changed or how much should have been paid.
    """
    if fault not in ("swap", "transfer"):
        raise ValueError("Expected swap or transfer")
    if not paid or len(paid) != len(verified):
        raise ValueError("Expected one evidence flag per booking")
    if any(type(v) is not int or v < 0 for v in paid) or any(type(v) is not bool for v in verified):
        raise ValueError("Expected nonnegative integer cents and boolean evidence flags")

    known = Counter(v for v, ok in zip(paid, verified, strict=True) if ok)
    unknown = [i for i, ok in enumerate(verified) if not ok]
    missing = Counter(paid[i] for i in unknown)
    count = _swaps if fault == "swap" else _transfers
    faults = count(known + missing)
    blind = count(missing)
    example = None
    supplement = ()
    if blind and fault == "swap":
        # All unchecked values must be identical. Keep a largest value class.
        keep = max(missing, key=missing.get)
        supplement = tuple(i for i in unknown if paid[i] != keep)
        example = (supplement[0], next(i for i in unknown if paid[i] == keep))
    elif blind:
        # With two unchecked bookings and any positive source, a transfer
        # is possible. Leave all zeroes unchecked, or just one positive slot.
        source = next(i for i in unknown if paid[i] > 0)
        example = (source, next(i for i in unknown if i != source))
        supplement = (tuple(i for i in unknown if paid[i] > 0)
                      if missing[0] else tuple(unknown[1:]))
    return Coverage(faults, faults - blind, count(known), blind, supplement, example)
