"""Tests for the release-standard clause-numbering arm.

``_standard_clause_numbers_run_without_a_gap_unbound`` requires the top-level
``## <n>.`` headings of ``docs/RELEASE_STANDARD.md`` to run 0..N and every
``### <n>.<m>`` clause to sit under its own parent section and run 1..M.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_standard_clause_numbers_run_without_a_gap_unbound"

PAGE = """# 发布标准

## 0. 两条轨道

## 1. 门禁总表

## 2. G1：单测与 CI

### 2.1 必跑

### 2.2 云端 CI

## 3. G2：精度回顾

### 3.1 冻结数据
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
    (tmp_path / "docs").mkdir()
    return tmp_path


def _page(root, text=PAGE):
    page = root / "docs" / "RELEASE_STANDARD.md"
    page.write_text(text, encoding="utf-8")
    return page


def test_the_real_standard_runs_without_a_gap(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_clean_page_is_fine(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    assert arm(root) == []


def test_the_first_section_must_be_zero(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("## 0. 两条轨道", "## 1. 两条轨道"))
    bad = arm(root)
    assert len(bad) == 2
    assert "first section is 1, not 0" in bad[0]
    assert "skips from section 1 to 1" in bad[1]


def test_a_skipped_section_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("## 3. G2：精度回顾", "## 4. G2：精度回顾"))
    bad = arm(root)
    assert len(bad) == 2
    assert "skips from section 2 to 4" in bad[0]
    assert "clause 3.1 is filed under section 4" in bad[1]


def test_a_repeated_section_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("## 3. G2：精度回顾", "## 2. G2：精度回顾"))
    bad = arm(root)
    assert len(bad) == 2
    assert "skips from section 2 to 2" in bad[0]
    assert "clause 3.1 is filed under section 2" in bad[1]


def test_a_clause_under_a_foreign_section_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE + "\n### 2.3 迟到的条款\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "clause 2.3 is filed under section 3" in bad[0]


def test_a_clause_before_any_section_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, "### 1.1 孤立的条款\n\n## 0. 两条轨道\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "clause 1.1 is filed under section none" in bad[0]


def test_a_section_must_open_at_clause_one(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("### 3.1 冻结数据", "### 3.2 冻结数据"))
    bad = arm(root)
    assert len(bad) == 1
    assert "section 3 opens at clause 2, not 1" in bad[0]


def test_a_skipped_clause_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE + "\n### 3.3 迟到的条款\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "section 3 jumps from clause 1 to 3" in bad[0]


def test_a_repeated_clause_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE + "\n### 3.1 重复的条款\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "section 3 jumps from clause 1 to 1" in bad[0]


def test_two_faults_are_both_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("## 3. G2：精度回顾", "## 4. G2：精度回顾")
          .replace("### 3.1 冻结数据", "### 4.2 冻结数据"))
    bad = arm(root)
    assert len(bad) == 2
    assert any("skips from section 2 to 4" in one for one in bad)
    assert any("section 4 opens at clause 2, not 1" in one for one in bad)


def test_headings_without_numbers_are_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE + "\n## 未编号的小节\n\n### 必跑\n\n#### 9.9 深一层\n")
    assert arm(root) == []


def test_a_page_with_no_sections_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, "# 发布标准\n\n没有任何编号小节。\n")
    assert arm(root) == []


def test_the_real_page_counts_its_sections(arm, tmp_path):
    text = (ROOT / "docs" / "RELEASE_STANDARD.md").read_text(encoding="utf-8")
    tops = [line for line in text.splitlines() if line.startswith("## ")]
    subs = [line for line in text.splitlines() if line.startswith("### ")]
    assert len([one for one in tops if one[3:4].isdigit()]) == 11
    assert len([one for one in subs if one[4:5].isdigit()]) == 17


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_standard_clauses = %s(root)" % ARM in text
    assert "the release standard's clause numbers no longer run without a gap: " in text


def test_the_docstring_states_what_it_measured(arm):
    assert "Measured: 11 sections" in (arm.__doc__ or "")
    assert "Not judged:" in (arm.__doc__ or "")
