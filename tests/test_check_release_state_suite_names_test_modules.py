"""Tests for the suite-module arm: a suite record lists test modules."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_suite_record_names_test_modules" + "_unbound")


def write_round(root: Path, run_id: str, files: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text(json.dumps({"files": files}), encoding="utf-8")


def good() -> list[str]:
    return ["tests/test_alpha.py", "tests/test_beta.py"]


def test_a_list_of_test_modules_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", good())
    assert arm(tmp_path) == []


def test_an_empty_list_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", [])
    assert arm(tmp_path) == []


def test_a_readme_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tests/test_alpha.py", "README.md"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "README.md" in bad[0]


def test_a_script_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["scripts/check_release_state.py"])
    assert len(arm(tmp_path)) == 1


def test_a_data_file_under_tests_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tests/fixtures/round.json"])
    assert len(arm(tmp_path)) == 1


def test_a_module_outside_tests_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["benchmarks/results/test_thing.py"])
    assert len(arm(tmp_path)) == 1


def test_the_message_quotes_the_round_and_the_entry(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tools/run.py"])
    message = arm(tmp_path)[0]
    assert "160440" in message
    assert "tools/run.py" in message


def test_the_message_names_the_record(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tools/run.py"])
    assert "pytest.json" in arm(tmp_path)[0]


def test_several_bad_entries_are_all_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tools/run.py", "notes.txt"])
    assert len(arm(tmp_path)) == 2


def test_a_round_without_a_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "160440"
    gates.mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_a_record_without_a_files_field_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "160440"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_files_field_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", 604)
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "160440"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text(json.dumps(["tests/test_alpha.py"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tests/test_alpha.py", 7, None])
    assert arm(tmp_path) == []


def test_a_blank_entry_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "160440", ["tests/test_alpha.py", "   "])
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "160440"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_every_round_is_reported_in_order(tmp_path: Path) -> None:
    write_round(tmp_path, "120000", ["a.txt"])
    write_round(tmp_path, "090000", ["b.txt"])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "090000" in bad[0]
    assert "120000" in bad[1]


def test_a_round_beside_a_good_one_is_reported_alone(tmp_path: Path) -> None:
    write_round(tmp_path, "090000", good())
    write_round(tmp_path, "120000", good() + ["setup.cfg"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]
