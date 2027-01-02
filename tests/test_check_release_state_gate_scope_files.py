"""Tests for the gate-scope file-existence arm of check_release_state."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_scope_files_exist_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, payload) -> Path:
    directory = root / "benchmarks" / "results" / "gates" / run
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def _tree(root: Path, *paths: str) -> Path:
    for relative in paths:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
    return root


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_gate_without_pytest_json_is_not_judged(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "121551").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_every_listed_file_present_is_silent(tmp_path: Path) -> None:
    _tree(tmp_path, "tests/test_a.py", "tests/test_b.py")
    _gate(tmp_path, "121551", {"run_id": "121551", "files": ["tests/test_a.py", "tests/test_b.py"]})
    assert arm(tmp_path) == []


def test_a_listed_file_that_is_gone_is_reported(tmp_path: Path) -> None:
    _tree(tmp_path, "tests/test_a.py")
    _gate(tmp_path, "121551", {"run_id": "121551", "files": ["tests/test_a.py", "tests/test_gone.py"]})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "gates/121551/pytest.json lists 1 file(s)" in problems[0]
    assert "tests/test_gone.py" in problems[0]


def test_a_scope_recorded_as_a_count_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "files": 116})
    assert arm(tmp_path) == []


def test_a_missing_files_key_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "passed": 10})
    assert arm(tmp_path) == []


def test_an_absolute_scope_path_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "files": ["/tmp/scope121551.txt"]})
    assert arm(tmp_path) == []


def test_a_path_escaping_the_root_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "files": ["../outside.py"]})
    assert arm(tmp_path) == []


def test_a_blank_entry_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "files": ["   "]})
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "files": [17, None]})
    assert arm(tmp_path) == []


def test_an_unreadable_artifact_is_not_judged(tmp_path: Path) -> None:
    directory = tmp_path / "benchmarks" / "results" / "gates" / "121551"
    directory.mkdir(parents=True)
    (directory / "pytest.json").write_text("{oops", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_report_caps_the_names_it_prints(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551",
                              "files": [f"tests/test_gone{i}.py" for i in range(9)]})
    problems = arm(tmp_path)
    assert len(problems) == 1 and problems[0].endswith("...")


def test_two_gate_directories_are_both_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "121551", {"run_id": "121551", "files": ["tests/test_gone.py"]})
    _gate(tmp_path, "121552", {"run_id": "121552", "files": ["tests/test_gone2.py"]})
    assert len(arm(tmp_path)) == 2


def test_the_real_archive_names_only_files_that_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []
