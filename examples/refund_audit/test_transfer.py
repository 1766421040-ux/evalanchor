"""Cross-release coverage, fallback, provenance, and version diagnostics."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from collect import fingerprint, read_json
from scan import scan
from test_scan import synthetic
from transfer.check import EVIDENCE, HERE, LOCK, recompute, seal
from transfer.empty import preserving_empty
from transfer.fetch import download, identity
from transfer.measure import evaluate
from transfer.versions import ARCHIVE, by_version, compare_tasks


class Protocol(unittest.TestCase):
    def test_reconstruct_preparation_before_empty_row_adapter(self):
        seal()
        history = read_json(HERE / "amendment.json")
        old = history["before"]
        raw = (json.dumps(old, ensure_ascii=False, indent=2) + "\n").encode()
        self.assertEqual(sha256(raw).hexdigest(), history["beforeSha256"])
        source = (HERE / "check.py").read_text(encoding="utf-8")
        for a, b in reversed(history["edits"]):
            self.assertEqual(source.count(b), 1)
            source = source.replace(b, a)
        restored = read_json(LOCK)
        for f in ("empty.py", "amendment.json"):
            restored["files"].pop(f)
        restored["created"] = old["created"]
        restored["files"]["check.py"] = sha256(source.encode()).hexdigest()
        self.assertEqual(restored, old)

    def test_empty_runs_keep_all_ledger_positions(self):
        blank = {"messages": [], "reward_info": {"reward": 0}}
        doc = {"simulations": [blank, synthetic(), blank, synthetic(), blank]}
        copy = deepcopy(doc)
        with self.assertRaises(ValueError):
            scan(doc)
        result = preserving_empty(doc)
        self.assertEqual(doc, copy)
        self.assertEqual([r["index"] for r in result["runs"]], list(range(5)))
        self.assertEqual(result["summary"]["emptyPositions"], [0, 2, 4])
        self.assertEqual(result["summary"]["runs"], 5)
        self.assertEqual(result["summary"]["states"]["linked"], 2)
        for i in (0, 2, 4):
            self.assertEqual(result["runs"][i]["comparisons"], [])
            self.assertEqual(result["runs"][i]["reward"], 0)
        original = scan({"simulations": [synthetic()]})
        self.assertEqual(result["runs"][3]["comparisons"], original["runs"][0]["comparisons"])
        for invalid in (None, [None], [{}], {}, ""):
            with self.assertRaises(ValueError):
                preserving_empty({"simulations": [blank, synthetic(), {"messages": invalid}]})

    def test_source_identity_and_failed_fetch(self):
        spec = read_json(HERE / "selection.json")[0]
        row = {**spec, "sha256": sha256(b"other").hexdigest()}
        self.assertFalse(identity(b"other", row))
        with patch("urllib.request.urlopen", side_effect=OSError):
            with self.assertRaises(ValueError):
                download(row)

    def test_task_metadata_not_just_ids(self):
        task = {"description": {}, "user_scenario": {}, "evaluation_criteria": {}}
        changed = {**task, "evaluation_criteria": {"check": 2}}
        diff = compare_tasks({"0": task}, {"0": changed})
        self.assertEqual(diff["identicalFullTask"], 0)
        self.assertEqual(diff["user_scenario"], 0)
        self.assertEqual(diff["evaluation_criteria"], 1)
        with self.assertRaises(ValueError):
            compare_tasks({"0": task}, {"1": task})


class Results(unittest.TestCase):
    def test_equal_aggregate_is_not_equal_answers(self):
        # Each method is correct exactly once, on a different reply.
        rows = []
        calls = {}
        for i in range(2):
            answers = {k: None for k in ("legacyText", "singleDollar", "union", "onePrice")}
            answers.update(model=100 if i == 0 else 200, cascade=200 if i == 0 else 100,
                           context=200 if i == 0 else 100, onePrice=200 if i == 0 else 100)
            rows.append(dict(key=str(i), task=i, source="example", index=i, reward=1, consensus=100,
                             status="grounded", routed=False, narrow=False, answers=answers, tool_cents=200))
            calls[str(i)] = dict(inputTokens=5, outputTokens=2, inferenceMs=1)
        result = evaluate(rows, calls)
        self.assertEqual(result["methods"]["model"]["exact"], result["methods"]["cascade"]["exact"])
        delta = result["paired"]["model/cascade"]
        self.assertEqual((delta["exactGained"], delta["exactLost"], delta["replacedAmount"]), (1, 1, 2))
        self.assertEqual((delta["supportedAlertGained"], delta["supportedAlertLost"]), (1, 1))

    def test_offline_versions_and_coverage(self):
        archive = read_json(ARCHIVE)
        self.assertEqual(fingerprint(by_version(archive["metadata"])), fingerprint(archive["scores"]))
        self.assertEqual(sorted(v["runs"] for v in archive["scores"].values()), [200, 1400])
        data = read_json(EVIDENCE / "data.json")
        self.assertEqual(sum(f["runs"] for f in data["files"].values()), 1600)
        self.assertEqual([v["emptyPositions"] for v in data["files"].values() if "emptyPositions" in v],
                         [[5, 21, 23]])
        self.assertFalse(any(u["seen"] for u in data["units"]))
        self.assertTrue(all(0 <= v < 2**53 for u in data["units"] for v in u["prices"]))
        self.assertTrue(all(0 < e["tool_cents"] < 2**53 for e in data["events"]))
        result = recompute(EVIDENCE)
        self.assertEqual(result["all"], result["withoutPriorText"])
        group = result["all"]
        self.assertEqual((group["linked"], group["runsWithLink"], group["distinctInputs"]), (222, 221, 222))
        self.assertEqual((group["supported"], group["supportedDifferences"], group["distinctTaskIdsWithDifference"]),
                         (209, 3, 2))
        self.assertEqual([group["usage"][m]["calls"] for m in ("model", "cascade", "onePrice")], [222, 154, 78])
        self.assertEqual(group["methods"]["context"]["supportedFlagsRewardOne"], 3)
        self.assertEqual(fingerprint(result), fingerprint(read_json(EVIDENCE / "summary.json")))
