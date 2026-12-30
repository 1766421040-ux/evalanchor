#!/usr/bin/env python3
"""Build a deterministic source/evidence ZIP from an explicit project allowlist.

The packager never follows symlinks or reads excluded environment/key files.
It requires POSIX descriptor-relative file operations (macOS/Linux).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_policy import ROOT_FILES, DIRECTORIES, excluded, release_version

ARCHIVE_PREFIX = f"evalanchor-{release_version()}"
REQUIRED_EVIDENCE = frozenset({
    *{f"examples/jobshop/questions/{name}" for name in (
        "README.md", "audit.py", "bench.py", "demo.html", "export.py", "frontiers.json", "history.py",
        "planner.py", "protocol.json", "run.py", "solve.py", "summary.json", "template.html",
        "workshop.py")},
    *{f"examples/refund_audit/links/{name}" for name in (
        "README.md", "cache_check.py", "check_claims.py", "choices.py", "claims/confirmation.json",
        "claims/labels.json", "claims/lock.json", "claims/messages.json", "claims/pairs.json",
        "claims/plan.md", "claims/readers.json", "claims/submissions.json", "claims/summary.json",
        "data/cache.json", "data/candidates.json", "data/development.json", "data/external-ref.json",
        "data/labels.json", "data/locations.json", "data/pairs.json", "data/questions.json",
        "data/sources.json", "data/submissions.json", "data/summary.json", "demo.html", "export.py",
        "generate.py", "inputs.py", "lock.json", "measure.py", "menu_worker.py", "methods.py",
        "protocol.md", "sources.md", "template.html", "verify.py", "worker.py",
        "visibility.py", "visibility.md", "data/visibility.json")},
    "src/evalanchor/refund_coverage.py", "tests/test_refund_coverage.py",
    "src/evalanchor/refund_claims.py", "src/evalanchor/refund_links.py", "src/evalanchor/refund_review.py",
    "src/evalanchor/closeout.py", "src/evalanchor/templates/closeout.html",
    "docs/orderops-closeout.html", "docs/orderops-closeout.md", "docs/figures/orderops-closeout.png",
    "tests/test_refund_claims.py", "tests/test_refund_links.py", "tests/test_refund_audit.py",
    "tests/test_jobshop_questions.py", "tests/test_closeout.py",
    *{f"examples/jobshop/notices/{name}" for name in (
        "README.md", "analysis.py", "check_notices.py", "demo.html", "design.md", "engine.py",
        "evidence/generations.json", "evidence/manifest.json", "evidence/summary.json", "experiment.py",
        "export.py", "lock.json", "mlx_worker.py", "notices.json", "order_checks.py", "plan.json",
        "preview.png", "run.py", "solver.md", "template.html", "test_engine.py", "test_experiment.py",
        "test_probe.py", "test_replay.py", "test_rules.py", "test_transfer.py", "test_transfer_archive.py",
        "transfer/README.md", "transfer/blind_map.json", "transfer/check_blind.json",
        "transfer/contracts.py", "transfer/dataset-lock.json", "transfer/dataset.md", "transfer/demo.html",
        "transfer/design.json", "transfer/diagnostics.json", "transfer/evidence/generations.json",
        "transfer/evidence/manifest.json", "transfer/evidence/summary.json", "transfer/export_transfer.py",
        "transfer/fresh.json", "transfer/lock.json", "transfer/preview.png", "transfer/probe-lock.json",
        "transfer/probe.json", "transfer/probe.md", "transfer/probe.py", "transfer/probe/generations.json",
        "transfer/probe/manifest.json", "transfer/probe/summary.json", "transfer/reproduce.py",
        "transfer/review.json", "transfer/review_checks.py", "transfer/rule_check.py",
        "transfer/rules-summary.json", "transfer/rules.md", "transfer/rules.py", "transfer/study.py",
        "transfer/template.html", "transfer/verify_fresh.py")},
    *{f"examples/refund_audit/{name}" for name in (
        "README.md", "alignment.py", "audit.py", "batch/README.md", "batch/binding-lock.json",
        "batch/binding.md", "batch/binding.py", "batch/binding_score.py", "batch/canonical_ids.py",
        "batch/context-lock.json", "batch/context_inputs.py", "batch/context_scores.py", "batch/contexts.md",
        "batch/dataset.py", "batch/demo.html", "batch/design.md", "batch/diagnostics.py",
        "batch/evidence/binding/generations.json", "batch/evidence/binding/inputs.json",
        "batch/evidence/binding/manifest.json", "batch/evidence/binding/study.json",
        "batch/evidence/binding/summary.json", "batch/evidence/contexts/generations.json",
        "batch/evidence/contexts/inputs.json", "batch/evidence/contexts/manifest.json",
        "batch/evidence/contexts/summary.json", "batch/evidence/data.json",
        "batch/evidence/generations.json", "batch/evidence/manifest.json",
        "batch/evidence/message-summary.json", "batch/evidence/messages.json",
        "batch/evidence/reader-a.json", "batch/evidence/reader-b.json", "batch/evidence/rejections.json",
        "batch/evidence/rules.json", "batch/evidence/summary.json", "batch/export_batch.py",
        "batch/inference.py", "batch/interface.py", "batch/ledger.py", "batch/lock.json",
        "batch/message_review.py", "batch/preview.png", "batch/rejections.py", "batch/rubric.md",
        "batch/scan_batch.py", "batch/scope.py", "batch/score.py", "batch/sensitivity.py", "batch/swaps.md",
        "batch/template.html", "check_development.py", "claim.md", "claim.py", "collect.py", "demo.html",
        "evidence/audit.json", "evidence/reader-a.json", "evidence/reader-b.json", "evidence/summary.json",
        "export.py", "later.json", "lock.json", "metrics.py", "plan.json", "preview.png", "rubric.md",
        "scan.md", "scan.py", "sources.json", "template.html", "test_alignment.py", "test_archive.py",
        "test_batch.py", "test_batch_binding.py", "test_batch_diagnostics.py", "test_batch_release.py",
        "test_batch_scope.py", "test_claim.py", "test_panel.py", "test_scan.py", "test_transfer.py",
        "test_visible.py", "transfer/README.md", "transfer/amendment.json", "transfer/check.py",
        "transfer/demo.html", "transfer/design.md", "transfer/empty.py", "transfer/evidence/data.json",
        "transfer/evidence/generations.json", "transfer/evidence/manifest.json",
        "transfer/evidence/reader-a.json", "transfer/evidence/reader-b.json",
        "transfer/evidence/summary.json", "transfer/evidence/versions.json", "transfer/export_transfer.py",
        "transfer/fetch.py", "transfer/lock.json", "transfer/measure.py", "transfer/preview.png",
        "transfer/selection.json", "transfer/sources.json", "transfer/template.html", "transfer/versions.py",
        "visible/README.md", "visible/amendment.json", "visible/design.json", "visible/evidence/data.json",
        "visible/evidence/generations.json", "visible/evidence/manifest.json",
        "visible/evidence/reader-a.json", "visible/evidence/reader-b.json", "visible/evidence/routed.json",
        "visible/evidence/summary.json", "visible/fetch_later.py", "visible/interface.py",
        "visible/lock.json", "visible/panel.py", "visible/reroute.py", "visible/review.py",
        "visible/run_visible.py", "visible/score_visible.py", "visible/section.html")},
    *{f"examples/jobshop/{name}" for name in (
        "README.md", "run.py", "cases.py", "checked.py", "jobshop.py", "oracle.py", "selftest.py",
        "benchmark.py", "harness.py", "ablation.py", "example.json", "protocol.json", "protocol2.json",
        "demo/index.html", "demo/preview.png", "demo/verify.py", "data/results.json", "data/timing_summary.json",
        "optional_cp/README.md", "optional_cp/audit_selftest.py", "optional_cp/check.py", "optional_cp/cp_cost.py",
        "optional_cp/cp_protocol.json", "optional_cp/independent.json", "optional_cp/requirements-tested.txt",
        "optional_cp/requirements.txt", "optional_cp/evidence/outcomes.json", "optional_cp/evidence/report.json",
        "optional_cp/evidence/timings.json", "optional_cp/evidence/manifest.json")},
    *{f"examples/jobshop/{stage}/{item}.json" for stage in ("data", "followup")
      for item in ("cases", "timings", "summary", "manifest")},
    "src/evalanchor/pairing.py", "src/evalanchor/pairing_cli.py", "src/evalanchor/templates/pairing.html",
    "docs/repeat-pairing.md", "docs/repeat-pairing.html", "docs/preview.png", "artifacts/repeat-pairing/summary.json",
    "scripts/verify_pairing.py", "tests/test_pairing.py",
    "scripts/verify_v4.py", "src/evalanchor/reliability.py", "src/evalanchor/repeat_sources.py",
    "src/evalanchor/refund_evidence.py", "src/evalanchor/repeat_cli.py", "src/evalanchor/templates/reliability.html", "docs/reliability.md",
    *{f"artifacts/reliability-v0.4/{name}.json"
      for name in ("sources", "summary", "airline", "retail", "telecom", "schedule", "transfer")},
    "scripts/verify_v3.py", "scripts/build_upgrade_examples.py",
    "src/evalanchor/upgrade.py", "src/evalanchor/campaign.py",
    "artifacts/upgrade-v0.3/index.json",
    *{f"artifacts/upgrade-v0.3/{name}.{suffix}"
      for name in ("blocked-family", "expensive-quality", "bounded-cost-tradeoff", "development-insufficient")
      for suffix in ("json", "md")},
    "src/evalanchor/__init__.py",
    "examples/integrations/verified/receipt.json",
    "examples/integrations/verified/inspect/verified.eval",
    "examples/integrations/verified/inspect/imported-run.json",
    "examples/integrations/verified/promptfoo/results.json",
    "examples/integrations/verified/promptfoo/imported-run.json",
    "artifacts/local-qwen-final/run.json",
    "artifacts/local-qwen-final/suite.json",
    "artifacts/local-qwen-final/target.json",
    "artifacts/demo/comparison-candidate.json",
    "artifacts/demo/comparison-fixed.json",
    "artifacts/ui-verification.json",
    "artifacts/openai-preflight.json",
    "artifacts/openai-luna-smoke/run.json",
    "artifacts/openai-luna-smoke/smoke-summary.json",
    "artifacts/openai-luna-smoke/comparison-qwen-luna.json",
    "artifacts/openai-luna-smoke/index.html",
    "docs/figures/overview.jpg",
    "docs/figures/orderops-review.png",
    "docs/figures/orderops-results.png",
    "docs/figures/orderops-results.pdf",
    "docs/figures/orderops-results.metadata.json",
    "src/evalanchor/workbench.py",
    "src/evalanchor/templates/workbench.html",
    "scripts/verify_v2.py",
    "scripts/restore_evidence.py",
    "scripts/build_evidence_bundle.py",
    "scripts/check_horizon_budget.py",
    "scripts/summarize_orderops_results.py",
    "scripts/plot_orderops_results.py",
    "evidence/manifest.json",
    "docs/product-goal.md",
    "docs/orderops-data-card.md",
    "docs/v2-experiment-design.md",
    "docs/reproducibility.md",
    "docs/orderops-results.md",
    "examples/orderops/benchmark.json",
    "examples/orderops/configs.json",
    "artifacts/orderops-v2/campaign-budget.json",
    "artifacts/orderops-v2/frozen-protocol.json",
    "artifacts/orderops-v2/horizon-comparison.json",
    "artifacts/orderops-v2/pricing-verification.json",
    "artifacts/orderops-v2/horizon-start-check.json",
    "artifacts/orderops-v2/preregistration-amendment-resource-horizon.json",
    "artifacts/orderops-v2/results-summary.json",
    "artifacts/orderops-v2/failure-details.json",
    "artifacts/orderops-v2/failure-details.csv",
    *{f"experiments/{identity}/{name}" for identity in ("pilot-v2", "dev-v2", "dev-terminal-v2", "test-v2", "test-long-v2")
      for name in ("experiment.json", "analysis.json", "budget-receipt.json")},
})
FIXED_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


class PackagingError(ValueError):
    pass


def archive_name(relative: str | PurePosixPath) -> str:
    """Return a portable ZIP member name, rejecting traversal and drive syntax."""
    value = str(relative)
    parts = value.split("/")
    if not value or "\\" in value or "\x00" in value or ":" in value or any(p in {"", ".", ".."} for p in parts):
        raise PackagingError("Unsafe archive member path")
    if PurePosixPath(value).is_absolute():
        raise PackagingError("Archive member must be relative")
    return f"{ARCHIVE_PREFIX}/{value}"


def _zip_info(relative: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(archive_name(relative), date_time=FIXED_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    mode = 0o755 if relative.endswith(".sh") else 0o644
    info.external_attr = (stat.S_IFREG | mode) << 16
    return info


def _walk_archive(archive: zipfile.ZipFile, directory_fd: int, prefix: PurePosixPath, records: list[dict]) -> None:
    # Every directory and file is opened relative to an already held descriptor.
    # O_NOFOLLOW prevents a race from turning an allowed path into a symlink to
    # an excluded credential file between directory listing and opening it.
    with os.scandir(directory_fd) as scan:
        names = sorted(entry.name for entry in scan)
    for name in names:
        relative = prefix / name
        if not prefix.parts and name not in ROOT_FILES and name not in DIRECTORIES:
            continue
        if excluded(relative):
            continue
        archive_name(relative)
        metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        if stat.S_ISLNK(metadata.st_mode):
            raise PackagingError(f"Symlink refused: {relative}")
        if stat.S_ISDIR(metadata.st_mode):
            if not prefix.parts and name not in DIRECTORIES:
                raise PackagingError(f"Expected a root file: {relative}")
            child_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
            try:
                _walk_archive(archive, child_fd, relative, records)
            finally:
                os.close(child_fd)
        elif stat.S_ISREG(metadata.st_mode):
            if relative.parts[0] == "experiments" and len(relative.parts) != 3:
                continue
            if not prefix.parts and name not in ROOT_FILES:
                raise PackagingError(f"Expected an allowed directory: {relative}")
            file_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
            try:
                before = os.fstat(file_fd)
                if not stat.S_ISREG(before.st_mode):
                    raise PackagingError(f"Non-regular file refused: {relative}")
                digest = hashlib.sha256()
                size = 0
                with archive.open(_zip_info(str(relative)), mode="w") as output:
                    while chunk := os.read(file_fd, 1024 * 1024):
                        output.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                after = os.fstat(file_fd)
                if size != before.st_size or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns:
                    raise PackagingError(f"File changed during packaging: {relative}")
                records.append({"path": str(relative), "bytes": size, "sha256": digest.hexdigest()})
            finally:
                os.close(file_fd)
        else:
            raise PackagingError(f"Special file refused: {relative}")


def build_release(root: str | Path, destination: str | Path | None = None, *, required_evidence=REQUIRED_EVIDENCE) -> dict:
    """Package one source tree, verify mandatory evidence, atomically publish ZIP.

    The explicit ``required_evidence`` hook supports small fixture trees in tests;
    the CLI always enforces the real deliverable set. Existing ZIPs are refused.
    """
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise PackagingError("Project root must be an existing non-symlink directory")
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise PackagingError("Safe packaging requires POSIX descriptor-relative file operations")
    dist = root / "dist"
    if dist.is_symlink():
        raise PackagingError("Release dist directory must not be a symlink")
    dist.mkdir(exist_ok=True)
    target = Path(destination).absolute() if destination is not None else dist / f"{ARCHIVE_PREFIX}.zip"
    if target.parent.resolve() != dist.resolve() or target.name != Path(target.name).name or target.suffix != ".zip":
        raise PackagingError("Release destination must be a ZIP directly inside project dist/")
    if target.exists() or target.is_symlink():
        raise PackagingError("Release destination already exists; use a new ZIP filename")
    required = set(ROOT_FILES) | {str(p) for p in required_evidence}
    for name in required:
        archive_name(name)
    root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    temp_fd, temp_name = tempfile.mkstemp(prefix=".release-", suffix=".tmp", dir=dist)
    os.close(temp_fd)
    temp_path = Path(temp_name)
    records: list[dict] = []
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9, strict_timestamps=True) as archive:
            _walk_archive(archive, root_fd, PurePosixPath(), records)
            missing = sorted(required - {record["path"] for record in records})
            if missing:
                raise PackagingError("Required source/evidence missing: " + ", ".join(missing))
            manifest = {"schema_version": 1, "archive_prefix": ARCHIVE_PREFIX, "files": sorted(records, key=lambda r: r["path"]), "note": "SHA256 binds included bytes; no claim of model-generation authenticity. v1 evidence and v2 raw experiment/analysis/budget exports are retained. Environment files, keys, dependencies, model weights, redundant calls caches, databases and nested release archives are excluded."}
            archive.writestr(_zip_info("RELEASE_MANIFEST.json"), json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n")
        # Publish with exclusive creation. Never overwrite an existing release.
        os.link(temp_path, target)
        temp_path.unlink()
        digest = hashlib.sha256()
        with target.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return {"path": str(target), "file_count": len(records) + 1, "source_evidence_file_count": len(records), "uncompressed_bytes": sum(r["bytes"] for r in records), "zip_bytes": target.stat().st_size, "sha256": digest.hexdigest()}
    finally:
        os.close(root_fd)
        if temp_path.exists():
            temp_path.unlink()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--name", default=f"{ARCHIVE_PREFIX}.zip", help="ZIP filename inside project dist/")
    args = parser.parse_args(argv)
    if args.name != Path(args.name).name or "/" in args.name or "\\" in args.name:
        raise PackagingError("--name must be a plain ZIP filename")
    result = build_release(args.root, args.root / "dist" / args.name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (PackagingError, OSError) as exc:
        raise SystemExit(str(exc)) from None
