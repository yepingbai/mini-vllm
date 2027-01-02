"""A122: a pytest.json's raw summary must agree with its own tally fields."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, cycles=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, payload in (cycles if cycles is not None else [("001000", {})]):
        d = gates / name
        d.mkdir(parents=True)
        body = {"passed": 2160, "failed": 0, "errors": 0, "skipped": 0,
                "raw": "2160 passed, 1 warning"}
        body.update(payload)
        (d / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_pytest_raw_consistency(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_summary_line_that_matches_its_numbers_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_summary_passed_count_that_contradicts_the_field_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"passed": 8})]))
    assert len(rep) == 1
    assert "disagrees with itself" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_field_with_no_summary_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"raw": "all green"})]))
    assert len(rep) == 1
    assert "states no passed count" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_failed_tally_the_summary_hides_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"failed": 2})]))
    assert len(rep) == 1
    assert "failed=2" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_summary_tally_that_matches_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {
        "skipped": 3, "raw": "2160 passed, 3 skipped in 99s"})]))
    assert rep == []
    assert counts == [2, 2, 0]


def test_zero_tallies_need_no_mention(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {
        "passed": 5, "raw": "5 passed, 1 warning"})]))
    assert rep == []
    assert counts == [1, 1, 0]


def test_every_shipped_artifact_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {}), ("002000", {})]))
    assert rep == []
    assert counts == [2, 2, 0]


def test_an_artifact_with_no_summary_line_makes_no_claim(tmp_path):
    repo = _repo(tmp_path, [("001000", {"raw": None})])
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
