"""Tests for the published-bar arm.

``_standard_states_the_golden_set_the_tree_holds_unbound`` binds the standard's
``<n> 条固定`` / ``<n> tokens`` / ``<n>/<m>`` bar to the frozen
``benchmarks/golden/golden.json`` set on disk.
"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_standard_states_the_golden_set_the_tree_holds_unbound"

PAGE = """# 发布标准

## 3. G2：精度回顾

### 3.1 冻结数据

- 文件：`benchmarks/golden/golden.json`
- 内容：12 条固定 prompt，每条 greedy 生成 16 tokens 的参考 token ids；

### 3.2 通过标准

| 指标 | 阈值 |
| --- | --- |
| `exact_match` | **12/12 = 100%** |
| `token_agreement` | **100%** |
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


def _root(tmp_path, cases=12, tokens=16, lengths=None):
    (tmp_path / "docs").mkdir()
    (tmp_path / "benchmarks" / "golden").mkdir(parents=True)
    (tmp_path / "docs" / "RELEASE_STANDARD.md").write_text(PAGE, encoding="utf-8")
    lengths = lengths or [tokens] * cases
    frozen = {
        "generation": {"max_new_tokens": tokens, "temperature": 0.0},
        "accuracy_cases": [
            {"id": "acc-%02d" % (n + 1), "expected_token_ids": [0] * lengths[n]}
            for n in range(cases)
        ],
        "perf_cases": [],
    }
    (tmp_path / "benchmarks" / "golden" / "golden.json").write_text(
        json.dumps(frozen), encoding="utf-8"
    )
    return tmp_path


def test_the_real_page_states_the_real_set(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_missing_golden_file_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "golden" / "golden.json").unlink()
    assert arm(root) == []


def test_a_matching_pair_is_fine(arm, tmp_path):
    root = _root(tmp_path)
    assert arm(root) == []


def test_a_grown_set_outgrows_the_stated_count(arm, tmp_path):
    root = _root(tmp_path, cases=13)
    bad = arm(root)
    assert any("describes 12 条固定 prompt, but benchmarks/golden/golden.json holds 13" in one for one in bad)


def test_a_shrunk_set_undercuts_the_stated_count(arm, tmp_path):
    root = _root(tmp_path, cases=11)
    bad = arm(root)
    assert any("holds 11 accuracy cases" in one for one in bad)


def test_a_changed_generation_length_is_reported(arm, tmp_path):
    root = _root(tmp_path, tokens=8)
    bad = arm(root)
    assert any("says each prompt generates 16 tokens" in one and "max_new_tokens is 8" in one for one in bad)


def test_a_case_with_the_wrong_token_count_is_reported(arm, tmp_path):
    root = _root(tmp_path, lengths=[16] * 11 + [8])
    bad = arm(root)
    assert any("case acc-12" in one and "holds 8 expected tokens" in one for one in bad)


def test_a_bar_that_outgrows_the_set_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    (root / "docs" / "RELEASE_STANDARD.md").write_text(
        PAGE.replace("**12/12 = 100%**", "**13/13 = 100%**"), encoding="utf-8"
    )
    bad = arm(root)
    assert any("sets the exact_match bar to 13/13, but the golden file holds 12" in one for one in bad)


def test_a_bar_that_undercuts_the_set_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    (root / "docs" / "RELEASE_STANDARD.md").write_text(
        PAGE.replace("**12/12 = 100%**", "**11/12 = 100%**"), encoding="utf-8"
    )
    bad = arm(root)
    assert any("sets the exact_match bar to 11/12" in one for one in bad)


def test_a_page_without_numbers_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    (root / "docs" / "RELEASE_STANDARD.md").write_text("# 发布标准\n\n没有数字。\n", encoding="utf-8")
    assert arm(root) == []


def test_a_golden_file_without_generation_is_not_judged_for_lengths(arm, tmp_path):
    root = _root(tmp_path)
    frozen = json.loads((root / "benchmarks" / "golden" / "golden.json").read_text())
    frozen.pop("generation")
    (root / "benchmarks" / "golden" / "golden.json").write_text(json.dumps(frozen), encoding="utf-8")
    assert arm(root) == []


def test_an_empty_case_list_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    frozen = json.loads((root / "benchmarks" / "golden" / "golden.json").read_text())
    frozen["accuracy_cases"] = []
    (root / "benchmarks" / "golden" / "golden.json").write_text(json.dumps(frozen), encoding="utf-8")
    assert arm(root) == []


def test_an_unreadable_golden_file_is_skipped(arm, tmp_path):
    root = _root(tmp_path)
    (root / "benchmarks" / "golden" / "golden.json").write_text("{not json", encoding="utf-8")
    assert arm(root) == []


def test_two_disagreements_are_both_reported(arm, tmp_path):
    root = _root(tmp_path, cases=13, tokens=8)
    bad = arm(root)
    assert len(bad) == 2 or len(bad) == 3
    assert any("条固定 prompt" in one for one in bad)
    assert any("max_new_tokens is 8" in one for one in bad)


def test_the_real_golden_set_counts_its_cases(arm):
    frozen = json.loads((ROOT / "benchmarks" / "golden" / "golden.json").read_text())
    cases = frozen["accuracy_cases"]
    assert len(cases) == 12
    assert frozen["generation"]["max_new_tokens"] == 16
    assert {len(case["expected_token_ids"]) for case in cases} == {16}


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_standard_golden = %s(root)" % ARM in text
    assert "the standard's accuracy bar is not the frozen set's own numbers: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: the page states 12 cases" in doc
    assert "Not judged:" in doc
