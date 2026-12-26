"""Build an entirely offline walkthrough. Keep text, booking IDs and names out of the viewer."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collect import canonical, require, read_json
from transfer.versions import ARCHIVE, by_version
from transfer.check import HERE, EVIDENCE, review_files, sources
from transfer.measure import reconstruct


def render():
    versions = read_json(ARCHIVE)
    grouping = versions["metadata"]
    require(canonical(by_version(grouping)) == canonical(versions["scores"]), "Version scores differ")
    data = read_json(EVIDENCE / "data.json")
    events, _ = reconstruct(data, read_json(EVIDENCE / "generations.json"), review_files(EVIDENCE))
    report = read_json(EVIDENCE / "summary.json")
    inputs = {u["key"]: u["prices"] for u in data["units"]}
    by_group = {x["name"]: i for i, x in enumerate(sources())}
    versions_by_id = {k: "main" if v == grouping["modalDigest"] else "alternate"
                      for k, v in grouping["current"].items()}
    groups = [{"label": "全部 8 份提交", "value": "all", "stats": report["all"],
               "runs": sum(s["runs"] for s in data["files"].values())}]
    for k, stats in versions["scores"].items():
        common = k == grouping["modalDigest"]
        groups.append({"label": "同版题目 · 7 份" if common else "另一版题目 · 1 份",
                       "value": "main" if common else "alternate", "stats": stats, "runs": stats["runs"]})
    for k, i in by_group.items():
        groups.append({"label": k.split("_sierra_")[0], "value": str(i),
                       "stats": report["byFile"][k], "runs": data["files"][k]["runs"]})
    viewer = {"groups": groups, "versions": versions_by_id, "names": by_group,
              "example": grouping["example"][0], "links": {s["name"]: s["url"] for s in sources()},
              "events": [{**e, "prices": inputs[e["key"]]} for e in events]}
    template = (HERE / "template.html").read_text(encoding="utf-8")
    require(template.count("__RELEASE__") == 1, "Expected one slot")
    return template.replace("__RELEASE__", canonical(viewer).replace("<", "\\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = render().encode("utf-8")
    if args.output:
        with args.output.open("xb") as out:
            out.write(data)
    else:
        require((HERE / "demo.html").read_bytes() == data, "Published walkthrough changed")
        print("Rebuilt and verified the offline walkthrough.")
