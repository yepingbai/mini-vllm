"""A suite record must not precede the filing that approved its round."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_suite_is_recorded_after_the_filing_that_approved_it_unbound


def _dirs(tmp_path, run="194445"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    return gate


def _pair(tmp_path, filed_at, recorded_at, run="194445"):
    gate = _dirs(tmp_path, run)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": filed_at}), encoding="utf-8")
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": recorded_at}), encoding="utf-8")
    path = tmp_path / "benchmarks" / "ledger" / f"{run}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": run}), encoding="utf-8")
    return gate


def test_a_tree_without_ledger_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_tree_without_gates_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "ledger" / "194445.json").write_text("{}", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_with_no_filing_is_not_judged(tmp_path):
    gate = _dirs(tmp_path)
    (gate / "pytest.json").write_text(json.dumps({"recorded_at": "2027-01-02T20:00:00+08:00"}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger" / "194445.json").write_text("{}", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_with_no_suite_record_is_not_judged(tmp_path):
    gate = _dirs(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"filed_at": "2027-01-02T19:48:00+08:00"}), encoding="utf-8")
    (tmp_path / "benchmarks" / "ledger" / "194445.json").write_text("{}", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_recorded_after_its_filing_is_silent(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T20:07:00+08:00")
    assert ARM(tmp_path) == []


def test_a_suite_recorded_at_the_same_second_is_silent(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:48:00+08:00")
    assert ARM(tmp_path) == []


def test_a_suite_recorded_before_its_filing_is_reported(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12:00+08:00")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "19:48:00" in bad[0] and "19:12:00" in bad[0]


def test_the_finding_names_the_round_it_read(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12:00+08:00")
    assert "194445" in ARM(tmp_path)[0]


def test_each_broken_row_is_named_once(tmp_path):
    for run in ("194445", "194446"):
        _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12:00+08:00", run)
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert sorted(b.split(":")[0] for b in bad) == ["194445", "194446"]


def test_a_pair_that_names_two_days_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T23:57:00+08:00", "2027-01-03T00:37:00+08:00")
    assert ARM(tmp_path) == []


def test_a_short_filing_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48", "2027-01-02T19:12:00+08:00")
    assert ARM(tmp_path) == []


def test_a_short_suite_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12")
    assert ARM(tmp_path) == []


def test_a_numeric_filing_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, 20270102194800, "2027-01-02T19:12:00+08:00")
    assert ARM(tmp_path) == []


def test_a_numeric_suite_stamp_is_not_judged(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", 20270102191200)
    assert ARM(tmp_path) == []


def test_a_filing_record_that_is_not_an_object_is_not_judged(tmp_path):
    gate = _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12:00+08:00")
    (gate / "proposals.json").write_text("[]", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_suite_record_that_is_not_an_object_is_not_judged(tmp_path):
    gate = _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12:00+08:00")
    (gate / "pytest.json").write_text("[]", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_row_is_read_by_its_stem_not_by_a_field(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T19:12:00+08:00")
    (tmp_path / "benchmarks" / "ledger" / "194445.json").write_text("{}", encoding="utf-8")
    bad = ARM(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("194445:")


def test_stamps_are_compared_as_times_not_as_strings(tmp_path):
    _pair(tmp_path, "2027-01-02T09:00:00+08:00", "2027-01-02T10:00:00+08:00")
    assert ARM(tmp_path) == []


def test_an_unbroken_round_is_silent(tmp_path):
    _pair(tmp_path, "2027-01-02T19:48:00+08:00", "2027-01-02T20:07:00+08:00")
    assert ARM(tmp_path) == []
