"""Tests for the publish-regenerated-artifacts arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _regenerated_artifacts_unbound as arm  # noqa: E402


def _record(root: Path, run: str, named=None, name: str = "no_gate.json", **extra) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if named is not None:
        document["regenerated_artifacts_by_publish"] = named
    document.update(extra)
    (gate / name).write_text(json.dumps(document), encoding="utf-8")


def _file(root: Path, name: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_the_list_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "185332")
    assert arm(tmp_path) == []


def test_an_empty_list_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "185332", [])
    assert arm(tmp_path) == []


def test_resolving_entries_are_silent(tmp_path: Path) -> None:
    _file(tmp_path, "benchmarks/results/gate_registry.json")
    _record(tmp_path, "185332", ["benchmarks/results/gate_registry.json"])
    assert arm(tmp_path) == []


def test_a_gate_json_record_is_read_too(tmp_path: Path) -> None:
    _file(tmp_path, "benchmarks/results/PERF_TREND.md")
    _record(tmp_path, "185332", ["benchmarks/results/PERF_TREND.md"], name="gate.json")
    assert arm(tmp_path) == []


def test_a_missing_artifact_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "185332", ["benchmarks/results/gate_registry.json"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/185332/no_gate.json" in rows[0]
    assert "gate_registry.json" in rows[0]


def test_a_directory_is_not_a_file(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "dashboard").mkdir(parents=True)
    _record(tmp_path, "185332", ["benchmarks/results/dashboard"])
    assert len(arm(tmp_path)) == 1


def test_a_repeated_entry_is_reported(tmp_path: Path) -> None:
    _file(tmp_path, "benchmarks/results/gate_registry.json")
    _record(tmp_path, "185332", ["benchmarks/results/gate_registry.json",
                                 "benchmarks/results/gate_registry.json"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "twice" in rows[0]


def test_the_same_path_spelled_differently_is_a_repeat(tmp_path: Path) -> None:
    _file(tmp_path, "benchmarks/results/gate_registry.json")
    _record(tmp_path, "185332", ["benchmarks/results/gate_registry.json",
                                 "./benchmarks/results/gate_registry.json"])
    assert len(arm(tmp_path)) == 1


def test_a_traversal_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "185332", ["../outside.json"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "outside the tree" in rows[0]


def test_an_absolute_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "185332", [str(tmp_path / "benchmarks" / "results" / "x.json")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "outside the tree" in rows[0]


def test_a_non_string_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "185332", [12])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a path" in rows[0]


def test_a_blank_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "185332", ["   "])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a path" in rows[0]


def test_a_malformed_record_is_skipped(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "185332"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    _record(tmp_path, "185332", ["benchmarks/results/gone.json"])
    _record(tmp_path, "185333", ["benchmarks/results/also-gone.json"])
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("185332" in row for row in rows)
    assert any("185333" in row for row in rows)


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_regenerated_artifacts_unbound(root)" in text
    assert "bad_regenerated_artifacts" in text
    assert arm(root) == []
