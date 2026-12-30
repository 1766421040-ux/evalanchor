"""Independent checks on the public refund claim API. No model required."""
from itertools import product
import json

import pytest

from evalanchor.refund_claims import Claim, candidates, decide, questions
from evalanchor.refund_links import annotate


IDS = ["A1B2C3", "X4Y5Z6", "Q1W2E3"]


def test_proposals_are_distinct_and_must_be_in_the_message():
    # The third booking is in the caller's inventory but not in the message.
    # The two readers agree about $30 but neither reader's $90 is visible.
    a = [3000, 3000, 9000, 3000]
    b = [None, 3000, 2000, None]
    prices, events = [3000, 2000], [2, -1, 1, -2]
    wanted = (Claim(0, 3000), Claim(1, 3000), Claim(2, 2000))
    for readings in ((a, b), (b, a), (a, a, b)):
        assert candidates(prices, events, 3, *readings) == wanted
    assert candidates([], [1], 3, a) == ()
    assert candidates(prices, events, 3, [None] * 4) == ()


def test_questions_use_the_reader_order_not_the_callers_inventory():
    reply = annotate("X4Y5Z6 received $53.05 and A1B2C3 received $1.", IDS)
    tasks = questions(reply, (Claim(0, 100), Claim(1, 100), Claim(2, 5305)))
    assert tasks["choices"] == "NY"
    assert json.loads(tasks["data"]) == {"booking_count": 3, "reply": reply.marked}
    t, left, right = tasks["targets"]
    assert "ALL 3" in t
    assert "[B2]" in left and "USD 1.00" in left
    assert "[B1]" in right and "USD 53.05" in right
    assert all(code not in json.dumps(tasks) for code in IDS)
    assert questions(reply, ()) is None
    a, b = Claim(1, 100), Claim(2, 5305)
    for invalid in ((a, a), (b, a), (Claim(3, 100),), (Claim(1, 500),), (Claim(True, 100),)):
        with pytest.raises(ValueError):
            questions(reply, invalid)


def test_ties_and_multiple_positive_values_are_not_guessed():
    # Two plausible prices per booking. No rounding to choose a winner.
    claims = [Claim(0, 1), Claim(1, 1), Claim(1, 2), Claim(2, 2), Claim(2, 3)]
    for signs in product((-1, 0, 1), repeat=len(claims)):
        yes = [c for c, s in zip(claims, signs) if s == 1]
        expected = []
        for slot in range(3):
            prices = [c.cents for c in yes if c.slot == slot]
            expected.append(prices[0] if len(prices) == 1 else None)
        output = decide(2, claims, [[0, s] for s in signs])
        assert output == expected
        assert output == decide(2, claims[::-1], [[0, s] for s in signs[::-1]])
    assert decide(2, [], []) == [None] * 3


@pytest.mark.parametrize("invalid", [
    [], [[1]], [[1, 2, 3]], [[1, 2], [1, 2]], [[1, True]], [[1, "2"]],
    [[float("inf"), 1]], [[1, float("nan")]],
])
def test_corrupt_inference_receipts_are_not_scored(invalid):
    with pytest.raises(ValueError):
        decide(2, [Claim(1, 5305)], invalid)


def test_bad_inputs_never_create_a_candidate_or_a_positive():
    for args in [([10], [-1, 1], 2), ([10], [-1, 1], True, [10, None, None]),
                 ([10], [-1], 2, [10, None]), ([10], [-2], 2, [10, None, None]),
                 ([10], [-1], 2, [False, None, None])]:
        with pytest.raises(ValueError):
            candidates(*args)
    for bad in (Claim(0, 0), Claim(-1, 1), Claim(1, 2**53), Claim(3, 1)):
        with pytest.raises(ValueError):
            decide(2, [bad], [[0, 1]])
