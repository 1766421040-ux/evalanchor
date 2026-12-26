"""Cross-check offline evidence, changed orders, and the no-model verifier."""
from copy import deepcopy
from itertools import permutations
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from batch.canonical_ids import canonical_request, check_permutations
from batch.context_inputs import lookup
from batch.context_scores import verify
from batch.diagnostics import diagnose
from batch.export_batch import MARKER, all_rows, payload, render
from batch.score import EVIDENCE, HERE, locations, reconstruct
from batch.sensitivity import changed_cases, slices
from collect import read_json


class StableOrder(unittest.TestCase):
    def test_explicit_then_absent(self):
        names = ["AAA001", "BBB002", "CCC003", "DDD004"]
        text = "preAAA001 and DDD004q are not IDs. ccc003 then BBB002, then CCC003."
        for incoming in permutations(names):
            outgoing, inverse = canonical_request(text, incoming)
            self.assertEqual(outgoing, ["CCC003", "BBB002", "AAA001", "DDD004"])
            self.assertEqual([outgoing[i] for i in inverse], list(incoming))
        self.assertEqual(check_permutations([{"ids": names, "text": text}]), 24)
        with self.assertRaises(ValueError):
            check_permutations([{"ids": ["AAA001"] * 100, "text": text}])

    def test_invalid_or_ambiguous(self):
        for ids in (["aaa001","AAA001"], ["AAA-01"], [None], [], "AAAAAA", ["A1!ABC"]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                canonical_request("", ids)
        row = {"order": [1,2,0], "proofs": [{"read":8}, {"read":10}, {"read":9}]}
        self.assertEqual(lookup(row), [2,1,0])
        row["proofs"][0]["read"] = 10
        with self.assertRaises(ValueError):
            lookup(row)

    def test_template_swaps(self):
        row = {"reference":[None,12,12,33], "ledger":[57,12,12,33], "key":"synthetic", "task":"x",
               "answers":{"P":[0,12,12,33], "R":[0,12,33,12]}}
        self.assertEqual(len(list(changed_cases([row], "P", "R"))), 1)
        row["answers"]["R"] = [None,12,33,33]
        self.assertFalse(list(changed_cases([row], "P", "R")))
        row["reference"][1] = None
        self.assertFalse(list(changed_cases([row], "P", "R")))


class BatchRelease(unittest.TestCase):
    base = EVIDENCE

    @classmethod
    def setUpClass(cls):
        cls.rows = all_rows(cls.base)
        cls.inputs = [read_json(cls.base / (k + ".json")) for k in
                      ("data", "generations", "rules", "reader-a", "reader-b")]

    def test_scopes_and_leave_one_id_out(self):
        summary = slices(self.rows)
        self.assertEqual((summary["all"]["groups"], summary["all"]["supported"]), (150,277))
        self.assertEqual(summary["all"]["completeGroups"], 80)
        self.assertEqual(len(summary["task"]), 7)
        self.assertEqual(summary["excluding"]["18"]["supported"], 107)
        self.assertEqual(sum(r["reference"][0] is not None for r in self.rows), 31)
        self.assertEqual(sum(len(r["proofs"]) for r in self.rows), 502)
        example, = [r for r in self.rows if r["key"] == "b132"]
        self.assertEqual((example["reference"][0], example["ledger"][0], example["reward"]), (2349600,2355300,0))
        for key, part in summary["task"].items():
            for field in ("groups", "supported", "items", "completeGroups"):
                self.assertEqual(part[field]+summary["excluding"][key][field], summary["all"][field])

    def test_order_and_token_conservation(self):
        main = read_json(self.base / "summary.json")
        extra = read_json(self.base / "contexts/summary.json")
        self.assertEqual(main["actual"]["calls"]+extra["newCalls"], 639)
        self.assertEqual(extra["reused"], 413)
        self.assertEqual(extra["changed"]["groups"], 58)
        self.assertEqual(extra["changed"]["methods"]["P"]["items"]["supported"], 68)
        for m in ("P","M","K"):
            self.assertEqual(main["all"]["methods"][m], extra["all"]["methods"][m])
        for rec in [main["all"], extra["all"], extra["changed"]]:
            for m, stats in rec["methods"].items():
                for field in ("total","items"):
                    v = stats[field]
                    self.assertEqual(v["exact"]+v["wrong"]+v["missing"], v["supported"])
                    self.assertEqual(v["exact"]+v["wrong"]+v["unsupported"], v["selected"])
                s = stats["sets"]
                self.assertEqual(s["swaps"], s["completeReference"])
                self.assertLessEqual(s["caughtBothClean"],s["flaggedAfter"])
            for pair, counts in rec["paired"].items():
                left, right = pair.split("/")
                for field in ("items","total"):
                    values = counts[field]
                    self.assertEqual(values["gained"]-values["lost"],
                                     rec["methods"][right][field]["exact"] - rec["methods"][left][field]["exact"])

    def test_split_and_new_context(self):
        for row in self.rows:
            before = row["answers"]
            if row["lookup"] == list(range(1, len(row["proofs"])+1)):
                self.assertEqual((before["Q"], before["QK"]), (before["P"], before["K"]))
            if row["canonical"] == row["mention"]:
                self.assertEqual(before["M"],before["C"])
        self.assertEqual(sum(1 for r in self.rows if r["lookup"] != list(range(1,len(r["proofs"])+1))),58)

    def test_invalid_evidence(self):
        for change in ("drop","repeat","replace","alter_reader","alter_order","corrupt_value"):
            d, records, base, a, b = deepcopy(self.inputs)
            if change == "drop":
                records.pop()
            elif change == "repeat":
                records[1] = records[0]
            elif change == "replace":
                d["units"][0]["calls"]["P"] = "0"*64
            elif change == "alter_reader":
                a[0]["key"] = "unknown"
            elif change == "alter_order":
                d["files"]["prior"]["claude37"]["groups"][0]["order"][0] = -1
            else:
                b[0]["total"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                reconstruct(d,records,base,a,b)
        repeated = deepcopy(self.inputs[0])
        groups = repeated["files"]["prior"]["claude37"]["groups"]
        groups.append(groups[0])
        with self.assertRaises(ValueError):
            locations(repeated)

    def test_format_and_semantics_are_separate(self):
        report = diagnose(self.rows)
        parts = report["format"]["P/K"]
        self.assertEqual((parts["rejected"]["groups"], parts["rejected"]["items"]["gained"]), (32,47))
        self.assertEqual((parts["parsed"]["groups"], parts["parsed"]["items"]["changed"]), (118,0))
        self.assertEqual(parts["parsed"]["total"]["changed"],5)
        self.assertEqual(report["review"]["K"]["groupsForReview"],["b070"])
        self.assertEqual(report["review"]["K"]["after"]["exact"],272)
        self.assertEqual(report["review"]["K"]["after"]["flags"],0)

    def test_message_envelopes_are_a_separate_post_hoc_check(self):
        first = read_json(self.base / "summary.json")["all"]["methods"]["rule"]
        second = read_json(self.base / "message-summary.json")["all"]
        self.assertEqual(first,second["rule"])
        self.assertEqual(second["changedGroups"], ["b064","b066","b086","b092"])
        self.assertEqual(second["envelopes"], {"plain":129,"message":19,"unsupported":2})
        self.assertEqual((first["items"]["exact"],second["scanner"]["items"]["exact"]), (110,125))
        self.assertEqual((first["items"]["wrong"],second["scanner"]["items"]["wrong"]), (2,0))
        for row in self.rows:
            if row["body"]=="unsupported":
                self.assertFalse(any(row["answers"]["scanner"]))
            if row["body"]=="plain":
                self.assertEqual(row["answers"]["scanner"],row["answers"]["rule"])

    def test_altered_receipts_or_totals(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "trial"
            shutil.copytree(self.base,folder)
            for name in ("summary.json", "contexts/summary.json","contexts/generations.json","contexts/inputs.json"):
                path = folder / name
                original = path.read_bytes()
                data = json.loads(original)
                if isinstance(data,list):
                    data.pop()
                elif "choices" in data:
                    data["choices"][0]["lookup"].reverse()
                else:
                    data["all"]["groups"] += 1
                path.write_text(json.dumps(data),encoding="utf-8")
                with self.subTest(name=name), self.assertRaises(ValueError):
                    verify(folder)
                path.write_bytes(original)

    def test_only_projected_fields(self):
        rows = deepcopy(self.rows)
        rows[0]["private_text"] = rows[0]["proofs"][0]["payment_id"] = "removed_marker"
        view = payload(rows,self.inputs[0]["files"])
        self.assertEqual(len(view["files"]),19)
        self.assertEqual(len(view["rows"]),150)
        self.assertFalse(any("raw" in r or "order" in r or "ledger" in r for r in view["rows"]))
        self.assertNotIn("removed_marker",json.dumps(view))
        page = render(self.base)
        self.assertNotIn(MARKER,page)
        encoded = page.split('<script id="data" type="application/json">',1)[1].split("</script>",1)[0]
        self.assertEqual(json.loads(encoded),view)
        if self.base == EVIDENCE:
            self.assertEqual(page.encode("utf-8"),(HERE / "demo.html").read_bytes())
