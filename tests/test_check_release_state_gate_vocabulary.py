"""Tests for the gate-vocabulary arm.

``_ledger_gate_keys_name_a_gate_the_standard_files_unbound`` binds the standard's
``| G<n> |`` table and its ``G<a>–G<b>`` prose range to the prefixes of the
``gates`` keys every ledger row writes.
"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_ledger_gate_keys_name_a_gate_the_standard_files_unbound"

PAGE = """# 发布标准

## 1. 门禁总表

| Gate | 名称 | 通过条件 |
| --- | --- | --- |
| G0 | Scope | TL APPROVED |
| G1 | Unit/CI | pytest 全绿 |
| G2 | Accuracy | 12/12 |
| G3 | Performance | perf_index ≥ 1.03 |
| G4 | Reproducibility | 同哈希 |
| G5 | Review | SIGNED |
| G6 | Merge hygiene | 线性历史 |
| G7 | Release | 人工审批 |

G0–G6 是**合入 prerelease** 的门禁。G7 是**发布到 main** 的门禁。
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
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    return tmp_path


def _page(root, text=PAGE):
    page = root / "docs" / "RELEASE_STANDARD.md"
    page.write_text(text, encoding="utf-8")
    return page


def _row(root, name, keys):
    (root / "benchmarks" / "ledger" / name).write_text(
        json.dumps({"run_id": name[:-5], "gates": {key: True for key in keys}}),
        encoding="utf-8",
    )


def test_the_real_archive_ticks_the_published_gates(arm):
    assert arm(ROOT) == []


def test_a_missing_page_is_not_judged(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_matching_page_and_row_are_fine(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _row(root, "010101.json", ["G0_scope", "G3_performance", "G6_merge"])
    assert arm(root) == []


def test_a_renumbered_table_row_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| G3 | Performance", "| G4 | Performance"))
    bad = arm(root)
    assert any("files G4 where G3 belongs" in one for one in bad)


def test_dropping_the_release_row_leaves_the_merge_range_intact(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| G7 | Release | 人工审批 |\n", ""))
    assert arm(root) == []


def test_dropping_a_merge_row_shifts_the_numbers(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| G2 | Accuracy | 12/12 |\n", ""))
    bad = arm(root)
    assert any("files G3 where G2 belongs" in one for one in bad)


def test_a_range_off_the_table_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("G0–G6 是", "G0–G9 是"))
    bad = arm(root)
    assert any("but the table files only G0..G7" in one for one in bad)


def test_a_range_not_opening_at_the_first_row_is_reported(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("G0–G6 是", "G1–G6 是"))
    bad = arm(root)
    assert any("but the table opens at G0" in one for one in bad)


def test_a_row_ticks_a_gate_the_table_dropped(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("| G2 | Accuracy | 12/12 |\n", ""))
    _row(root, "010101.json", ["G2_accuracy"])
    bad = arm(root)
    assert any("files gate G2_accuracy" in one for one in bad)


def test_a_row_without_a_square_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    (root / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"run_id": "010101"}), encoding="utf-8"
    )
    assert arm(root) == []


def test_a_key_without_a_gate_prefix_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _row(root, "010101.json", ["scope", "tests"])
    assert arm(root) == []


def test_a_page_without_a_table_is_not_judged(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, "# 发布标准\n\n没有门禁表。\n")
    _row(root, "010101.json", ["G9_whatever"])
    assert arm(root) == []


def test_a_page_without_a_range_is_still_read_for_its_table(arm, tmp_path):
    root = _root(tmp_path)
    _page(root, PAGE.replace("G0–G6 是**合入 prerelease** 的门禁。", ""))
    _row(root, "010101.json", ["G7_release"])
    assert arm(root) == []


def test_an_unreadable_row_is_skipped(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    (root / "benchmarks" / "ledger" / "010101.json").write_text("{not json", encoding="utf-8")
    assert arm(root) == []


def test_a_row_outside_the_table_still_reports_each_key(arm, tmp_path):
    root = _root(tmp_path)
    _page(root)
    _row(root, "010101.json", ["G9_extra", "G9_again"])
    bad = arm(root)
    assert len(bad) == 2


def test_the_real_table_counts_its_gates(arm):
    text = (ROOT / "docs" / "RELEASE_STANDARD.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| G") and line[3:4].isdigit()]
    assert len(rows) == 8
    assert "G0–G6 是" in text


def test_the_real_archive_uses_only_published_prefixes(arm):
    prefixes = set()
    for path in sorted((ROOT / "benchmarks" / "ledger").glob("*.json")):
        square = json.loads(path.read_text(encoding="utf-8")).get("gates")
        if isinstance(square, dict):
            prefixes.update(str(key).split("_")[0] for key in square)
    assert prefixes == {"G0", "G1", "G2", "G3", "G4", "G5", "G6"}


def test_the_arm_is_wired_into_the_run(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "bad_gate_vocabulary = %s(root)" % ARM in text
    assert "a ledger row ticks a gate the standard's table does not file: " in text


def test_the_docstring_states_what_it_measured(arm):
    doc = arm.__doc__ or ""
    assert "Measured: the table files 8 rows" in doc
    assert "Not judged:" in doc
