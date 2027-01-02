"""Tests for the worker-agent roster arm.

``_agent_table_files_the_count_the_page_claims_unbound`` requires the title's
``<n> 个干活 Agent``, the ``### 1.3`` heading's Chinese count, and the numbered
rows of the table under it to state the same number, with the rows running
1..N.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_agent_table_files_the_count_the_page_claims_unbound"

PAGE = """# 优化团队协议（Tech Leader + 8 个干活 Agent）

## 1. 角色

### 1.2 Tech Leader（TL）

TL 拍板。

### 1.3 八个干活 Agent

| # | 角色 |
| --- | --- |
| 1 | `attn-kv` |
| 2 | `gemm-linear` |
| 3 | `runtime-threads` |
| 4 | `prefill-sched` |
| 5 | `decode-sampling` |
| 6 | `memory-capacity` |
| 7 | `api-server` |
| 8 | `verification` |

---

## 2. 提案契约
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
    page = root / "docs" / "TEAM_PROTOCOL.md"
    page.write_text(text, encoding="utf-8")
    return page


def test_the_real_roster_files_the_count_it_claims(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_matching_page_is_fine(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    assert arm(root) == []


def test_a_title_claiming_more_agents_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("8 个干活 Agent", "9 个干活 Agent"))
    bad = arm(root)
    assert len(bad) == 1
    assert "title claims 9 worker agents, but its table files 8" in bad[0]


def test_a_heading_claiming_more_agents_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("### 1.3 八个干活 Agent", "### 1.3 九个干活 Agent"))
    bad = arm(root)
    assert len(bad) == 1
    assert "§1.3 claims 九 个 worker agents, but its table files 8" in bad[0]


def test_a_dropped_role_leaves_both_claims_standing(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| 8 | `verification` |\n", ""))
    bad = arm(root)
    assert len(bad) == 2
    assert any("title claims 8 worker agents, but its table files 7" in one for one in bad)
    assert any("§1.3 claims 八 个 worker agents, but its table files 7" in one for one in bad)


def test_a_row_number_gap_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| 3 | `runtime-threads` |", "| 4 | `runtime-threads` |"))
    bad = arm(root)
    assert any("row numbers no longer run 1..8: 4 is filed where 3 belongs" in one for one in bad)


def test_a_repeated_row_number_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| 2 | `gemm-linear` |", "| 1 | `gemm-linear` |"))
    bad = arm(root)
    assert any("row numbers no longer run 1..8: 1 is filed where 2 belongs" in one for one in bad)


def test_a_table_starting_at_two_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| 1 | `attn-kv` |", "| 2 | `attn-kv` |"))
    bad = arm(root)
    assert any("row numbers no longer run 1..8: 2 is filed where 1 belongs" in one for one in bad)


def test_a_title_without_a_count_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("（Tech Leader + 8 个干活 Agent）", "（Tech Leader + 干活 Agent）"))
    assert arm(root) == []


def test_a_heading_without_a_chinese_count_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("### 1.3 八个干活 Agent", "### 1.3 干活 Agent"))
    assert arm(root) == []


def test_a_page_without_a_table_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, "# 优化团队协议（Tech Leader + 8 个干活 Agent）\n\n### 1.3 八个干活 Agent\n\n无表。\n")
    assert arm(root) == []


def test_rows_outside_the_heading_are_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE + "\n## 9. 附录\n\n| 7 | 不是 roster 的一行 |\n")
    assert arm(root) == []


def test_a_chinese_ten_is_read_as_ten(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("### 1.3 八个干活 Agent", "### 1.3 十个干活 Agent"))
    bad = arm(root)
    assert len(bad) == 1
    assert "§1.3 claims 十 个 worker agents, but its table files 8" in bad[0]


def test_a_page_with_no_claims_and_a_table_is_fine(arm, tmp_path):
    root = _root(tmp_path)
    _page(
        root,
        "# 优化团队协议\n\n### 干活 Agent\n\n| # | 角色 |\n| --- | --- |\n| 1 | a |\n| 2 | b |\n",
    )
    assert arm(root) == []


def test_the_real_page_counts_its_roles(arm):
    text = (ROOT / "docs" / "TEAM_PROTOCOL.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| ") and line[2:3].isdigit()]
    assert len(rows) == 8
    assert "Tech Leader + 8 个干活 Agent" in text
    assert "### 1.3 八个干活 Agent" in text


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_agent_table = %s(root)" % ARM in text
    assert "the protocol's agent table no longer files the count its prose claims: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: title says 8" in doc
    assert "Not judged:" in doc
