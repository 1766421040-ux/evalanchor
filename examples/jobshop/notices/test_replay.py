"""Replay checks, including objective-specific decisions for every possible set."""
import json
from pathlib import Path
import tempfile
import unittest

from run import EVIDENCE
from export import SLOT, export, payload, render, solutions


class Replay(unittest.TestCase):
    def test_no_markup_from_data(self):
        page = render({"answer": "</script><b>"})
        self.assertNotIn("</script><b>", page)
        self.assertNotIn(SLOT, page)
        self.assertIn("\\u003c/script>", page)

    def test_reference(self):
        table = solutions()
        self.assertEqual(len(table), 255)
        self.assertEqual([table[k]["minimum"] for k in ("1", "6", "1,6")], [12, 12, 14])
        self.assertEqual([table["1,2"][k] for k in ("optimal", "due13", "due12")],
                         ["clarify", "commit", "clarify"])
        self.assertEqual([table["4,5,7"][k] for k in ("due13", "due12")], ["escalate", "escalate"])

    def test_archived_view(self):
        data = payload()
        baseline = json.loads((EVIDENCE / "summary.json").read_bytes())["test"]
        self.assertEqual(len(data["items"]), 48)
        self.assertEqual(len({row["pair"] for row in data["items"]}), 24)
        self.assertTrue(all(row["id"].startswith("n") for row in data["items"]))
        for view in ("intervals", "derived"):
            matches = sum(all(c["pred"] == row["worlds"] for c in row["calls"] if c["view"] == view)
                          for row in data["items"])
            self.assertEqual(matches, baseline[view]["bothOrdersExact"])
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "output" / "demo.html"
            export(path)
            self.assertEqual(path.read_text(encoding="utf-8"), render(data))
            self.assertEqual(path.read_bytes(), (EVIDENCE.parent / 'demo.html').read_bytes())
            with self.assertRaises(FileExistsError):
                export(path)


if __name__ == "__main__":
    unittest.main()
