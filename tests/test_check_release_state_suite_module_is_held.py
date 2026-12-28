"""Tests for the suite-module arm: a record names modules the tree holds."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_suite_module_is_a_module_the_tree_still_holds_unbound

MODULE = "tests/test_alpha.py"


def write_record(root: Path, run_id: str, doc: object) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "pytest.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def hold(root: Path, *names: str) -> None:
    for name in names:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")


def record(*files: object, files_key: object = "files") -> dict:
    body = {"run_id": "030618", "passed": 8914, "failed": 0}
    if files_key is not None:
        body[files_key] = list(files)
    return body


def test_a_listed_module_the_tree_holds_is_silent(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(MODULE))
    assert arm(tmp_path) == []


def test_a_listed_module_missing_from_the_tree_is_reported(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(MODULE, "tests/test_beta.py"))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "tests/test_beta.py" in bad[0]
    assert "030618" in bad[0]


def test_one_report_per_missing_module(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(MODULE, "tests/test_beta.py", "tests/test_gamma.py"))
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("tests/test_beta.py" in b for b in bad)
    assert any("tests/test_gamma.py" in b for b in bad)


def test_the_message_says_the_suite_cannot_be_rerun(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record("tests/test_beta.py"))
    assert "cannot be re-run" in arm(tmp_path)[0]


def test_a_record_without_a_file_list_is_not_judged(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(MODULE, files_key=None))
    assert arm(tmp_path) == []


def test_a_record_kept_as_prose_is_not_judged(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", {"files": "tests/test_alpha.py"})
    assert arm(tmp_path) == []


def test_a_non_text_entry_is_not_judged(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(7, None, MODULE))
    assert arm(tmp_path) == []


def test_a_blank_entry_is_not_judged(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record("", "   ", MODULE))
    assert arm(tmp_path) == []


def test_an_absolute_path_is_not_judged(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(str(tmp_path / "tests" / "test_alpha.py"), MODULE))
    assert arm(tmp_path) == []


def test_a_path_climbing_out_of_the_root_is_not_judged(tmp_path: Path) -> None:
    outside = tmp_path.parent / "elsewhere"
    outside.mkdir(exist_ok=True)
    (outside / "test_alpha.py").write_text("", encoding="utf-8")
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record("../elsewhere/test_alpha.py", MODULE))
    assert arm(tmp_path) == []


def test_a_directory_is_not_a_module_the_tree_holds(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    (tmp_path / "tests" / "test_pkg").mkdir()
    write_record(tmp_path, "030618", record("tests/test_pkg"))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "tests/test_pkg" in bad[0]


def test_a_module_in_a_nested_directory_is_read_from_the_root(tmp_path: Path) -> None:
    hold(tmp_path, "tests/unit/test_deep.py")
    write_record(tmp_path, "030618", record("tests/unit/test_deep.py"))
    assert arm(tmp_path) == []


def test_the_path_is_stripped_before_it_is_resolved(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record("  " + MODULE + "  "))
    assert arm(tmp_path) == []


def test_a_stripped_missing_path_is_reported_as_stripped(tmp_path: Path) -> None:
    hold(tmp_path, MODULE)
    write_record(tmp_path, "030618", record(" tests/test_beta.py "))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "tests/test_beta.py" in bad[0]
    assert " tests/test_beta.py " not in bad[0]


def test_no_gate_directory_at_all_is_not_a_finding(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_gate_directory_without_a_record_is_not_judged(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "030618").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_the_real_archive_reports_nothing(tmp_path: Path) -> None:
    bad = arm(ROOT)
    assert bad == [], bad


def test_the_arm_is_wired_into_the_report() -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_a_suite_module_is_a_module_the_tree_still_holds = _a_suite_module" in source
    assert source.count(
        "_a_suite_module_is_a_module_the_tree_still_holds = _a_suite_module_is_a_module_the_tree_still_holds_unbound(root)"
    ) == 1
