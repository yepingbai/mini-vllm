"""An artifact's quoted slice size is the size of the record beside it."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_artifact_counts_the_suite_beside_it_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path, run: str) -> Path:
    (tmp_path / "benchmarks" / "results" / "gates" / run).mkdir(parents=True)
    return tmp_path


def _write(root: Path, run: str, artifact: dict, record: dict | None) -> None:
    directory = root / "benchmarks" / "results" / "gates" / run
    (directory / "no_gate.json").write_text(
        json.dumps(artifact), encoding="utf-8"
    )
    if record is not None:
        (directory / "pytest.json").write_text(json.dumps(record), encoding="utf-8")


def test_a_matching_slice_is_not_reported(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"test_suite": {"files": 387, "suite_size": 6204}},
           {"files": 387, "suite_size": 6204})
    assert checked._artifact_counts_the_suite_beside_it_unbound(root) == []


def test_a_file_count_that_disagrees_is_reported(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"test_suite": {"files": 387}}, {"files": 386})
    findings = checked._artifact_counts_the_suite_beside_it_unbound(root)
    assert len(findings) == 1
    assert "111111" in findings[0] and "files=387" in findings[0] and "386" in findings[0]


def test_a_suite_size_that_disagrees_is_reported(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"test_suite": {"suite_size": 6204}}, {"suite_size": 6191})
    findings = checked._artifact_counts_the_suite_beside_it_unbound(root)
    assert len(findings) == 1 and "suite_size" in findings[0]


def test_both_counts_are_judged_separately(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111",
           {"test_suite": {"files": 387, "suite_size": 6204}},
           {"files": 386, "suite_size": 6191})
    assert len(checked._artifact_counts_the_suite_beside_it_unbound(root)) == 2


def test_a_boolean_where_the_record_keeps_a_count_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"test_suite": {"files": True}}, {"files": 386})
    assert checked._artifact_counts_the_suite_beside_it_unbound(root) == []


def test_a_count_stated_on_one_side_only_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"test_suite": {"files": 387}}, {"passed": 6204})
    assert checked._artifact_counts_the_suite_beside_it_unbound(root) == []


def test_an_artifact_without_a_suite_block_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"decision": "rejected"}, {"files": 386})
    assert checked._artifact_counts_the_suite_beside_it_unbound(root) == []


def test_a_directory_without_a_record_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111")
    _write(root, "111111", {"test_suite": {"files": 387}}, None)
    assert checked._artifact_counts_the_suite_beside_it_unbound(root) == []


def test_an_unreadable_record_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111")
    directory = root / "benchmarks" / "results" / "gates" / "111111"
    (directory / "no_gate.json").write_text(
        json.dumps({"test_suite": {"files": 387}}), encoding="utf-8"
    )
    (directory / "pytest.json").write_text("{not json", encoding="utf-8")
    assert checked._artifact_counts_the_suite_beside_it_unbound(root) == []


def test_a_missing_gates_tree_is_not_judged(checked, tmp_path):
    assert checked._artifact_counts_the_suite_beside_it_unbound(tmp_path) == []


def test_the_archive_itself_reports_nothing(checked):
    assert checked._artifact_counts_the_suite_beside_it_unbound(ROOT) == []


def test_it_is_wired_into_the_run():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "= " + ARM + "(root)" in source
    assert "an artifact counts a slice the record beside it does not hold: " in source


def test_the_docstring_states_what_it_measured():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    start = source.index(f"def {ARM}")
    body = source[start : start + 2200]
    assert "Read one relation per artifact" in body
    assert "Measured: 473 counts" in body
    assert "Not judged" in body
