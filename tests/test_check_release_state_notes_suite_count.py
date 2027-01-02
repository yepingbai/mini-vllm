"""A ledger row that writes its suite as "N 文件 M 例" must state the counts it ran."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_row_s_notes_state_the_suite_it_ran_unbound


def _tree(tmp_path, rid="123456", notes=None, files=10, passed=100, suite=True):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "results" / "gates" / rid).mkdir(parents=True, exist_ok=True)
    row = {"run_id": rid}
    if notes is not None:
        row["notes"] = notes
    (tmp_path / "benchmarks" / "ledger" / f"{rid}.json").write_text(
        json.dumps(row), encoding="utf-8")
    if suite:
        (tmp_path / "benchmarks" / "results" / "gates" / rid / "pytest.json").write_text(
            json.dumps({"files": files, "passed": passed}), encoding="utf-8")
    return tmp_path


def test_a_tree_without_the_ledger_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_row_with_no_notes_is_silent(tmp_path):
    _tree(tmp_path)
    assert ARM(tmp_path) == []


def test_notes_without_counts_are_silent(tmp_path):
    _tree(tmp_path, notes="只读检查臂轮，未跑门禁。")
    assert ARM(tmp_path) == []


def test_notes_stating_the_recorded_counts_are_silent(tmp_path):
    _tree(tmp_path, notes="套件 9 文件 90 例 → 10 文件 100 例。")
    assert ARM(tmp_path) == []


def test_notes_understating_the_file_count_are_a_break(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 100 例。")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "8 文件 100 例" in bad[0]


def test_notes_overstating_the_pass_count_are_a_break(tmp_path):
    _tree(tmp_path, notes="套件 10 文件 101 例。")
    assert len(ARM(tmp_path)) == 1


def test_the_message_names_the_row_and_the_record(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 100 例。", files=10, passed=100)
    assert "ledger/123456.json" in ARM(tmp_path)[0]
    assert "10 files" in ARM(tmp_path)[0]


def test_the_last_pair_is_the_one_judged(tmp_path):
    _tree(tmp_path, notes="套件 7 文件 70 例 → 10 文件 100 例。")
    assert ARM(tmp_path) == []


def test_an_earlier_pair_alone_is_not_judged(tmp_path):
    _tree(tmp_path, notes="先跑 7 文件 70 例，随后收尾。")
    assert len(ARM(tmp_path)) == 1


def test_two_bad_pairs_file_one_message(tmp_path):
    _tree(tmp_path, notes="套件 1 文件 2 例；套件 3 文件 4 例。")
    assert len(ARM(tmp_path)) == 1


def test_a_row_without_a_pytest_json_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 100 例。", suite=False)
    assert ARM(tmp_path) == []


def test_a_record_with_a_non_integer_count_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 100 例。", files="ten")
    assert ARM(tmp_path) == []


def test_a_record_that_does_not_parse_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 100 例。")
    (tmp_path / "benchmarks" / "results" / "gates" / "123456" / "pytest.json").write_text(
        "{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_that_does_not_parse_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 100 例。")
    (tmp_path / "benchmarks" / "ledger" / "123456.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_the_grandfathered_row_is_silent(tmp_path):
    _tree(tmp_path, rid="073245", notes="套件 8 文件 100 例。")
    assert ARM(tmp_path) == []


def test_a_good_row_beside_a_bad_one_files_one_message(tmp_path):
    _tree(tmp_path, rid="111111", notes="套件 10 文件 100 例。")
    _tree(tmp_path, rid="222222", notes="套件 3 文件 4 例。")
    assert len(ARM(tmp_path)) == 1


def test_the_pair_may_sit_anywhere_in_the_notes(tmp_path):
    _tree(tmp_path, notes="新臂落地；套件 10 文件 100 例（new_tests 19）。性能路由已穷尽。")
    assert ARM(tmp_path) == []


def test_a_pair_split_by_other_words_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 10 个文件 100 个例。")
    assert ARM(tmp_path) == []


def test_a_row_whose_notes_is_not_a_string_is_silent(tmp_path):
    _tree(tmp_path, notes=None)
    (tmp_path / "benchmarks" / "ledger" / "123456.json").write_text(
        json.dumps({"run_id": "123456", "notes": 7}), encoding="utf-8")
    assert ARM(tmp_path) == []
