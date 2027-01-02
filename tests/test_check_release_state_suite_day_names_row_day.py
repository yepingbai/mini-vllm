"""A suite record must state the day its ledger row is created."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_suite_is_recorded_on_the_day_its_row_is_created_unbound


def _dirs(tmp_path, run="190631"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    return gate


def _suite(gate, stamp):
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": stamp}), encoding="utf-8")


def _row(tmp_path, stamp, run="190631"):
    path = tmp_path / "benchmarks" / "ledger" / f"{run}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"created_at": stamp}), encoding="utf-8")


def test_a_tree_without_ledger_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_without_gates_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    _row(tmp_path, "2027-01-02T19:20:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_with_no_suite_record_is_not_judged(tmp_path):
    _dirs(tmp_path)
    _row(tmp_path, "2027-01-02T19:20:00+08:00")
    assert ARM(tmp_path) == []


def test_one_day_on_both_sides_is_silent(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "2027-01-02T19:20:00+08:00")
    assert ARM(tmp_path) == []


def test_a_suite_run_before_midnight_and_a_row_after_it_are_reported(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T23:58:00+08:00")
    _row(tmp_path, "2027-01-03T00:04:00+08:00")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "2027-01-02" in bad[0] and "2027-01-03" in bad[0]


def test_a_row_written_days_later_is_reported(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "2027-01-05T09:00:00+08:00")
    assert len(ARM(tmp_path)) == 1


def test_the_finding_names_the_round_it_read(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "2027-01-05T09:00:00+08:00")
    assert "190631" in ARM(tmp_path)[0]


def test_each_broken_row_is_named_once(tmp_path):
    for run, day in (("190631", "2027-01-05"), ("190632", "2027-01-04")):
        _suite(_dirs(tmp_path, run), "2027-01-02T19:17:00+08:00")
        _row(tmp_path, f"{day}T09:00:00+08:00", run)
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert sorted(b.split(":")[0] for b in bad) == ["190631", "190632"]


def test_a_suite_stamp_that_is_not_a_day_is_not_judged(tmp_path):
    _suite(_dirs(tmp_path), "19:17:00")
    _row(tmp_path, "2027-01-05T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_stamp_that_is_not_a_day_is_not_judged(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "19:20:00")
    assert ARM(tmp_path) == []


def test_a_suite_stamp_with_no_dashes_is_not_a_day(tmp_path):
    _suite(_dirs(tmp_path), "20270102T19:17:00")
    _row(tmp_path, "2027-01-05T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_stamp_with_no_dashes_is_not_a_day(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "20270105T09:00:00")
    assert ARM(tmp_path) == []


def test_a_day_with_letters_is_not_a_calendar_day(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "2027-01-XXT09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_numeric_suite_stamp_is_not_judged(tmp_path):
    _suite(_dirs(tmp_path), 20270102)
    _row(tmp_path, "2027-01-05T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_numeric_row_stamp_is_not_judged(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, 20270105)
    assert ARM(tmp_path) == []


def test_a_suite_record_that_is_not_an_object_is_not_judged(tmp_path):
    gate = _dirs(tmp_path)
    (gate / "pytest.json").write_text("[]", encoding="utf-8")
    _row(tmp_path, "2027-01-05T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_that_is_not_an_object_is_not_judged(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    path = tmp_path / "benchmarks" / "ledger" / "190631.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_short_stamp_is_not_judged(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "2027-01")
    assert ARM(tmp_path) == []


def test_an_unbroken_round_is_silent(tmp_path):
    _suite(_dirs(tmp_path), "2027-01-02T19:17:00+08:00")
    _row(tmp_path, "2027-01-02T19:20:00+08:00")
    assert ARM(tmp_path) == []
