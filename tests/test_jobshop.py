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
