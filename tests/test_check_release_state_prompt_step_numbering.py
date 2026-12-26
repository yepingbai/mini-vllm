"""Tests for the cycle-prompt step-numbering arm.

``_prompt_steps_are_numbered_without_a_gap_unbound`` keeps
``docs/SCHEDULED_CYCLE_PROMPT.md``'s ``<n>)`` steps at 1..N, because other pages
cite those steps by number ("第 7 步时间盒").
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_prompt_steps_are_numbered_without_a_gap_unbound"

PAGE = """# 循环 Prompt

硬性规则：

- 绝不碰 main。

步骤：
1) 取锁。
2) 工作分支已建好。
3) 并行启动只读 specialist。
4) 把提案交给 TL。
5) 施工。
6) 门禁。
7) 时间盒。
8) 裁决。
9) 记录 + 发布产物。
10) 释放锁。
11) 最后只输出一行。

`timeout` 就是**第 7 步**时间盒用尽的那种收尾。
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
    page = root / "docs" / "SCHEDULED_CYCLE_PROMPT.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(text, encoding="utf-8")
    return page


def test_the_real_prompt_is_numbered(arm):
    assert arm(ROOT) == []


def test_a_missing_prompt_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_steps_one_to_three_in_order_are_fine(arm, tmp_path):
    _page(tmp_path, "1) a\n2) b\n3) c\n")
    assert arm(tmp_path) == []


def test_a_gap_is_reported(arm, tmp_path):
    _page(tmp_path, "1) a\n2) b\n4) d\n")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "step 4" in bad[0]
    assert "第 4 步" in bad[0]


def test_a_prompt_starting_at_two_is_reported_per_row(arm, tmp_path):
    _page(tmp_path, "2) a\n3) b\n")
    assert len(arm(tmp_path)) == 2


def test_a_repeated_number_is_reported(arm, tmp_path):
    _page(tmp_path, "1) a\n1) b\n2) c\n")
    assert len(arm(tmp_path)) == 2


def test_out_of_order_numbers_are_reported(arm, tmp_path):
    _page(tmp_path, "1) a\n3) c\n2) b\n")
    assert len(arm(tmp_path)) == 2


def test_step_zero_is_reported(arm, tmp_path):
    _page(tmp_path, "0) a\n1) b\n")
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "step 0" in bad[0]


def test_two_digit_steps_are_counted(arm, tmp_path):
    _page(tmp_path, "".join("%d) x\n" % n for n in range(1, 12)))
    assert arm(tmp_path) == []


def test_prose_bullets_and_tables_are_skipped(arm, tmp_path):
    _page(
        tmp_path,
        "# 标题\n\n- 绝不碰 main。\n| 1 | 表 |\n\n1) 第一步\n2) 第二步\n",
    )
    assert arm(tmp_path) == []


def test_an_indented_sub_item_is_not_a_step(arm, tmp_path):
    _page(tmp_path, "1) a\n   1) sub\n2) b\n")
    assert arm(tmp_path) == []


def test_a_number_without_the_bracket_space_is_not_a_step(arm, tmp_path):
    _page(tmp_path, "1)a\n2) b\n")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "step 2" in bad[0]


def test_a_markdown_heading_is_not_a_step(arm, tmp_path):
    _page(tmp_path, "## 1) 标题\n1) a\n2) b\n")
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_report(arm):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_prompt_steps = _prompt_steps_are_numbered_without_a_gap_unbound(root)\n"
    ) in source
    assert "the cycle prompt's step numbers no longer run 1..N: " in source
    assert "+ \"; \".join(bad_prompt_steps)" in source


def test_every_finding_names_the_page(arm, tmp_path):
    _page(tmp_path, "1) a\n5) e\n")
    bad = arm(tmp_path)
    assert bad
    for finding in bad:
        assert finding.startswith("docs/SCHEDULED_CYCLE_PROMPT.md")
