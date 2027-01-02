"""Tests for the arm that keeps the runbook's section numbers unique and rising."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_runbook_sections_are_numbered_once_and_in_order_unbound"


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


def _tree(tmp_path: Path, body: str | None = None) -> Path:
    if body is not None:
        docs = tmp_path / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        (docs / "CYCLE_RUNBOOK.md").write_text(body, encoding="utf-8")
    return tmp_path


def test_a_rising_sequence_is_silent(arm, tmp_path):
    body = "# log\n\n## 8.001 one\n\n## 8.002 two\n\n## 8.003 three\n"
    assert arm(_tree(tmp_path, body)) == []


def test_prose_between_sections_is_silent(arm, tmp_path):
    body = "## 8.001 one\n\ntext\n\n- bullet\n\n## 8.002 two\n\nmore text\n"
    assert arm(_tree(tmp_path, body)) == []


def test_a_missing_runbook_is_silent(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_empty_runbook_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, "")) == []


def test_a_runbook_without_numbered_headings_is_silent(arm, tmp_path):
    body = "# log\n\n## overview\n\n## notes\n"
    assert arm(_tree(tmp_path, body)) == []


def test_a_repeated_number_breaks(arm, tmp_path):
    body = "## 8.001 one\n\n## 8.002 two\n\n## 8.001 again\n"
    bad = arm(_tree(tmp_path, body))
    assert len(bad) == 1 and "8.001" in bad[0]


def test_the_break_says_it_is_numbered_twice(arm, tmp_path):
    body = "## 8.001 one\n\n## 8.001 again\n"
    assert "twice" in arm(_tree(tmp_path, body))[0]


def test_a_descending_number_breaks(arm, tmp_path):
    body = "## 8.002 two\n\n## 8.001 one\n"
    bad = arm(_tree(tmp_path, body))
    assert len(bad) == 1 and "8.001" in bad[0] and "8.002" in bad[0]


def test_the_break_names_both_numbers(arm, tmp_path):
    body = "## 8.050 fifty\n\n## 8.003 three\n"
    bad = arm(_tree(tmp_path, body))[0]
    assert "8.003" in bad and "8.050" in bad


def test_a_major_that_restarts_is_silent(arm, tmp_path):
    body = "## 7.524 old\n\n## 8.001 new\n\n## 8.002 next\n"
    assert arm(_tree(tmp_path, body)) == []


def test_a_major_regressing_breaks(arm, tmp_path):
    body = "## 8.001 new\n\n## 7.600 old\n"
    assert len(arm(_tree(tmp_path, body))) == 1


def test_a_heading_with_one_number_is_ignored(arm, tmp_path):
    body = "## 8 a major\n\n## 8.001 one\n"
    assert arm(_tree(tmp_path, body)) == []


def test_a_third_level_heading_is_ignored(arm, tmp_path):
    body = "## 8.001 one\n\n### 8.001 detail\n\n## 8.002 two\n"
    assert arm(_tree(tmp_path, body)) == []


def test_many_sections_are_read_in_order(arm, tmp_path):
    body = "".join(f"## 8.{i:03d} s{i}\n\n" for i in range(1, 40))
    assert arm(_tree(tmp_path, body)) == []


def test_a_duplicate_far_down_is_found(arm, tmp_path):
    body = "".join(f"## 8.{i:03d} s{i}\n\n" for i in range(1, 30)) + "## 8.004 again\n"
    bad = arm(_tree(tmp_path, body))
    assert len(bad) == 1 and "8.004" in bad[0]


def test_the_archive_runbook_is_numbered_cleanly(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_runbook_sections_are_numbered_once_and_in_order = "
        "_runbook_sections_are_numbered_once_and_in_order_unbound(root)\n"
    ) in source
    assert "the runbook numbers its sections twice or out of order: " in source
    assert arm(_tree(tmp_path, "## 8.001 one\n")) == []
