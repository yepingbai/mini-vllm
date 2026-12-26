"""A verdict's runbook section must be one the page carries."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_verdict_cites_a_runbook_section_the_page_carries_unbound"

PAGE = """# runbook

## 8.100 第 1 轮

## 8.101 第 2 轮

### 7.42 旧章节
"""


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path: Path, page=PAGE) -> Path:
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    if page is not None:
        (tmp_path / "docs" / "CYCLE_RUNBOOK.md").write_text(page, encoding="utf-8")
    return tmp_path


def _verdict(root: Path, run: str, cited, *, name: str = "no_gate.json") -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    record = {} if cited is None else {"runbook_section": cited}
    (gate / name).write_text(json.dumps(record), encoding="utf-8")


def test_a_carried_section_is_green(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "§8.100")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_the_bare_number_is_read_like_the_marker_form(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "8.101")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_the_older_chapter_is_carried_too(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "§7.42")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_a_section_the_page_lacks_is_reported(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "§8.999")
    findings = checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root)
    assert len(findings) == 1
    assert "8.999" in findings[0] and "120000" in findings[0]


def test_a_gate_artifact_is_judged_like_a_verdict(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "§8.999", name="gate.json")
    assert len(checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root)) == 1


def test_a_missing_field_is_not_judged(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", None)
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_a_blank_citation_is_not_judged(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "  ")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_a_non_string_citation_is_not_judged(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", 8)
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_a_citation_without_a_number_is_not_judged(checked, tmp_path):
    root = _tree(tmp_path)
    _verdict(root, "120000", "见收尾节")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_a_page_that_is_absent_is_not_judged(checked, tmp_path):
    root = _tree(tmp_path, page=None)
    _verdict(root, "120000", "§8.999")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_an_unreadable_verdict_is_not_judged(checked, tmp_path):
    root = _tree(tmp_path)
    gate = root / "benchmarks" / "results" / "gates" / "120000"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []


def test_a_inline_mention_is_not_a_heading(checked, tmp_path):
    root = _tree(tmp_path, page="# runbook\n\n## 8.100 第 1 轮\n\n见 §8.777 一节。\n")
    _verdict(root, "120000", "§8.777")
    assert len(checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root)) == 1


def test_a_tree_without_gates_is_not_reported(checked, tmp_path):
    root = _tree(tmp_path)
    assert checked._verdict_cites_a_runbook_section_the_page_carries_unbound(root) == []
