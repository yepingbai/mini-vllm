"""A row whose notes count "new_tests N" must count the cases it really added."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_row_s_notes_state_the_new_tests_it_added_unbound


def _tree(tmp_path, rid="123456", notes=None, new_tests=19, suite=True, row=None):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "results" / "gates" / rid).mkdir(parents=True, exist_ok=True)
    record = {"files": 10, "passed": 100}
    if new_tests is not None:
        record["new_tests"] = new_tests
    if suite:
        (tmp_path / "benchmarks" / "results" / "gates" / rid / "pytest.json").write_text(
            json.dumps(record), encoding="utf-8")
    payload = {"run_id": rid} if row is None else dict(row)
    if notes is not None:
        payload["notes"] = notes
    (tmp_path / "benchmarks" / "ledger" / f"{rid}.json").write_text(
        json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_tree_without_the_ledger_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_row_with_no_notes_is_silent(tmp_path):
    _tree(tmp_path)
    assert ARM(tmp_path) == []


def test_notes_naming_no_count_are_silent(tmp_path):
    _tree(tmp_path, notes="只读检查臂轮，未跑门禁。")
    assert ARM(tmp_path) == []


def test_notes_stating_the_recorded_count_are_silent(tmp_path):
    _tree(tmp_path, notes="套件 782 文件 12542 例 → 783 文件 12561 例（new_tests 19）。")
    assert ARM(tmp_path) == []


def test_notes_stating_a_larger_count_are_a_break(tmp_path):
    _tree(tmp_path, notes="（new_tests 20）")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "new_tests 20" in bad[0]


def test_notes_stating_a_smaller_count_are_a_break(tmp_path):
    _tree(tmp_path, notes="（new_tests 5）")
    assert len(ARM(tmp_path)) == 1


def test_the_message_names_the_row_and_the_record(tmp_path):
    _tree(tmp_path, notes="（new_tests 5）", new_tests=19)
    assert "ledger/123456.json" in ARM(tmp_path)[0]
    assert "records 19" in ARM(tmp_path)[0]


def test_a_count_written_without_parentheses_is_judged(tmp_path):
    _tree(tmp_path, notes="new_tests 4 only", new_tests=19)
    assert len(ARM(tmp_path)) == 1


def test_a_count_split_from_its_word_is_silent(tmp_path):
    _tree(tmp_path, notes="（new_tests=4）", new_tests=19)
    assert ARM(tmp_path) == []


def test_the_first_count_in_the_notes_is_the_one_judged(tmp_path):
    _tree(tmp_path, notes="new_tests 4 之后再补，最后 new_tests 19。", new_tests=19)
    assert len(ARM(tmp_path)) == 1


def test_a_row_without_a_pytest_json_is_silent(tmp_path):
    _tree(tmp_path, notes="（new_tests 4）", suite=False)
    assert ARM(tmp_path) == []


def test_a_record_without_new_tests_is_silent(tmp_path):
    _tree(tmp_path, notes="（new_tests 4）", new_tests=None)
    assert ARM(tmp_path) == []


def test_a_record_with_a_non_integer_count_is_silent(tmp_path):
    _tree(tmp_path, notes="（new_tests 4）", new_tests="19")
    assert ARM(tmp_path) == []


def test_a_record_that_does_not_parse_is_silent(tmp_path):
    _tree(tmp_path, notes="（new_tests 4）")
    (tmp_path / "benchmarks" / "results" / "gates" / "123456" / "pytest.json").write_text(
        "{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_that_does_not_parse_is_silent(tmp_path):
    _tree(tmp_path, notes="（new_tests 4）")
    (tmp_path / "benchmarks" / "ledger" / "123456.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_whose_notes_is_not_a_string_is_silent(tmp_path):
    _tree(tmp_path, row={"run_id": "123456", "notes": 7})
    assert ARM(tmp_path) == []


def test_a_good_row_beside_a_bad_one_files_one_message(tmp_path):
    _tree(tmp_path, rid="111111", notes="（new_tests 19）", new_tests=19)
    _tree(tmp_path, rid="222222", notes="（new_tests 3）", new_tests=19)
    assert len(ARM(tmp_path)) == 1


def test_a_zero_count_may_be_stated(tmp_path):
    _tree(tmp_path, notes="（new_tests 0）", new_tests=0)
    assert ARM(tmp_path) == []


def test_a_stated_zero_over_a_recorded_nineteen_is_a_break(tmp_path):
    _tree(tmp_path, notes="（new_tests 0）", new_tests=19)
    assert len(ARM(tmp_path)) == 1
