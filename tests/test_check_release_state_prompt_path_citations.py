"""Tests for the cycle-prompt path-citation arm.

``_prompt_path_citations_resolve_in_the_tree_unbound`` requires every
``<path>:<line>`` the prompt cites to name a file the tree holds, with the cited
line inside that file.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_prompt_path_citations_resolve_in_the_tree_unbound"

PROMPT = """# 循环 Prompt

1) 取锁 `scripts/cycle_guard.py:310`。
2) 记账 `scripts/record_ledger.py:326`。
3) 口径见 `docs/RELEASE_STANDARD.md:361` 与 `docs/RELEASE_STANDARD.md:345-375`。
4) 只写 `docs/`，不碰 `benchmarks/golden/`。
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
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "cycle_guard.py").write_text(
        "\n".join("x" for _ in range(400)) + "\n", encoding="utf-8"
    )
    (tmp_path / "docs" / "RELEASE_STANDARD.md").write_text(
        "\n".join("y" for _ in range(400)) + "\n", encoding="utf-8"
    )
    return tmp_path


def _prompt(root, text=PROMPT):
    page = root / "docs" / "SCHEDULED_CYCLE_PROMPT.md"
    page.write_text(text, encoding="utf-8")
    return page


def test_the_real_prompt_cites_paths_the_tree_holds(arm):
    assert arm(ROOT) == []


def test_a_missing_prompt_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_resolving_citation_is_fine(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/cycle_guard.py:310`。\n")
    assert arm(root) == []


def test_a_missing_file_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/ghost.py:12`。\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "scripts/ghost.py:12" in bad[0]
    assert "no such file" in bad[0]


def test_a_citation_past_the_end_of_the_file_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/cycle_guard.py:401`。\n")
    bad = arm(root)
    assert len(bad) == 1
    assert "ends at 400 lines" in bad[0]


def test_a_range_is_judged_by_its_upper_end(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `docs/RELEASE_STANDARD.md:345-401`。\n")
    assert len(arm(root)) == 1
    _prompt(root, "见 `docs/RELEASE_STANDARD.md:345-375`。\n")
    assert arm(root) == []


def test_the_last_line_is_in_range(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/cycle_guard.py:400`。\n")
    assert arm(root) == []


def test_a_path_without_a_line_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "只写 `docs/`，不碰 `benchmarks/golden/`。\n")
    assert arm(root) == []


def test_a_repeated_citation_is_reported_once(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/ghost.py:7` 与 `scripts/ghost.py:7`。\n")
    assert len(arm(root)) == 1


def test_two_distinct_citations_are_both_reported(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/ghost.py:7` 与 `scripts/other.py:9`。\n")
    bad = arm(root)
    assert len(bad) == 2
    assert "ghost.py" in bad[0]
    assert "other.py" in bad[1]


def test_a_token_outside_the_cited_directories_is_not_read(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `vendor/thing.py:999`。\n")
    assert arm(root) == []


def test_a_bare_module_name_is_not_a_path(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/cycle_guard` 与 `mini_vllm.engine`。\n")
    assert arm(root) == []


def test_prose_without_backticks_is_not_read(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 scripts/ghost.py:12 但没有反引号。\n")
    assert arm(root) == []


def test_the_arm_is_wired_into_the_report(arm):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_prompt_path_citations = "
        "_prompt_path_citations_resolve_in_the_tree_unbound(root)\n"
    ) in source
    assert "the cycle prompt cites a path the tree cannot answer: " in source
    assert "+ \"; \".join(bad_prompt_path_citations)" in source


def test_a_renamed_script_is_what_the_arm_catches(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/cycle_guard.py:310`。\n")
    assert arm(root) == []
    (root / "scripts" / "cycle_guard.py").rename(root / "scripts" / "guard.py")
    assert len(arm(root)) == 1


def test_a_shrunk_file_is_what_the_arm_catches(arm, tmp_path):
    root = _root(tmp_path)
    _prompt(root, "见 `scripts/cycle_guard.py:310`。\n")
    assert arm(root) == []
    (root / "scripts" / "cycle_guard.py").write_text("x\n", encoding="utf-8")
    assert len(arm(root)) == 1
