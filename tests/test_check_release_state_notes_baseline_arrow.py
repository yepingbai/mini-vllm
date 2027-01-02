"""A row that writes "A 文件 B 例 → C 文件 D 例" must start where it recorded."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_row_s_notes_open_with_the_suite_it_started_from_unbound


def _tree(tmp_path, rid="123456", notes=None, base=(9, 90), suite=True, baseline=None):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "results" / "gates" / rid).mkdir(parents=True, exist_ok=True)
    record = {"files": 10, "passed": 100, "new_tests": 19}
    if baseline is None:
        record["baseline"] = {"files": base[0], "passed": base[1]}
    else:
        record["baseline"] = baseline
    if suite:
        (tmp_path / "benchmarks" / "results" / "gates" / rid / "pytest.json").write_text(
            json.dumps(record), encoding="utf-8")
    row = {"run_id": rid}
    if notes is not None:
        row["notes"] = notes
    (tmp_path / "benchmarks" / "ledger" / f"{rid}.json").write_text(
        json.dumps(row), encoding="utf-8")
    return tmp_path


def test_a_tree_without_the_ledger_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_row_with_no_notes_is_silent(tmp_path):
    _tree(tmp_path)
    assert ARM(tmp_path) == []


def test_notes_without_an_arrow_are_silent(tmp_path):
    _tree(tmp_path, notes="套件 9 文件 90 例。")
    assert ARM(tmp_path) == []


def test_an_arrow_from_the_recorded_baseline_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 9 文件 90 例 → 10 文件 100 例。")
    assert ARM(tmp_path) == []


def test_an_arrow_from_a_different_file_count_is_a_break(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "8 文件 90 例" in bad[0]


def test_an_arrow_from_a_different_pass_count_is_a_break(tmp_path):
    _tree(tmp_path, notes="套件 9 文件 91 例 → 10 文件 100 例。")
    assert len(ARM(tmp_path)) == 1


def test_the_message_names_the_row_and_the_baseline(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。")
    assert "ledger/123456.json" in ARM(tmp_path)[0]
    assert "baseline of 9 files and 90 passed" in ARM(tmp_path)[0]


def test_the_counts_after_the_arrow_are_not_judged(tmp_path):
    _tree(tmp_path, notes="套件 9 文件 90 例 → 77 文件 777 例。")
    assert ARM(tmp_path) == []


def test_an_arrow_with_spaces_around_it_is_judged(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 →  10 文件 100 例。")
    assert len(ARM(tmp_path)) == 1


def test_an_arrow_without_spaces_is_judged(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例→10 文件 100 例。")
    assert len(ARM(tmp_path)) == 1


def test_a_row_without_a_pytest_json_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。", suite=False)
    assert ARM(tmp_path) == []


def test_a_record_with_an_integer_baseline_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。", baseline=700)
    assert ARM(tmp_path) == []


def test_a_record_whose_baseline_lacks_the_counts_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。", baseline={"files": 9})
    assert ARM(tmp_path) == []


def test_a_record_that_does_not_parse_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。")
    (tmp_path / "benchmarks" / "results" / "gates" / "123456" / "pytest.json").write_text(
        "{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_that_does_not_parse_is_silent(tmp_path):
    _tree(tmp_path, notes="套件 8 文件 90 例 → 10 文件 100 例。")
    (tmp_path / "benchmarks" / "ledger" / "123456.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_whose_notes_is_not_a_string_is_silent(tmp_path):
    _tree(tmp_path)
    (tmp_path / "benchmarks" / "ledger" / "123456.json").write_text(
        json.dumps({"run_id": "123456", "notes": ["x"]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_good_row_beside_a_bad_one_files_one_message(tmp_path):
    _tree(tmp_path, rid="111111", notes="套件 9 文件 90 例 → 10 文件 100 例。")
    _tree(tmp_path, rid="222222", notes="套件 3 文件 4 例 → 10 文件 100 例。")
    assert len(ARM(tmp_path)) == 1


def test_the_first_arrow_in_the_notes_is_the_one_judged(tmp_path):
    _tree(tmp_path, notes="先 1 文件 2 例 → 3 文件 4 例；套件 9 文件 90 例 → 10 文件 100 例。")
    assert len(ARM(tmp_path)) == 1


def test_a_baseline_of_zero_may_be_stated(tmp_path):
    _tree(tmp_path, notes="套件 0 文件 0 例 → 10 文件 100 例。", base=(0, 0))
    assert ARM(tmp_path) == []
