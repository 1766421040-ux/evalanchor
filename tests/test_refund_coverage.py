"""Check closed-form counts and optimal follow-ups by enumerating small ledgers."""
from itertools import combinations, permutations, product

import pytest

from evalanchor.refund_coverage import coverage


def changes(amounts, fault):
    pairs = combinations(range(len(amounts)), 2) if fault == "swap" else permutations(range(len(amounts)), 2)
    for i, j in pairs:
        after = list(amounts)
        if fault == "swap":
            after[i], after[j] = after[j], after[i]
        elif after[i] > 0:
            after[i] -= 1
            after[j] += 1
        if tuple(after) != amounts:
            assert sum(after) == sum(amounts) and min(after) >= 0
            yield i, j


@pytest.mark.parametrize("fault", ["swap", "transfer"])
def test_counts_and_minimum_against_all_subsets(fault):
    for n in range(1, 6):
        for paid in product((0, 1, 2), repeat=n):
            edges = list(changes(paid, fault))
            for mask in product((False, True), repeat=n):
                result = coverage(paid, mask, fault)
                blind = [(i, j) for i, j in edges if not mask[i] and not mask[j]]
                assert result.faults == len(edges)
                assert result.blind == len(blind)
                assert result.visible + result.blind == result.faults
                assert result.both_endpoints == sum(mask[i] and mask[j] for i, j in edges)
                if blind:
                    i, j = result.example
                    assert (i, j) in blind or (fault == "swap" and (j, i) in blind)
                else:
                    assert result.example is None
                plan = set(result.supplement)
                assert len(plan) == len(result.supplement) and all(not mask[i] for i in plan)
                assert all(i in plan or j in plan for i, j in blind)
                if plan:
                    # Any smaller cover could be extended to size len(plan) - 1.
                    for alternative in combinations(range(n), len(plan) - 1):
                        assert any(i not in alternative and j not in alternative for i, j in blind)


def test_equal_amounts_are_different_under_transfers():
    paid, verified = [3000, 3000, 2000], [False, False, True]
    assert coverage(paid, verified, "swap").blind == 0
    result = coverage(paid, verified, "transfer")
    assert (result.faults, result.visible, result.blind) == (6, 4, 2)
    assert len(result.supplement) == 1


@pytest.mark.parametrize("paid,flags,fault", [
    ([], [], "swap"), ([8], [], "swap"), ([True], [False], "swap"),
    ([-1], [True], "transfer"), ([2.5], [True], "swap"),
    ([1], [1], "swap"), ([1], [True], "anything"),
])
def test_invalid(paid, flags, fault):
    with pytest.raises(ValueError):
        coverage(paid, flags, fault)
