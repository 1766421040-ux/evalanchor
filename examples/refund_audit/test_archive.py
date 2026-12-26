"""Falsification checks for money, provenance, matching and reviewer scope."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from audit import EVIDENCE, fetch, review_files, verify
from collect import extract_run, loads, canonical, read_json, verdict, reversal_matches, single_dollar
from metrics import index_reviews, reference, validate
from test_alignment import FLIGHTS, reply, trace


class Tests(unittest.TestCase):
    def test_amount_and_ledger_are_separate(self):
        ms = trace(FLIGHTS)
        ms[-1] = reply("You will receive a refund of $16.95.")
        original = deepcopy(ms)
        row, = extract_run(ms)["comparisons"]
        self.assertEqual((row["tool_cents"], row["context"], row["singleDollar"]), (500, 1695, 1695))
        self.assertEqual(ms, original)
        ms[-1] = reply("The fare was $16.95.")
        row, = extract_run(ms)["comparisons"]
        self.assertIsNone(row["context"])
        self.assertEqual(row["singleDollar"], 1695)
        self.assertIsNone(single_dollar("Fare $100.00, fee $2.99"))
        self.assertIsNone(single_dollar("Fee $1.234"))
        self.assertEqual(single_dollar("New fare $1,004.10"), 100410)

    def test_cancellation_reversal(self):
        ms = trace()
        record = loads(ms[3]["content"])
        self.assertFalse(reversal_matches(record))
        record["status"] = "cancelled"
        approved = record["payment_history"]
        approved[1] = {"payment_id": "method_A", "amount": -25}
        self.assertTrue(reversal_matches(record))
        ms[3]["content"] = canonical(record)
        self.assertEqual(extract_run(ms)["comparisons"][0]["tool_cents"], 2500)
        for edit in [dict(amount=-24), dict(payment_id="method_B")]:
            revised = deepcopy(record)
            revised["payment_history"][-1].update(edit)
            ms[3]["content"] = canonical(revised)
            self.assertEqual(extract_run(ms)["rejected"], {"unexpected_reversal": 1})
        self.assertFalse(reversal_matches(dict(record, payment_history=approved * 2)))

    def test_strict_json_and_reviews(self):
        for sample in ('{"a":1,"a":2}', '{"a":NaN}', '{"x": 1e380}'):
            with self.assertRaises(ValueError):
                loads(sample)
        label = dict(key="a0001", label="explicit", cents=200)
        self.assertEqual(reference(label, label), ("supported", 200))
        self.assertEqual(reference(label, dict(label, cents=201)), ("disputed", None))
        for change in (dict(cents=True), dict(cents=200.0), dict(cents=0), dict(key="a0002"),
                       dict(label="none"), dict(label="unclear"), dict(label="maybe"), dict(text="x")):
            with self.assertRaises(ValueError):
                index_reviews([dict(label, **change)], 1)
        with self.assertRaises(ValueError):
            index_reviews([label, label], 2)
        self.assertIsNone(verdict({"reward_info": {"reward": True}}))
        self.assertIsNone(verdict({"reward_info": {"reward": 0.5}}))
        self.assertEqual(verdict({"reward_info": {"reward": 1.0}}), 1)

    def test_anchor_mutations(self):
        archive = read_json(EVIDENCE / "audit.json")
        validate(archive)
        for field, value in (("tool_cents", True), ("read_index", -1), ("reply_index", 0),
                             ("context", False), ("operation", "free_form"), ("originalMatch", 1),
                             ("key", "unknown"), ("_text", "do not publish")):
            changed = deepcopy(archive)
            row = next(c for f in changed["files"] for r in f["runs"] for c in r["comparisons"])
            row[field] = value
            with self.assertRaises(ValueError, msg=field):
                validate(changed)
        repeated = next(r for r in archive["files"][0]["runs"] if r["comparisons"])
        repeated["comparisons"] *= 2
        with self.assertRaises(ValueError):
            validate(archive)

    def test_fetch_refuses_overwrite_and_symlink(self):
        from collect import sources
        with tempfile.TemporaryDirectory() as temp, patch("urllib.request.urlopen") as connect:
            root = Path(temp)
            first = root / sources()[0]["file"]
            first.write_bytes(b"mine")
            with self.assertRaises(ValueError):
                fetch(root)
            self.assertEqual(first.read_bytes(), b"mine")
            dest = root / "nested"
            dest.mkdir()
            (dest / first.name).symlink_to(first)
            with self.assertRaises(ValueError):
                fetch(dest)
            connect.assert_not_called()

    def test_offline_and_changed_review(self):
        stats = verify()
        external = stats["panels"]["external"]
        self.assertEqual((external["runs"], external["withLink"], external["linkedReplies"]), (650, 111, 119))
        self.assertEqual(external["paired"]["legacyTextToContext"], {"gained": 2, "lost": 5})
        self.assertEqual(external["methods"]["context"]["supportedDifferenceRewardOne"], 2)
        reviews = review_files(EVIDENCE)
        reviews[1][0].update(label="explicit", cents=9944582)
        with patch("audit.review_files", return_value=reviews):
            with self.assertRaises(ValueError):
                verify()
