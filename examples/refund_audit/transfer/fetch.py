"""Verify local copies or download the eight public artifacts. No credentials needed."""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
from http.client import HTTPException
from pathlib import Path
import re
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transfer.check import seal, sources
from collect import require

RAW = "https://raw.githubusercontent.com/sierra-research/tau2-bench/2f6c259b85fb6ced67f75ed3d0f8becae6d3dea6/web/leaderboard/public/submissions/"
BLOBS = "https://api.github.com/repos/sierra-research/tau2-bench/git/blobs/"
BLOCK = 4 * 1024 * 1024


def identity(data, spec):
    # The Git object ID identifies the pinned tree entry. SHA-256 checks file contents again.
    return (len(data) == spec["bytes"] and sha256(data).hexdigest() == spec["sha256"] and
            sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest() == spec["gitBlob"])


def download(spec):
    size = spec["bytes"]
    api = BLOBS + spec["gitBlob"]
    for url, split in ((spec["url"], False), (api, False), (api, True)):
        parts = []
        block = BLOCK if split else size
        for start in range(0, size, block):
            stop = min(size, start + block) - 1
            headers = {"Accept": "application/vnd.github.raw+json"} if url == api else {}
            if split:
                headers["Range"] = f"bytes={start}-{stop}"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=90) as res:
                    if split and (res.status != 206 or
                                  res.headers.get("Content-Range") != f"bytes {start}-{stop}/{size}"):
                        break
                    body = res.read(stop - start + 2)
                if len(body) != stop - start + 1:
                    break
                parts.append(body)
            except (OSError, HTTPException):
                break
        else:
            data = b"".join(parts)
            if identity(data, spec):
                return data
    raise ValueError("Could not verify this public file. See sources.json for its pinned URL and digest.")


def fetch(folder):
    seal()
    folder.mkdir(exist_ok=True, parents=True)
    for entry in sources():
        filename = entry["file"]
        require(re.fullmatch("[a-zA-Z0-9._-]+[.]json", filename) and entry["url"] ==
                RAW + entry["name"] + "/trajectories/" + filename
                and re.fullmatch("[0-9a-f]{40}", entry["gitBlob"]) and 0 < entry["bytes"] < 40_000_000,
                "Changed public file identity")
        path = folder / filename
        require(not path.is_symlink(), "Refusing symlink")
        if path.exists():
            require(path.is_file() and path.stat().st_size == entry["bytes"]
                    and identity(path.read_bytes(), entry), "Refusing to replace an existing file")
        else:
            content = download(entry)
            with path.open("xb") as stream:
                stream.write(content)
        print("Verified", entry["name"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    fetch(parser.parse_args().originals)
