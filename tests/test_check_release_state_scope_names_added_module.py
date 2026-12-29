"""Tests for the scope-sentence arm: the slice explains the module it grew by."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_scope_names_the_module_the_round_added_unbound

MODULE = "tests/test_check_release_state_scope_names_added_module.py"


def write_round(root: Path, run_id: str, scope: object, changed: object = None) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    pytest_doc = {"cycle": run_id}
    if scope is not None:
        pytest_doc["scope"] = scope
    (gates / "pytest.json").write_text(json.dumps(pytest_doc), encoding="utf-8")
    if changed is None:
        changed = ["the previous slice", MODULE]
    (gates / "no_gate.json").write_text(json.dumps({"changed_files": changed}), encoding="utf-8")


def test_the_slice_naming_the_module_is_silent(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "104922",
        "the 593 files round 101830 ran plus tests/test_check_release_state_scope_names_added_module.py, which round 104922 added",
    )
    assert arm(tmp_path) == []


def test_a_slice_without_the_module_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "104922" in bad[0]
    assert "scope_names_added_module" in bad[0]


def test_the_module_is_recognised_by_its_base_name(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "104922",
        "the 593 files round 101830 ran plus test_check_release_state_scope_names_added_module.py",
    )
    assert arm(tmp_path) == []


def test_the_module_is_recognised_inside_a_sentence(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "104922",
        "the 593 files round 101830 ran plus the new module "
        "test_check_release_state_scope_names_added_module.py which this round added",
    )
    assert arm(tmp_path) == []


def test_a_round_adding_no_module_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran", ["mini_vllm/sampler.py"])
    assert arm(tmp_path) == []


def test_a_round_adding_only_a_source_file_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran", ["mini_vllm/sampler.py", "docs/CYCLE_RUNBOOK.md"])
    assert arm(tmp_path) == []


def test_a_missing_scope_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", None)
    assert arm(tmp_path) == []


def test_a_blank_scope_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "   ")
    assert arm(tmp_path) == []


def test_a_non_string_scope_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", ["the 593 files"])
    assert arm(tmp_path) == []


def test_a_missing_receipt_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran")
    (tmp_path / "benchmarks" / "results" / "gates" / "104922" / "no_gate.json").unlink()
    assert arm(tmp_path) == []


def test_a_receipt_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran")
    gates = tmp_path / "benchmarks" / "results" / "gates" / "104922"
    (gates / "no_gate.json").write_text(json.dumps([{"changed_files": [MODULE]}]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_receipt_without_a_changed_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran")
    gates = tmp_path / "benchmarks" / "results" / "gates" / "104922"
    (gates / "no_gate.json").write_text(json.dumps({"changed_files": "tests/test_x.py"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_changed_entry_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran", [3, None, MODULE])
    bad = arm(tmp_path)
    assert len(bad) == 1


def test_two_added_modules_are_both_read(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "104922",
        "the 593 files round 101830 ran plus tests/test_one.py",
        ["tests/test_one.py", "tests/test_two.py"],
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "tests/test_two.py" in bad[0]


def test_two_added_modules_named_are_silent(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "104922",
        "the 593 files round 101830 ran plus tests/test_one.py and tests/test_two.py",
        ["tests/test_one.py", "tests/test_two.py"],
    )
    assert arm(tmp_path) == []


def test_a_similar_name_does_not_count(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "104922",
        "the 593 files round 101830 ran plus tests/test_scope_names_added_module_extra.py",
        [MODULE],
    )
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "test_check_release_state_scope_names_added_module.py" in bad[0]


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_every_round_is_read(tmp_path: Path) -> None:
    write_round(tmp_path, "104922", "the 593 files round 101830 ran plus tests/test_one.py", ["tests/test_one.py"])
    write_round(tmp_path, "105530", "the 594 files round 104922 ran", ["tests/test_two.py"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "105530" in bad[0]
    assert "gates/104922/" not in bad[0]
