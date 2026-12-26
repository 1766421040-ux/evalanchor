"""Optionally fetch two pinned, public files for the final-answer study only."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visible.panel import all_sources
from visible.run_visible import locked
from collect import read_artifact, require

ALLOWED = (
    "https://raw.githubusercontent.com/sierra-research/tau2-bench/70e700cb117905f36ac058a9da10d29420e679b3/",
    "https://huggingface.co/datasets/mindbomber/aana-tau2-bench-gpt41mini-1trial/resolve/90b6a6574253cac3b7173a7299642004df056223/",
)


def fetch(folder):
    locked()
    folder.mkdir(parents=True, exist_ok=True)
    for spec in all_sources()[-2:]:
        dest = folder / spec["file"]
        url, size = spec["url"], spec["bytes"]
        require(url.startswith(ALLOWED) and url.endswith("/" + dest.name)
                and 0 < size < 20_000_000, "Unrecognized source")
        require(not dest.is_symlink(), "Cannot reuse symlink")
        if not dest.exists():
            with urllib.request.urlopen(url, timeout=90) as response:
                data = response.read(size + 1)
            require(len(data) == size and sha256(data).hexdigest() == spec["sha256"],
                    "Wrong size or checksum. Check later.json for the original URL.")
            with dest.open("xb") as stream:
                stream.write(data)
        read_artifact(folder, spec)
        print("Verified", spec["name"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, required=True)
    fetch(parser.parse_args().originals)
