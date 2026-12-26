"""Tests for the snapshot-is-an-accepted-round arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _version_bundle_is_an_accepted_round_unbound as arm  # noqa: E402


def _bundle(root: Path, name: str, decision=None, run=None, manifest: bool = True) -> None:
    d = root / "benchmarks" / "results" / "versions" / name
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        doc: dict = {}
        if decision is not None:
            doc["decision"] = decision
        if run is not None:
            doc["run_id"] = run
        (d / "manifest.json").write_text(json.dumps(doc), encoding="utf-8")


def _row(root: Path, run: str, decision=None) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    doc: dict = {"run_id": run}
    if decision is not None:
        doc["decision"] = decision
    (ledger / f"{run}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_no_versions_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_accepted_bundle_with_an_accepted_row_is_silent(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    _row(tmp_path, "225641", "accepted")
    assert arm(tmp_path) == []


def test_a_bundle_recording_rejected_is_reported(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "rejected", "225641")
    _row(tmp_path, "225641", "accepted")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_a_row_recording_rejected_is_reported(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    _row(tmp_path, "225641", "rejected")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "225641" in rows[0]


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_without_a_decision_is_silent(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", None, "225641")
    _row(tmp_path, "225641", "rejected")
    assert len(arm(tmp_path)) == 1


def test_a_bundle_without_a_run_id_is_silent(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted")
    assert arm(tmp_path) == []


def test_a_missing_row_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    assert arm(tmp_path) == []


def test_a_row_without_a_decision_is_silent(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    _row(tmp_path, "225641")
    assert arm(tmp_path) == []


def test_a_timeout_row_is_reported(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    _row(tmp_path, "225641", "timeout")
    assert len(arm(tmp_path)) == 1


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    (tmp_path / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_out_of_scope(tmp_path: Path) -> None:
    _bundle(tmp_path, "v011", "accepted", "225641")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "225641.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_offending_bundle_is_reported_separately(tmp_path: Path) -> None:
    _bundle(tmp_path, "v010", "accepted", "225640")
    _row(tmp_path, "225640", "rejected")
    _bundle(tmp_path, "v011", "accepted", "225641")
    _row(tmp_path, "225641", "rejected")
    assert len(arm(tmp_path)) == 2


def test_a_clean_bundle_does_not_hide_an_offending_one(tmp_path: Path) -> None:
    _bundle(tmp_path, "v010", "accepted", "225640")
    _row(tmp_path, "225640", "accepted")
    _bundle(tmp_path, "v011", "accepted", "225641")
    _row(tmp_path, "225641", "rejected")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v011" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_is_an_accepted_round_unbound(root)" in text
    assert "bad_version_bundle_is_an_accepted_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version snapshot is cut from a round that is not accepted" in text
