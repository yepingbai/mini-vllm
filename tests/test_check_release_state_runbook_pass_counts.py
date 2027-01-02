"""The pass count a runbook section quotes is the count its run recorded."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_runbook_section_states_the_suite_it_passed_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def checked():
    return _module()


def _root(tmp_path: Path, run: str, passed: int) -> Path:
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "benchmarks" / "results" / "gates" / run).mkdir(parents=True)
    (tmp_path / "benchmarks" / "results" / "gates" / run / "pytest.json").write_text(
        json.dumps({"run_id": run, "passed": passed}), encoding="utf-8"
    )
    return tmp_path


def _section(tmp_path: Path, body: str) -> None:
    (tmp_path / "docs" / "CYCLE_RUNBOOK.md").write_text(
        "## 8.1 第 000001 轮：开篇\n\n没事。\n\n## 8.2 收尾\n\n" + body + "\n",
        encoding="utf-8",
    )


def test_a_section_quoting_its_own_count_passes(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    _section(root, "第 111111 轮收尾。\n\n切片全量 `6191 passed in 612.75s`。\n")
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_a_section_quoting_another_count_is_reported(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    _section(root, "第 111111 轮收尾。\n\n切片全量 `6127 passed in 600.00s`。\n")
    findings = checked._runbook_section_states_the_suite_it_passed_unbound(root)
    assert len(findings) == 1
    assert "111111" in findings[0]
    assert "6127" in findings[0]
    assert "6191" in findings[0]


def test_the_last_count_is_the_one_judged(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    _section(
        root,
        "第 111111 轮收尾。\n\n先跑 16 个新模块 `16 passed`，"
        "再跑整片 `6191 passed in 612.75s`。\n",
    )
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_a_section_without_a_pass_count_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    _section(root, "第 111111 轮收尾。\n\n只写了结论，没写计数。\n")
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_a_section_naming_no_round_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    _section(root, "收尾\n\n`6191 passed in 612.75s`。\n")
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_a_run_without_a_record_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    _section(root, "第 222222 轮收尾。\n\n`6191 passed in 612.75s`。\n")
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_a_record_whose_count_is_not_an_integer_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    record = root / "benchmarks" / "results" / "gates" / "111111" / "pytest.json"
    record.write_text(json.dumps({"passed": "6191"}), encoding="utf-8")
    _section(root, "第 111111 轮收尾。\n\n`6127 passed`。\n")
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_an_unreadable_record_is_not_judged(checked, tmp_path):
    root = _root(tmp_path, "111111", 6191)
    record = root / "benchmarks" / "results" / "gates" / "111111" / "pytest.json"
    record.write_text("{not json", encoding="utf-8")
    _section(root, "第 111111 轮收尾。\n\n`6127 passed`。\n")
    assert checked._runbook_section_states_the_suite_it_passed_unbound(root) == []


def test_a_missing_runbook_is_not_judged(checked, tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert checked._runbook_section_states_the_suite_it_passed_unbound(tmp_path) == []


def test_the_archive_itself_reports_nothing(checked):
    assert checked._runbook_section_states_the_suite_it_passed_unbound(ROOT) == []


def test_the_grandfathered_rows_are_the_ones_measured(checked):
    assert checked.RUNBOOK_PASS_COUNT_GRANDFATHERED == frozenset(
        {"000708", "041554", "044443", "090151", "092400"}
    )


def test_it_is_wired_into_the_run():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert f"{ARM}(root)" in source
    assert "= " + ARM + "(root)" in source
    assert "a runbook section states a pass count its run did not record: " in source


def test_the_docstring_states_what_it_measured():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    start = source.index(f"def {ARM}")
    body = source[start : start + 2400]
    assert "Read one relation per section" in body
    assert "Measured: 102 sections" in body
    assert "Not judged" in body
