"""Tests for the scope-file location arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_scope_file_is_outside_the_tree_unbound as arm  # noqa: E402


def _receipt(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_receipt_without_a_scope_file_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"files": 291})
    assert arm(tmp_path) == []


def test_a_blank_scope_file_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": "   "})
    assert arm(tmp_path) == []


def test_a_scope_file_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": ["/tmp/scope154942.txt"]})
    assert arm(tmp_path) == []


def test_a_scratch_scope_file_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": "/tmp/scope154942.txt"})
    assert arm(tmp_path) == []


def test_a_relative_scratch_path_is_silent(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir("/tmp")
    _receipt(tmp_path, "154942", {"scope_file": "scope154942.txt"})
    assert arm(tmp_path) == ["154942: pytest.json runs over 'scope154942.txt', "
                            "which lives inside the tree, so the round wrote a "
                            "file its changed_files never names"]


def test_a_scope_file_inside_the_gate_directory_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": "benchmarks/results/gates/154942/scope154942.txt"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "154942" in bad[0]


def test_an_absolute_path_into_the_repo_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": str(tmp_path / "scope154942.txt")})
    assert len(arm(tmp_path)) == 1


def test_one_finding_beside_a_scratch_list_is_one(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": "/tmp/scope154942.txt"})
    _receipt(tmp_path, "155100", {"scope_file": "tests/scope155100.txt"})
    _receipt(tmp_path, "155200", {"scope_file": "/tmp/scope155200.txt"})
    assert len(arm(tmp_path)) == 1


def test_a_directory_named_like_the_tree_is_not_the_tree(tmp_path: Path) -> None:
    _receipt(tmp_path, "154942", {"scope_file": "/tmp/mini-vllm-scope154942.txt"})
    assert arm(tmp_path) == []


def test_a_list_shaped_receipt_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "154942"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_scope_file_is_outside_the_tree_unbound(root)" in text
    assert "bad_pytest_scope_file_is_outside_the_tree" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "scope list lives inside the tree" in text
