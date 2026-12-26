"""Tests for the round-changes-only-what-it-declared arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _round_changes_only_the_files_its_proposal_declared_unbound as arm,
)


def _round(root: Path, run: str, declared, changed) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": f"{run}-p1", "landed": {"files": declared}}}),
        encoding="utf-8")
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        json.dumps({"changed_files": changed}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_round_that_changed_only_what_it_declared_is_silent(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], ["scripts/one.py"])
    assert arm(tmp_path) == []


def test_the_gate_directory_of_the_round_is_its_record(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py",
        "benchmarks/results/gates/175904/proposals.json",
        "benchmarks/results/gates/175904/no_gate.json"])
    assert arm(tmp_path) == []


def test_the_ledger_row_of_the_round_is_its_record(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py", "benchmarks/ledger/175904.json"])
    assert arm(tmp_path) == []


def test_the_published_version_bundle_is_record(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py", "benchmarks/results/versions/v011/manifest.json"])
    assert arm(tmp_path) == []


def test_the_regenerated_dashboard_and_trend_are_record(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py",
        "benchmarks/results/dashboard/index.html",
        "benchmarks/results/PERF_TREND.md",
        "benchmarks/results/figs/trend.png"])
    assert arm(tmp_path) == []


def test_the_runbook_section_recording_the_round_is_record(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py", "docs/CYCLE_RUNBOOK.md"])
    assert arm(tmp_path) == []


def test_an_undeclared_file_is_one_finding(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py", "src/mini_vllm/scheduler.py"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "175904" in bad[0] and "scheduler.py" in bad[0]


def test_the_finding_counts_the_files_it_names(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "docs/A.md", "docs/B.md"])
    assert "2 file(s)" in arm(tmp_path)[0]


def test_another_rounds_gate_directory_is_not_this_rounds_record(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], [
        "scripts/one.py", "benchmarks/results/gates/174156/proposals.json"])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "174156" in bad[0]


def test_an_approval_without_landed_files_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "175904"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": None}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "175904.json").write_text(
        json.dumps({"changed_files": ["docs/A.md"]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_round_with_no_ledger_row_is_ignored(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "175904"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"landed": {"files": ["scripts/one.py"]}}}),
        encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_without_a_changed_files_list_is_ignored(tmp_path: Path) -> None:
    _round(tmp_path, "175904", ["scripts/one.py"], "not-a-list")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_round_changes_only_the_files_its_proposal_declared_unbound(root)" in text
    assert "bad_round_changes_only_the_files_its_proposal_declared" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "changed a file its approved proposal never declared" in text
