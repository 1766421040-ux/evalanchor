"""Exercise the public API independently of the local model and the benchmark."""
from itertools import product, permutations
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from evalanchor.refund_links import adjacent, annotate, resolve, validate_inventory
from evalanchor.refund_review import Cues, check, cues, review, _cover

IDS = ["A1B2C3", "X4Y5Z6", "Q1W2E3"]


def test_reply_order_and_offsets_are_separate_from_slot_order():
    text = r"✈️ [B8] X4y5Z6: \$2,400.05 and A1B2C3: 15 USD. X4Y5Z6 again."
    reply = annotate(text, IDS)
    assert reply.events == (2, -1, 1, -2, 2)
    assert reply.slots == (2, 1)
    assert [text[p.start:p.end] for p in reply.prices] == [r"\$2,400.05", "15 USD"]
    assert text != reply.marked and reply.marked.count("[B1]") == 2
    assert "(B8)" in reply.marked
    data = json.loads(reply.request()["messages"][1]["content"])
    assert data == {"booking_count": 3, "reply": reply.marked, "price_count": 2}
    result = reply.resolve(reply.labels("P1=B1|P2=B2"))
    assert result.values == (None, 1500, 240005, None)
    assert result.evidence == ((), (2,), (1,), ())
    assert result.conflicts == ()


@pytest.mark.parametrize("value, amount", [
    ("USD $2,123.40", 212340), ("$0.01", 1), ("US$4.7", 470), ("12,345.99 USD", 1234599),
    ("$11.777", None), ("CAD $12", None), ("$34 AUD", None), ("$1,23", None),
    ("-$11", None), ("-7 USD", None), ("+$9", None), ("$0", None), ("$45%", None),
    ("Invoice 456.35", None), ("AU$40", None), ("$1e5", None),
])
def test_usd_grammar(value, amount):
    marked = annotate("Refund " + value, IDS)
    assert [p.cents for p in marked.prices] == ([] if amount is None else [amount])
    if amount is None:
        assert marked.request() is None and marked.labels("") == ()


@pytest.mark.parametrize("ids", [None, [], IDS[:1], ["A1B2C3", "a1b2c3"], [1, "XYZXYZ"],
                                 ["XXXX", "UVWUVW"], "ABCDEZ", ("A1B2C3", "foo??!")])
def test_bad_identifiers(ids):
    with pytest.raises(ValueError):
        annotate("Refund $23", ids)


def test_overlaps_and_huge_inputs_are_rejected():
    with pytest.raises(ValueError, match="Overlapping"):
        annotate("Refund $123456", ["123456", IDS[0]])
    with pytest.raises(ValueError, match="99 price"):
        annotate("$1 " * 100, IDS)


@pytest.mark.parametrize("labels", [
    "P1=X", "P1=X|P3=X", "P1=X|P2=X|P3=X", "P1=B0|P2=X", "P1=B3|P2=T", "P2=T|P1=X",
    "P1=1000|P2=X", "P1=B1+B1|P2=T", "P1=B1+T|P2=X", "P1=X\nP2=T", "P1=T|P2=X because...",
])
def test_incomplete_or_fabricated_price_labels(labels):
    reply = annotate("A1B2C3 $1 and X4Y5Z6 $2", IDS)
    with pytest.raises(ValueError):
        reply.labels(labels)
    with pytest.raises(ValueError):
        reply.labels("P1=X|P2=X", finish="length")


def test_same_price_repeated_and_conflicted():
    a = resolve([400, 400, 500], [1, 3], 3, [(1, 3), (1,), (3,)])
    assert a.values == (None, 400, None, None) and a.conflicts == (3,)
    assert a.evidence[1:] == ((1, 2), (), (1, 3))
    for invalid in [[(0, 1)], [(2,)], [(1, 1)], [(True,)], [], [(4,)]]:
        with pytest.raises(ValueError):
            resolve([100], [1, 3], 3, invalid)


def test_each_and_combined_and_subgroup():
    joint = "A1B2C3 and X4Y5Z6 received a combined refund of $30."
    items = "A1B2C3 and X4Y5Z6 received a refund of $30 each."
    proposed = [3000, 3000, 3000]
    assert [r["cents"] for r in review(joint, IDS[:2], proposed)] == [3000, None, None]
    assert [r["cents"] for r in review(joint, IDS, [*proposed, None])] == [None] * 4
    found = review(items, IDS, [*proposed, None])
    assert [r["reason"] for r in found] == ["no_total", "shared", "shared", "absent"]
    assert found[1]["span"] == found[2]["span"]
    assert items[slice(*found[1]["span"])] == "$30"
    # A neighboring-ID-only rule lacks the shared-occurrence exception.
    assert annotate(items, IDS[:2]).adjacent([None, 3000, 3000]) == (None, None, None)


def test_collision_is_local_and_cannot_be_repaired_by_a_distant_price():
    # The second $10 appears beside the third booking, not either contender.
    amounts = [1000, 1700, 1000]
    events = [1, -1, 2, -2, 3, -3]
    values = [None, 1000, 1000, 1700]
    assert adjacent(amounts, events, values) == tuple(values)
    result = check(amounts, events, Cues((), ((), (), ())), values)
    assert result.values == (None, None, None, 1700)
    assert result.occurrences == (None, None, None, 2)
    assert result.reasons == ("absent", "collision", "collision", "adjacent")


def test_matching_against_enumeration_for_all_three_by_three_graphs():
    slots = [1, 2, 3]
    for mask in product([False, True], repeat=9):
        edges = {i: [j for j in slots if mask[3*(i-1)+j-1]] for i in slots}
        expected = any(all(j in edges[i] for i, j in zip(slots, perm)) for perm in permutations(slots))
        match = _cover(slots, edges)
        assert bool(match) == expected
        if expected:
            assert set(match) == set(match.values()) == set(slots)
            assert all(j in edges[i] for i, j in match.items())


@pytest.mark.parametrize("amounts, events, values", [
    ([100], [True, -1], [None]*3), ([100], [1, -1, -1], [None]*3),
    ([100], [1, -1], [None, False, 100]), ([1.0], [-1], [None]*3),
    ([100], [1], [None]*3), ([100], [3, -1], [None]*3), ([0], [-1], [None]*3),
    ([100], [-1], [None, 2**53, 100]),
])
def test_invalid_inventory(amounts, events, values):
    with pytest.raises(ValueError):
        validate_inventory(amounts, events, values)


def test_no_arithmetic_and_no_pretense_of_semantic_verification():
    text = "A1B2C3 may have a fee of $5 and X4Y5Z6 a refund of $4."
    rows = review(text, IDS[:2], [900, 500, 400])
    assert rows[0]["cents"] is None  # no total was spoken
    assert rows[1]["reason"] == "adjacent"  # fees can still fool the structural filter
    assert review(text, IDS[:2], [None, None, None])[2]["reason"] == "absent"
    for hints in (Cues((3,), ((), ())), Cues((), ((2,), ())), Cues((1,), ((1, 2), ()))):
        with pytest.raises(ValueError):
            check([500, 400], [1, -1, 2, -2], hints, [None, 500, 400])


def test_command_does_not_echo_customer_details(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    cmd = [sys.executable, "-B", "-m", "evalanchor.refund_review"]
    body = {"text": "Record private-name: X4Y5Z6 refunded $5.10.", "ids": IDS, "values": [None, None, 510, None]}
    for value in [json.dumps(body), json.dumps({**body, "values": [0, 510]}), '{"ids": [], "ids": []}']:
        proc = subprocess.run(cmd, input=value, text=True, capture_output=True, cwd=tmp_path, env=env, timeout=15)
        assert "private-name" not in proc.stdout + proc.stderr and IDS[1] not in proc.stdout + proc.stderr
        if value == json.dumps(body):
            assert proc.returncode == 0 and json.loads(proc.stdout)[2]["cents"] == 510
        else:
            assert proc.returncode == 2 and not proc.stdout
