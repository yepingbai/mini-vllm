"""A ledger row must be created on the day its filing was written."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_row_is_created_on_the_day_its_filing_was_written_unbound


def _dirs(tmp_path, run="182443"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    return gate


def _filing(gate, stamp):
    (gate / "proposals.json").write_text(json.dumps({"filed_at": stamp}), encoding="utf-8")


def _row(tmp_path, stamp, run="182443"):
    path = tmp_path / "benchmarks" / "ledger" / f"{run}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"created_at": stamp}), encoding="utf-8")


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_row_with_no_filing_is_not_judged(tmp_path):
    _row(tmp_path, "2027-01-02T18:31:00+08:00")
    assert ARM(tmp_path) == []


def test_one_day_on_both_sides_is_silent(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, "2027-01-02T18:44:00+08:00")
    assert ARM(tmp_path) == []


def test_two_different_days_are_reported(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "2027-01-02" in bad[0] and "2027-01-04" in bad[0]


def test_the_finding_names_the_round_it_read(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert "182443" in ARM(tmp_path)[0]


def test_the_time_within_the_day_is_not_compared(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T23:58:00+08:00")
    _row(tmp_path, "2027-01-02T00:01:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_with_no_created_at_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    (tmp_path / "benchmarks" / "ledger" / "182443.json").write_text(
        json.dumps({"run_id": "182443"}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_filing_with_no_filed_at_is_not_judged(tmp_path):
    gate = _dirs(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"cycle": "182443"}), encoding="utf-8")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_blank_stamp_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "   ")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_stamp_shorter_than_a_date_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "2027-01")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_stamp_shorter_than_a_date_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, "2027")
    assert ARM(tmp_path) == []


def test_a_stamp_without_a_date_shape_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "not a stamp at all")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_stamp_without_a_date_shape_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, "yesterday-ish")
    assert ARM(tmp_path) == []


def test_a_stamp_that_is_not_text_is_not_judged(tmp_path):
    gate = _dirs(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": 20270102}), encoding="utf-8")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_stamp_that_is_not_text_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, 20270104)
    assert ARM(tmp_path) == []


def test_a_row_that_is_not_an_object_is_not_judged(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    (tmp_path / "benchmarks" / "ledger" / "182443.json").write_text(
        json.dumps(["2027-01-04"]), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    _filing(_dirs(tmp_path), "2027-01-02T18:24:43+08:00")
    _row(tmp_path, "2027-01-02T18:44:00+08:00")
    other = tmp_path / "benchmarks" / "results" / "gates" / "180001"
    other.mkdir(parents=True, exist_ok=True)
    (other / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-03T01:00:00+08:00"}),
                                          encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger" / "180001.json").write_text(
        json.dumps({"created_at": "2027-01-05T01:00:00+08:00"}), encoding="utf-8"
    )
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "180001" in bad[0]


def test_a_broken_filing_is_not_judged(tmp_path):
    gate = _dirs(tmp_path)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    _row(tmp_path, "2027-01-04T09:00:00+08:00")
    assert ARM(tmp_path) == []


def test_the_real_archive_is_green(tmp_path):
    assert ARM(ROOT) == []
