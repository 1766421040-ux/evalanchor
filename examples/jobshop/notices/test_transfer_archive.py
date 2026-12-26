"""End-to-end offline acceptance. Replay every call without optional MLX dependencies."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engine import MODES, decide
from experiment import fingerprint
from run import new, read
from transfer.export_transfer import SLOT, export, payload, render
from transfer.reproduce import EVIDENCE, HERE, verify
from transfer.review_checks import diagnostics
from transfer.study import scored, summarize


class Evidence(unittest.TestCase):
    def test_shared_generation_and_counts(self):
        fresh, old, receipts, stats = verify()
        rows = scored(fresh, old, receipts)
        self.assertEqual(Counter(r["arm"] for r in receipts), {"A": 64, "B": 64, "C": 80})
        self.assertEqual(Counter(r["arm"] for r in rows),
                         {"A": 64, "B": 64, "B_prime": 64, "C": 80})
        self.assertEqual(stats["seenC"]["novelMessages"], 0)
        self.assertEqual(stats["ordinary"]["C"]["novelMessages"], 16)
        for key in ("ordinary", "reversed"):
            self.assertEqual(stats[key]["alwaysClarify"], 28)
            self.assertEqual(stats[key]["B_prime"]["calls"], 0)
            self.assertEqual(stats[key]["B_prime"]["inputTokens"], 0)
            for field in ("B", "B_prime"):
                s = stats[key]["bothFieldsUsable"][field]
                self.assertLessEqual(2*s["pairs"], s["n"])
                self.assertLessEqual(2*s["bothForms"], s["exact"])
        # A single paraphrase surviving a filter is never a complete pair.
        only = summarize([next(r for r in rows if r["exact"])])
        self.assertEqual((only["pairs"], only["bothForms"]), (0, 0))

    def test_fixed_grammar(self):
        from transfer.rule_check import results
        self.assertEqual(fingerprint(results()), fingerprint(read(HERE / "rules-summary.json")))

    def test_tampering(self):
        with TemporaryDirectory() as home:
            temp = Path(home)
            for name in ("manifest.json", "summary.json"):
                (temp / name).write_bytes((EVIDENCE / name).read_bytes())
            gen = read(EVIDENCE / "generations.json")
            gen[0]["raw"] += "!"
            new(temp / "generations.json", gen)
            with self.assertRaisesRegex(ValueError, "scores differ"):
                verify(temp)

    def test_full_replay_and_slot(self):
        self.assertNotIn("</script><b>", render({"label": "</script><b>"}))
        self.assertNotIn(SLOT, render({"demo": True}))
        data = payload()
        self.assertEqual(len(data["items"]), 32)
        count = 0
        for item in data["items"]:
            for mode in MODES:
                self.assertEqual(item["target"][mode], decide(item["worlds"], mode)["action"])
            for order in (0, 1):
                pair = [r for r in item["calls"] if r["arm"] in ("B", "B_prime") and r["order"] == order]
                self.assertEqual(len(pair), 2)
                for field in ("order", "menu", "program", "raw", "inputTokens", "outputTokens"):
                    self.assertEqual(pair[0][field], pair[1][field])
            count += sum(c["arm"] != "B_prime" for c in item["calls"])
        self.assertEqual(count, 160)
        with TemporaryDirectory() as home:
            path = Path(home) / "generated" / "demo.html"
            export(path)
            self.assertEqual(path.read_bytes(), (HERE / "demo.html").read_bytes())
            self.assertEqual(path.read_text(encoding="utf-8"), render(data))
            with self.assertRaises(FileExistsError):
                export(path)

    def test_alternate_reading_and_locks(self):
        reviewed = diagnostics()
        self.assertEqual(fingerprint(reviewed), fingerprint(read(HERE / "diagnostics.json")))
        for arm in ("A", "B", "B_prime", "C"):
            pair = reviewed["ordinary"][arm]
            self.assertEqual(pair["allowReservation"]["alwaysClarify"], 31)
            self.assertLessEqual(abs(pair["published"]["passed"] - pair["allowReservation"]["passed"]), 3)
            self.assertLessEqual(abs(pair["published"]["exact"] - pair["allowReservation"]["exact"]), 1)


if __name__ == "__main__":
    unittest.main()
