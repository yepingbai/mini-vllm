"""Tests for the closed-doors retraction-citation arm.

``_retraction_citations_name_a_registered_withdrawal_unbound`` reads
``docs/CLOSED_DOORS.md`` for the ``DD<n>-E<m>`` 作废登记 entries it files, then
checks that every such id cited anywhere in ``docs/*.md`` is one of them.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_retraction_citations_name_a_registered_withdrawal_unbound"

PAGE = """# 已关闭的门

登记口径：作废的条目以 `DD<n>-E<m>` 记。

| # | 门 | 证据 |
| --- | --- | --- |
| 1 | 某条路 | `115006` |

## 作废登记

- **DD1-E1：#1 的 `1.0397*` 与由它推出的结论（ceil 与结论作废，门仍关）**：
  说清楚为什么。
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


def _root(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    return tmp_path


def _page(root, text=PAGE):
    page = root / "docs" / "CLOSED_DOORS.md"
    page.write_text(text, encoding="utf-8")
    return page


def _doc(root, name, text):
    path = root / "docs" / name
    path.write_text(text, encoding="utf-8")
    return path


def test_a_registered_citation_resolves(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "CYCLE_RUNBOOK.md", "按 DD1-E1 的教训，只构成「必须量」。\n")
    assert arm(root) == []


def test_a_dangling_citation_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "CYCLE_RUNBOOK.md", "按 DD2-E1 的教训。\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "CYCLE_RUNBOOK.md" in bad[0]
    assert "DD2-E1" in bad[0]


def test_the_page_own_registration_line_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    # the page cites its own id and files it: one half must not accuse the other
    assert arm(root) == []


def test_a_missing_page_leaves_nothing_to_check(arm, tmp_path):
    root = _root(tmp_path)
    _doc(root, "CYCLE_RUNBOOK.md", "按 DD9-E9 的教训。\n")
    assert arm(root) == []


def test_two_dangling_citations_are_reported_in_file_order(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "CYCLE_RUNBOOK.md", "先 DD3-E1，再 DD3-E2。\n")
    bad = arm(root)
    assert [finding.split()[2] for finding in bad] == ["DD3-E1,", "DD3-E2,"]


def test_a_repeated_citation_is_reported_once(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "CYCLE_RUNBOOK.md", "DD4-E1 一次，DD4-E1 又一次。\n")
    assert len(arm(root)) == 1


def test_pages_are_read_in_name_order(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "a.md", "DD5-E1\n")
    _doc(root, "b.md", "DD5-E2\n")
    bad = arm(root)
    assert len(bad) == 2
    assert "a.md" in bad[0]
    assert "b.md" in bad[1]


def test_an_id_registered_without_bold_is_not_on_file(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("- **DD1-E1：", "- DD1-E1："))
    _doc(root, "CYCLE_RUNBOOK.md", "按 DD1-E1。\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "DD1-E1" in bad[0]


def test_a_registration_under_another_id_does_not_cover_it(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "TEAM_PROTOCOL.md", "DD1-E2 未登记。\n")
    assert len(arm(root)) == 1


def test_tokens_outside_the_registry_shape_are_ignored(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "CYCLE_RUNBOOK.md", "DD1、E1、DD1_E1、DDX-E1 都不是登记号。\n")
    assert arm(root) == []


def test_pages_outside_docs_are_not_read(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    (root / "README.md").write_text("DD7-E1\n", encoding="utf-8")
    assert arm(root) == []


def test_a_nested_page_is_not_read(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    nested = root / "docs" / "sub"
    nested.mkdir()
    (nested / "page.md").write_text("DD8-E1\n", encoding="utf-8")
    assert arm(root) == []


def test_a_page_with_no_citation_is_fine(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "RELEASE_STANDARD.md", "没有作废登记引用。\n")
    assert arm(root) == []


def test_the_real_page_files_the_id_the_real_pages_cite(arm):
    text = (ROOT / "docs" / "CLOSED_DOORS.md").read_text(encoding="utf-8")
    assert "**DD1-E1" in text
    assert arm(ROOT) == []


def test_the_real_citation_sites_exist(arm):
    for name in ("CLOSED_DOORS.md", "CYCLE_RUNBOOK.md", "SCHEDULED_CYCLE_PROMPT.md"):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        assert "DD1-E1" in text, name


def test_the_arm_is_wired_into_the_report(arm):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_retraction_citations = "
        "_retraction_citations_name_a_registered_withdrawal_unbound(root)\n"
    ) in source
    assert (
        "a citation names a withdrawal the closed-doors page never filed: "
    ) in source
    assert "+ \"; \".join(bad_retraction_citations)" in source


def test_one_finding_per_page_per_id(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _doc(root, "a.md", "DD6-E1\n")
    _doc(root, "b.md", "DD6-E1\n")
    bad = arm(root)
    assert len(bad) == 2
    assert {"a.md", "b.md"} == {finding.split()[0].split("/")[1] for finding in bad}
