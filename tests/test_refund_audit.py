"""Exercise the optional refund audit as a user would. No downloads or model calls."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1] / "examples" / "refund_audit"


@pytest.mark.parametrize("command", [
    ("audit.py", "verify"),
    ("visible/run_visible.py", "verify"),
    ("visible/reroute.py", "verify"),
    ("visible/review.py",),
    ("transfer/check.py", "verify"),
    ("transfer/versions.py",),
    ("transfer/export_transfer.py",),
    ("batch/score.py", "verify"),
    ("batch/context_scores.py", "verify"),
    ("batch/sensitivity.py", "--period", "later"),
    ("batch/export_batch.py",),
    ("batch/binding_score.py", "verify"),
    ("batch/diagnostics.py",),
    ("batch/rejections.py", "verify"),
    ("batch/message_review.py", "verify"),
    ("links/verify.py",),
    ("links/cache_check.py",),
    ("links/check_claims.py",),
    ("links/visibility.py",),
    ("links/visibility.py", "--case", "e0004"),
    ("export.py", "--check", str(ROOT / "demo.html")),
    ("-m", "unittest", "discover", "-s", str(ROOT)),
])
def test_offline_evidence(command, tmp_path):
    if command[0].endswith(".py"):
        command = (str(ROOT / command[0]), *command[1:])
    subprocess.run([sys.executable, "-B", *command], cwd=tmp_path, check=True, timeout=90)


def test_reproducible_offline_viewer(tmp_path):
    dest = tmp_path / "viewer.html"
    args = [sys.executable, "-B", str(ROOT / "export.py"), "--output", str(dest)]
    subprocess.run(args, cwd=tmp_path, check=True, timeout=60)
    assert dest.read_bytes() == (ROOT / "demo.html").read_bytes()
    src = dest.read_text(encoding="utf-8")
    data = json.loads(src.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0])
    assert sum(len(f["runs"]) for f in data["audit"]["files"]) == 1350
    assert data["summary"]["panels"]["external"]["original"]["runs"] == 11
    assert len(data["a"]) == len(data["b"]) == 288
    assert "__REFUND_AUDIT__" not in src and "__VISIBLE_STUDY__" not in src
    assert '"_text":' not in src and '"payment_history":' not in src
    assert subprocess.run(args, cwd=tmp_path, capture_output=True, timeout=60).returncode != 0
    assert dest.read_bytes() == (ROOT / "demo.html").read_bytes()


def test_reproducible_booking_comparison(tmp_path):
    source = ROOT / "links"
    copy = tmp_path / "pairs.html"
    cmd = [sys.executable, "-B", str(source / "export.py"), "--output", str(copy)]
    subprocess.run(cmd, cwd=tmp_path, check=True, timeout=60)
    assert copy.read_bytes() == (source / "demo.html").read_bytes()
    assert "__SYNTHETIC_PAIRS__" not in copy.read_text(encoding="utf-8")
    assert subprocess.run(cmd, cwd=tmp_path, capture_output=True, timeout=60).returncode != 0
    assert copy.read_bytes() == (source / "demo.html").read_bytes()
