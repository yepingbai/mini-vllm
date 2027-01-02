"""Tests for the standard's file:line citation arm.

``_standard_file_line_citations_resolve_unbound`` binds every ``<path>:<line>``
citation in ``docs/RELEASE_STANDARD.md`` to a file the tree holds and a line
inside that file.
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_standard_file_line_citations_resolve_unbound"

PAGE = """# 发布标准

- 采样下限见 `tests/test_gate_min_samples.py:1`。
- 决策词表见 `check_release_state.py:42`。
- 忙锁语义见 `CYCLE_RUNBOOK.md:33`。
- 本页见 `docs/RELEASE_STANDARD.md:1`。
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


def _lines(n):
    return "".join("line %d\n" % (i + 1) for i in range(n))


def _root(tmp_path, page=PAGE):
    (tmp_path / "docs").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "docs" / "RELEASE_STANDARD.md").write_text(page, encoding="utf-8")
    (tmp_path / "docs" / "CYCLE_RUNBOOK.md").write_text(_lines(40), encoding="utf-8")
    (tmp_path / "scripts" / "check_release_state.py").write_text(_lines(50), encoding="utf-8")
    (tmp_path / "tests" / "test_gate_min_samples.py").write_text(_lines(5), encoding="utf-8")
    return tmp_path


def test_the_real_page_cites_real_lines(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_resolvable_citations_are_fine(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_scripts_file_resolves(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `check_release_state.py:42`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_a_docs_file_resolves(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `CYCLE_RUNBOOK.md:33`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_a_root_relative_path_resolves(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `docs/RELEASE_STANDARD.md:2`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_a_missing_file_is_reported(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `scripts/gone.py:1`。\n"
    bad = arm(_root(tmp_path, page=page))
    assert bad == ["docs/RELEASE_STANDARD.md cites scripts/gone.py:1, but no "
                   "scripts/gone.py is in the tree"]


def test_a_line_beyond_the_end_is_reported(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `tests/test_gate_min_samples.py:9`。\n"
    bad = arm(_root(tmp_path, page=page))
    assert bad == ["docs/RELEASE_STANDARD.md cites tests/test_gate_min_samples.py:9, "
                   "but tests/test_gate_min_samples.py holds 5 lines"]


def test_line_zero_is_reported(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `tests/test_gate_min_samples.py:0`。\n"
    bad = arm(_root(tmp_path, page=page))
    assert bad == ["docs/RELEASE_STANDARD.md cites tests/test_gate_min_samples.py:0, "
                   "but tests/test_gate_min_samples.py holds 5 lines"]


def test_the_last_line_is_inside(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `tests/test_gate_min_samples.py:5`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_two_dangling_citations_are_both_reported(arm, tmp_path):
    page = ("# 发布标准\n\n- 见 `scripts/a.py:1`。\n- 见 `scripts/b.py:2`。\n")
    bad = arm(_root(tmp_path, page=page))
    assert len(bad) == 2
    assert any("scripts/a.py:1" in one for one in bad)
    assert any("scripts/b.py:2" in one for one in bad)


def test_a_citation_without_a_line_is_not_judged(arm, tmp_path):
    page = "# 发布标准\n\n- 见 `scripts/gone.py`，没有行号。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_a_backticked_word_is_not_a_citation(arm, tmp_path):
    page = "# 发布标准\n\n- `exact_match`、`0.017459`、`20261130-004831`。\n"
    assert arm(_root(tmp_path, page=page)) == []


def test_the_real_page_cites_many_lines(arm):
    import re

    text = (ROOT / "docs" / "RELEASE_STANDARD.md").read_text(encoding="utf-8")
    pattern = re.compile(r"`([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|md|json|html|js|sh)):(\d+)`")
    assert len(pattern.findall(text)) >= 16


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_standard_citations = %s(root)" % ARM in text
    assert "the standard cites a line the tree does not hold: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: the page cites 16 lines across 12 files" in doc
    assert "Not judged:" in doc
