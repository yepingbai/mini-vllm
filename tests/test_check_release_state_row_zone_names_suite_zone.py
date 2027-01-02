"""A ledger row must be stamped in the zone its suite record is stamped in."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_row_is_stamped_in_the_zone_its_suite_record_is_stamped_unbound


def _dirs(tmp_path, run="202002-r3"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    return gate


def _pair(tmp_path, row_stamp, suite_stamp, run="202002-r3"):
    gate = _dirs(tmp_path, run)
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": suite_stamp}), encoding="utf-8")
    path = tmp_path / "benchmarks" / "ledger" / f"{run}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"created_at": row_stamp}), encoding="utf-8")
    return gate


def test_a_tree_without_ledger_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_without_gates_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "202002-r3.json").write_text("{}", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_with_no_suite_record_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", None)
    assert ARM(tmp_path) == []


def test_one_zone_on_both_sides_is_silent(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T20:07:00+08:00")
    assert ARM(tmp_path) == []


def test_two_zones_are_reported(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T12:07:00+00:00")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "+08:00" in bad[0] and "+00:00" in bad[0]


def test_the_finding_names_the_round_it_read(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T12:07:00+00:00")
    assert "202002-r3" in ARM(tmp_path)[0]


def test_each_broken_row_is_named_once(tmp_path):
    for run in ("202002-r3", "202002-r4"):
        _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T12:07:00+00:00", run)
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert sorted(b.split(":")[0] for b in bad) == ["202002-r3", "202002-r4"]


def test_a_compact_offset_is_the_same_zone(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+0800", "2027-01-02T20:07:00+08:00")
    assert ARM(tmp_path) == []


def test_a_row_stamp_without_an_offset_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00", "2027-01-02T12:07:00+00:00")
    assert ARM(tmp_path) == []


def test_a_suite_stamp_without_an_offset_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T12:07:00")
    assert ARM(tmp_path) == []


def test_a_numeric_row_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, 20270102203000, "2027-01-02T12:07:00+00:00")
    assert ARM(tmp_path) == []


def test_a_numeric_suite_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", 20270102120700)
    assert ARM(tmp_path) == []


def test_a_row_with_no_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, None, "2027-01-02T12:07:00+00:00")
    assert ARM(tmp_path) == []


def test_a_suite_record_that_is_not_an_object_is_not_judged(tmp_path):
    gate = _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T20:07:00+08:00")
    (gate / "pytest.json").write_text("[]", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_that_is_not_an_object_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T12:07:00+00:00")
    (tmp_path / "benchmarks" / "ledger" / "202002-r3.json").write_text("[]", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_zone_suffix_that_is_a_date_is_not_a_zone(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "recorded 2027-01-02")
    assert ARM(tmp_path) == []


def test_the_day_may_differ_while_the_zone_agrees(tmp_path):
    _pair(tmp_path, "2027-01-03T00:04:00+08:00", "2027-01-02T23:58:00+08:00")
    assert ARM(tmp_path) == []


def test_a_negative_offset_is_compared_too(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00-05:00", "2027-01-02T20:07:00-05:00")
    assert ARM(tmp_path) == []


def test_an_unbroken_round_is_silent(tmp_path):
    _pair(tmp_path, "2027-01-02T20:30:00+08:00", "2027-01-02T20:07:00+08:00")
    assert ARM(tmp_path) == []
