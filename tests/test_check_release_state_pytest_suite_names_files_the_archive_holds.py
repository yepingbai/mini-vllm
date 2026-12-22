"""Tests for the arm that makes a round's recorded suite name files the tree holds."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_suite_names_files_the_archive_holds_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _tree(tmp_path: Path, records: dict[str, object], files=()) -> Path:
    for name in files:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("", encoding="utf-8")
    for run, payload in records.items():
        gate = tmp_path / "benchmarks" / "results" / "gates" / run
        gate.mkdir(parents=True, exist_ok=True)
        (gate / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")
    (tmp_path / "benchmarks" / "results").mkdir(parents=True, exist_ok=True)
    return tmp_path


def test_clean_tree_reports_nothing(arm, tmp_path):
    root = _tree(
        tmp_path,
        {"111111": {"files": ["tests/test_a.py", "tests/test_b.py"], "passed": 2}},
        files=["tests/test_a.py", "tests/test_b.py"],
    )
    assert arm(root) == []


def test_missing_file_is_named_with_its_record(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": ["tests/test_gone.py"]}})
    found = arm(root)
    assert len(found) == 1
    assert "benchmarks/results/gates/111111/pytest.json" in found[0]
    assert "tests/test_gone.py" in found[0]


def test_the_message_counts_the_missing_files(arm, tmp_path):
    root = _tree(
        tmp_path,
        {"111111": {"files": ["tests/gone_a.py", "tests/gone_b.py", "tests/gone_c.py"]}},
    )
    found = arm(root)
    assert "3 file(s)" in found[0]


def test_a_path_listed_twice_is_counted_twice_but_shown_once(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": ["tests/gone.py", "tests/gone.py"]}})
    found = arm(root)
    assert "2 file(s)" in found[0]
    assert found[0].count("tests/gone.py") == 1


def test_a_non_list_file_field_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": 12, "passed": 12}})
    assert arm(root) == []


def test_a_record_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, {"111111": ["tests/gone.py"]})
    assert arm(root) == []


def test_a_non_string_entry_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": [7, None, {"name": "tests/gone.py"}]}})
    assert arm(root) == []


def test_a_blank_entry_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": ["", "   "]}})
    assert arm(root) == []


def test_an_absolute_path_that_does_not_resolve_is_flagged(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": ["/definitely/not/here/test_z.py"]}})
    found = arm(root)
    assert len(found) == 1
    assert "/definitely/not/here/test_z.py" in found[0]


def test_a_tree_without_gate_records_is_silent(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_empty_file_list_is_silent(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": []}})
    assert arm(root) == []


def test_a_nested_path_resolves_against_the_tree_root(arm, tmp_path):
    root = _tree(
        tmp_path,
        {"111111": {"files": ["tests/perf/test_deep.py"]}},
        files=["tests/perf/test_deep.py"],
    )
    assert arm(root) == []


def test_a_directory_entry_does_not_satisfy_the_path(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": ["tests/bundle"]}})
    (tmp_path / "tests" / "bundle").mkdir(parents=True, exist_ok=True)
    found = arm(root)
    assert len(found) == 1
    assert "tests/bundle" in found[0]


def test_every_tainted_record_is_reported_in_order(arm, tmp_path):
    root = _tree(
        tmp_path,
        {
            "222222": {"files": ["tests/gone_b.py"]},
            "111111": {"files": ["tests/gone_a.py"]},
        },
    )
    found = arm(root)
    assert len(found) == 2
    assert found[0].startswith("benchmarks/results/gates/111111/")
    assert found[1].startswith("benchmarks/results/gates/222222/")


def test_the_reported_paths_are_quoted(arm, tmp_path):
    root = _tree(tmp_path, {"111111": {"files": ["tests/gone.py"]}})
    assert "'tests/gone.py'" in arm(root)[0]


def test_the_arm_is_wired_into_the_gate_list(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    name = "bad_pytest_suite_names_files_the_archive_holds"
    assert text.count(f"{name} = {ARM}(root)") == 1
    assert text.count(f'"; ".join({name})') == 1


def test_the_archive_is_green_under_this_arm(arm):
    assert arm(ROOT) == []
