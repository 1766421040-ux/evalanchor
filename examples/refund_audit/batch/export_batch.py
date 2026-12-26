"""Export only the numeric results of the verified multi-booking audit."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.binding_score import verify as verify_binding
from batch.dataset import all_sources, sources
from batch.context_scores import verify
from batch.message_review import verify as verify_scanner
from batch.score import EVIDENCE, HERE
from collect import read_json, require

MARKER = "__BATCH_EVIDENCE__"
FIELDS = ("source", "index", "task", "reward", "reply", "key", "mention", "named", "reference",
          "answers", "tokens", "lookup", "canonical", "body")


def payload(rows, files):
    """Do not copy a raw reply, a reading packet, a model output or an identifier."""
    items = []
    for row in rows:
        item = {k: row[k] for k in FIELDS}
        item["badFormat"] = {method: "format" in errors for method, errors in row["errors"].items()}
        item["proofs"] = [{k: proof[k] for k in ("operation", "read", "write", "cents")} for proof in row["proofs"]]
        edit = row.get("edited")
        if edit is not None:
            item["edited"] = {"positions": [j + 1 for j in edit["pair"]],
                              "values": {m: edit["methods"][m]["values"] for m in ("P","K")},
                              "rejected": {m: "format" in edit["methods"][m]["errors"] for m in ("P","K")}}
        items.append(item)
    manifest = []
    for period, specs in (("prior", all_sources()), ("later", sources())):
        require({x["name"] for x in specs} == set(files[period]), "Unexpected source list")
        for spec in specs:
            name = spec["name"]
            info = files[period][name]
            manifest.append({"source": name, "url": spec["url"], "period": period,
                             "runs": info["runs"], "eligible": len(info["groups"]),
                             "excluded": sum(info["excluded"].values()),
                             "unsupported": info["states"].get("invalidProtocol", 0),
                             "empty": info["states"].get("empty", 0)})
    require(sum(f["eligible"] for f in manifest) == len(items), "Missing groups")
    return {"files": manifest, "rows": items}


def all_rows(folder=EVIDENCE):
    records = verify(folder)
    edits = {r["key"]:r for r in verify_binding(folder)["records"]}
    for row in records:
        row["edited"] = edits.get(row["key"])
    for row, repaired in zip(records, verify_scanner(folder), strict=True):
        require(row["key"] == repaired["key"], "Different groups")
        row["answers"]["scanner"] = repaired["answers"]["scanner"]
        row["body"] = repaired["body"]
    return records


def render(folder=EVIDENCE):
    fields = payload(all_rows(folder), read_json(folder / "data.json")["files"])
    src = (HERE / "template.html").read_text(encoding="utf-8")
    require(src.count(MARKER) == 1, "Expected a single data slot")
    # Ordering of the methods and of the source files is intentional.
    data = json.dumps(fields, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
    return src.replace(MARKER, data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    body = render().encode("utf-8")
    if args.output:
        with args.output.open("xb") as dest:
            dest.write(body)
    else:
        require(body == (HERE / "demo.html").read_bytes(), "Offline viewer changed")
        print("Verified multi-booking viewer.")
