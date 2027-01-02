"""A bundle's snapshot stamp must not precede the ledger row it bundles."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_version_snapshot_follows_the_ledger_row_it_bundles_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _round(tmp_path: Path, version="v010", run="120000", manifest=None, row=None) -> Path:
    bundle = tmp_path / "benchmarks" / "results" / "versions" / version
    bundle.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        text = manifest if isinstance(manifest, str) else json.dumps(manifest)
        (bundle / "manifest.json").write_text(text, encoding="utf-8")
    if row is not None:
        text = row if isinstance(row, str) else json.dumps(row)
        (ledger / f"{run}.json").write_text(text, encoding="utf-8")
    return tmp_path


GOOD = {"version": "v010", "run_id": "120000", "snapshot_at": "2026-12-01T10:00:05+0800"}


def test_a_snapshot_after_its_row_is_green(checked, tmp_path):
    _round(tmp_path, manifest=GOOD, row={"created_at": "2026-12-01T10:00:00+0800"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_snapshot_stamped_at_the_row_is_green(checked, tmp_path):
    _round(tmp_path, manifest=GOOD, row={"created_at": "2026-12-01T10:00:05+0800"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_snapshot_before_its_row_is_reported(checked, tmp_path):
    _round(tmp_path, manifest=GOOD, row={"created_at": "2026-12-01T10:00:06+0800"})
    findings = checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path)
    assert len(findings) == 1
    assert "v010" in findings[0] and "2026-12-01T10:00:05+0800" in findings[0]


def test_the_finding_names_the_row_stamp_it_was_read_against(checked, tmp_path):
    _round(tmp_path, manifest=GOOD, row={"created_at": "2026-12-01T11:00:00+0800"})
    findings = checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path)
    assert "2026-12-01T11:00:00+0800" in findings[0]


def test_the_version_falls_back_to_the_directory_name(checked, tmp_path):
    manifest = {"run_id": "120000", "snapshot_at": "2026-12-01T10:00:05+0800"}
    _round(tmp_path, manifest=manifest, row={"created_at": "2026-12-01T10:00:06+0800"})
    findings = checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path)
    assert "versions/v010/" in findings[0]


def test_a_manifest_without_a_snapshot_is_not_judged(checked, tmp_path):
    manifest = {"version": "v010", "run_id": "120000"}
    _round(tmp_path, manifest=manifest, row={"created_at": "2026-12-01T23:00:00+0800"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_manifest_without_a_run_id_is_not_judged(checked, tmp_path):
    manifest = {"version": "v010", "snapshot_at": "2026-12-01T10:00:05+0800"}
    _round(tmp_path, manifest=manifest, row={"created_at": "2026-12-01T23:00:00+0800"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_bundle_without_a_row_is_not_judged(checked, tmp_path):
    _round(tmp_path, manifest=GOOD)
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_row_without_a_created_at_is_not_judged(checked, tmp_path):
    _round(tmp_path, manifest=GOOD, row={"run_id": "120000"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_snapshot_that_will_not_parse_is_not_judged(checked, tmp_path):
    manifest = dict(GOOD, snapshot_at="not-a-stamp")
    _round(tmp_path, manifest=manifest, row={"created_at": "2026-12-01T23:00:00+0800"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_naive_row_stamp_is_not_judged(checked, tmp_path):
    _round(tmp_path, manifest=GOOD, row={"created_at": "2026-12-01T23:00:00"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_a_manifest_that_will_not_parse_is_not_judged(checked, tmp_path):
    _round(tmp_path, manifest="{not json", row={"created_at": "2026-12-01T23:00:00+0800"})
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._version_snapshot_follows_the_ledger_row_it_bundles_unbound(ROOT) == []
