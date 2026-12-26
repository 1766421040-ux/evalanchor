"""Keep the optional job-shop example runnable with no solver dependency in core CI."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).parents[1] / "examples" / "jobshop"


def read(relative):
    return json.loads((ROOT / relative).read_bytes())


@pytest.mark.parametrize("script", ["selftest.py", "run.py", "ablation.py"])
def test_scheduling_replay(script, tmp_path):
    subprocess.run([sys.executable, "-B", str(ROOT / script)],
                   cwd=tmp_path, check=True, timeout=120)


def test_frozen_schedule_and_solver_sensitivity():
    # Check provenance and archived claims here. A fresh CP-SAT run is optional.
    for section in ("sources", "evidence"):
        manifest = read("optional_cp/evidence/manifest.json")[section]
        base = ROOT / "optional_cp"
        if section == "evidence":
            base = base / "evidence"
        assert manifest
        for name, digest in manifest.items():
            assert name == Path(name).name
            assert sha256((base / name).read_bytes()).hexdigest() == digest
    for name, digest in read("optional_cp/cp_protocol.json")["inputs"].items():
        path = (ROOT / name).resolve()
        assert path.is_relative_to(ROOT.resolve())
        assert sha256(path.read_bytes()).hexdigest() == digest
    ev = read("data/summary.json")["evaluation"]["policies"]
    assert ev["feasibility"]["suboptimal"] == 100
    report = read("optional_cp/evidence/report.json")
    for policy, calls in (("resolve", 576), ("certificate", 362)):
        for recorded in (ev[policy], report["scores"][policy]):
            assert recorded["optimal"] == recorded["feasible"] == 432
            assert recorded["exhausted"] == 48 and recorded["illegal_writes"] == 0
            assert recorded["solves"] == calls
    assert read("optional_cp/independent.json")["proven_optima"] == 455


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is optional")
def test_browser_enumeration_and_objective_changes(tmp_path):
    subprocess.run([sys.executable, "-B", str(ROOT / "demo/verify.py")],
                   cwd=tmp_path, check=True, timeout=30)


@pytest.mark.parametrize("argv", [
    ("check_notices.py",),
    ("run.py", "verify"),
    ("transfer/verify_fresh.py",),
    ("transfer/reproduce.py", "verify"),
    ("transfer/probe.py", "verify"),
    ("-m", "unittest", "discover", "-s", str(ROOT / "notices")),
])
def test_ambiguous_outage_notices(argv, tmp_path):
    if argv[0].endswith(".py"):
        argv = (str(ROOT / "notices" / argv[0]), *argv[1:])
    subprocess.run([sys.executable, "-B", *argv], cwd=tmp_path, check=True, timeout=60)


def test_notice_export_offline(tmp_path):
    page = tmp_path / "replay.html"
    subprocess.run([sys.executable, "-B", str(ROOT / "notices" / "export.py"), "--output", str(page)],
                   cwd=tmp_path, check=True, timeout=60)
    content = page.read_text(encoding="utf-8")
    raw = content.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    replay = json.loads(raw)
    assert len(replay["items"]) == 48 and len(replay["solutions"]) == 255
    assert sum(len(i["calls"]) for i in replay["items"]) == 192


def test_transfer_export_offline(tmp_path):
    transfer = ROOT / "notices" / "transfer"
    page = tmp_path / "transfer.html"
    subprocess.run([sys.executable, "-B", str(transfer / "export_transfer.py"), "--output", str(page)],
                   cwd=tmp_path, check=True, timeout=60)
    assert page.read_bytes() == (transfer / "demo.html").read_bytes()
    raw = page.read_text(encoding="utf-8").split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    data = json.loads(raw)
    assert len(data["items"]) == 32
    assert sum(len(i["calls"]) for i in data["items"]) == 224
    assert sum(c["arm"] != "B_prime" for i in data["items"] for c in i["calls"]) == 160
