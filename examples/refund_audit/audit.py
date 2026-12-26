"""Replay the published audit, optionally checking upstream files. No inference required."""
from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import urllib.error
import urllib.request

from collect import HERE, canonical, collect, fingerprint, freeze, locked, new, read_json, require, sources
from metrics import report

EVIDENCE = HERE / "evidence"
GITHUB = "https://raw.githubusercontent.com/sierra-research/tau2-bench/1b67be7813943253b9f3c12620507d961087ec2c/"
HF = "https://huggingface.co/datasets/changdae/tau2-uq-artifacts/resolve/30101eb91ab7d8c6e52b2d41c7fc6bd7c17c3180/"


def fetch(folder):
    """Optional download to an explicit local directory. Never send credentials or modify an existing file."""
    locked()
    folder.mkdir(parents=True, exist_ok=True)
    for spec in sources():
        url, size, name = spec["url"], spec["bytes"], spec["file"]
        require(url.startswith((GITHUB, HF)) and url.endswith("/" + name)
                and 0 < size <= 20_000_000, "Unexpected public artifact")
        dest = folder / name
        if dest.exists():
            require(dest.is_file() and not dest.is_symlink() and dest.stat().st_size == size
                    and sha256(dest.read_bytes()).hexdigest() == spec["sha256"], "Refusing to overwrite " + name)
            continue
        urls = [url]
        if url.startswith(GITHUB):
            require(re.fullmatch("[a-f0-9]{40}", spec["gitBlob"]), "Missing Git blob")
            urls.append("https://api.github.com/repos/sierra-research/tau2-bench/git/blobs/" + spec["gitBlob"])
        success = False
        for src in urls:
            try:
                request = urllib.request.Request(src, headers={"Accept": "application/vnd.github.raw+json"}
                                                  if src != url else {})
                with urllib.request.urlopen(request, timeout=90) as response:
                    body = response.read(size * 2 + 65536)
                if len(body) != size and src != url:
                    body = base64.b64decode(json.loads(body)["content"])
                if len(body) == size and sha256(body).hexdigest() == spec["sha256"]:
                    with dest.open("xb") as out:
                        out.write(body)
                    success = True
                    break
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
                continue
        require(success, "Could not verify " + name + ". See sources.json for the pinned URL and SHA-256.")
        print("Verified", name)


def review_files(folder):
    return [read_json(folder / f"reader-{who}.json") for who in ("a", "b")]


def recompute(folder):
    return {"lock": locked(), **report(read_json(folder / "audit.json"), *review_files(folder))}


def verify(folder=EVIDENCE, originals=None):
    expected = read_json(folder / "summary.json")
    require(fingerprint(recompute(folder)) == fingerprint(expected), "Audit or text review differs")
    if originals is not None:
        rebuilt, _ = collect(originals)
        require(fingerprint(rebuilt) == expected["auditSha256"], "Upstream reconstruction differs")
    return expected


def prepare(folder, originals, packet):
    before = locked()
    require(not folder.exists() and not packet.exists(), "Only create new results and packets")
    output, private = collect(originals)
    require(locked() == before, "Source changed during extraction")
    folder.mkdir(parents=True, exist_ok=False)
    new(folder / "audit.json", output)
    packet.parent.mkdir(parents=True, exist_ok=True)
    with packet.open("x", encoding="utf-8") as stream:
        for row in private:
            print(canonical(row), file=stream)
    print("Local-only review items:", len(private))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("freeze").add_argument("--output", type=Path, required=True)
    modes.add_parser("fetch").add_argument("--originals", type=Path, required=True)
    cmd = modes.add_parser("prepare")
    cmd.add_argument("--originals", type=Path, required=True)
    cmd.add_argument("--folder", type=Path, required=True)
    cmd.add_argument("--packet", type=Path, required=True)
    modes.add_parser("score").add_argument("--folder", type=Path, required=True)
    cmd = modes.add_parser("verify")
    cmd.add_argument("--folder", type=Path, default=EVIDENCE)
    cmd.add_argument("--originals", type=Path)
    args = parser.parse_args()
    if args.mode == "freeze":
        freeze(args.output)
    elif args.mode == "fetch":
        fetch(args.originals)
    elif args.mode == "prepare":
        prepare(args.folder, args.originals, args.packet)
    elif args.mode == "score":
        new(args.folder / "summary.json", recompute(args.folder))
    else:
        summary = verify(args.folder, args.originals)
        print("Checked raw source bytes and rebuilt candidate links." if args.originals
              else "Offline verification of archived numbers and reader labels only.")
        for panel, data in summary["panels"].items():
            print(panel, "runs", data["runs"], "linked replies", data["linkedReplies"],
                  "supported amounts", data["textStatus"]["supported"])


if __name__ == "__main__":
    main()
