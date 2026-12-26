"""Export the verified audit and answer-only study as a self-contained, read-only viewer."""
import argparse
from pathlib import Path

from audit import EVIDENCE, review_files, verify
from visible.review import payload
from collect import HERE, canonical, read_json, require, sources


def render():
    summary = verify()
    a, b = review_files(EVIDENCE)
    data = {"sources": sources(), "audit": read_json(EVIDENCE / "audit.json"),
            "a": a, "b": b, "summary": summary}
    template = (HERE / "template.html").read_text(encoding="utf-8")
    section = (HERE / "visible/section.html").read_text(encoding="utf-8")
    require(template.count("__VISIBLE_SECTION__") == 1, "Expected one visible study")
    template = template.replace("__VISIBLE_SECTION__", section)
    for marker, value in (("__REFUND_AUDIT__", data), ("__VISIBLE_STUDY__", payload())):
        require(template.count(marker) == 1, "Expected one data slot")
        template = template.replace(marker, canonical(value).replace("<", "\\u003c"))
    return template


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_mutually_exclusive_group(required=True)
    cmd.add_argument("--output", type=Path)
    cmd.add_argument("--check", type=Path)
    args = parser.parse_args()
    data = render().encode("utf-8")
    if args.check is not None:
        require(args.check.read_bytes() == data, "Viewer does not match the evidence")
    else:
        with args.output.open("xb") as stream:
            stream.write(data)


if __name__ == "__main__":
    main()
