"""Tests for the closed-door prose-citation arm.

``_closed_door_citations_name_a_door_the_table_holds_unbound`` binds prose
citations such as "门 #3" to the numbered rows ``docs/CLOSED_DOORS.md`` holds.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_closed_door_citations_name_a_door_the_table_holds_unbound"

PAGE = """# 已关闭的门

| # | 门 | 证据 |
| --- | --- | --- |
| 1 | 某条路 | `115006` |
| 2 | 另一条路 | `133419` |
| 3 | 第三条路 | `084008` |

登记口径：`115006` 指 `benchmarks/results/gates/115006/no_gate.json`。
"""


def _module():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _page(root, text=PAGE):
    page = root / "docs" / "CLOSED_DOORS.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return page


def _doc(root, name, text):
    path = root / "docs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_real_pages_cite_doors_they_hold(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #9\n")
    assert arm(tmp_path) == []


def test_a_citation_inside_the_table_is_fine(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #3 的 1.019\n")
    assert arm(tmp_path) == []


def test_a_citation_past_the_last_row_is_reported(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #4 的 1.019\n")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "门 #4" in bad[0]
    assert "only 3" in bad[0]


def test_a_citation_to_door_zero_is_reported(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #0\n")
    assert len(arm(tmp_path)) == 1


def test_the_page_name_spelling_is_read(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "`docs/CLOSED_DOORS.md:12` 门 #1 的 1.0397\n")
    assert arm(tmp_path) == []
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "`CLOSED_DOORS.md` #7\n")
    assert len(arm(tmp_path)) == 1


def test_the_english_door_spelling_is_read(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "RELEASE_STANDARD.md", "see door #5\n")
    assert len(arm(tmp_path)) == 1


def test_a_bare_hash_number_is_not_a_door_citation(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "PR #1160 与 issue #77 都不是门引用\n")
    assert arm(tmp_path) == []


def test_a_table_without_numbered_rows_binds_nothing(arm, tmp_path):
    _page(tmp_path, "| # | 门 |\n| --- | --- |\n| x | y |\n")
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #9\n")
    assert arm(tmp_path) == []


def test_every_citation_in_a_page_is_checked(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #2 与 门 #9\n")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "#9" in bad[0]


def test_citations_are_reported_per_page(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "a.md", "门 #9\n")
    _doc(tmp_path, "b.md", "door #8\n")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "a.md" in bad[0]
    assert "b.md" in bad[1]


def test_the_table_counts_rows_not_prose_lines(arm, tmp_path):
    page = PAGE + "\n散文里写「第 4 行」不算行。\n"
    _page(tmp_path, page)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #3\n")
    assert arm(tmp_path) == []


def test_a_far_apart_number_is_not_tied_to_the_word(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "这扇门在很久以前就已经关掉了 #99\n")
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_report(arm):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_closed_door_citations = "
        "_closed_door_citations_name_a_door_the_table_holds_unbound(root)\n"
    ) in source
    assert "a prose citation names a closed door the table no longer holds: " in source
    assert "+ \"; \".join(bad_closed_door_citations)" in source


def test_a_deleted_door_is_what_the_arm_catches(arm, tmp_path):
    _page(tmp_path)
    _doc(tmp_path, "CYCLE_RUNBOOK.md", "门 #3 的 1.019\n")
    assert arm(tmp_path) == []
    _page(tmp_path, PAGE.replace("| 3 | 第三条路 | `084008` |\n", ""))
    assert len(arm(tmp_path)) == 1
