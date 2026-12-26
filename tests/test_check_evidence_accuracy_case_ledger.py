"""A178: an accuracy certificate's headline numbers must match its own case list."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, cert=None, name="accuracy.json"):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates" / "001001"
    gates.mkdir(parents=True)
    if cert is not None:
        (gates / name).write_text(json.dumps(cert), encoding="utf-8")
    return repo


def _case(i, exact):
    return {"id": "acc-%02d" % i, "exact": exact, "first_mismatch": None}


def _cert(total=2, exact=2, passed=True, cases=None):
    if cases is None:
        cases = [_case(1, True), _case(2, True)]
    return {"kind": "accuracy", "total": total, "exact": exact,
            "passed": passed, "cases": cases}


def _scan(repo):
    rep, counts = [], []
    ce.check_accuracy_case_ledger(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_consistent_certificate_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _cert()))
    assert rep == []
    assert counts == [1, 4, 0]


def test_a_lost_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _cert(total=3)))
    assert len(rep) == 1
    assert "A178-accuracy-case-ledger" in rep[0]["check"]
    assert "total=3 but 2 case(s) are listed" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_an_overstated_exact_count_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _cert(exact=1)))
    assert len(rep) == 1
    assert "exact=1 but 2 case(s) match" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_passed_against_a_partial_run_is_reported(tmp_path):
    cert = _cert(exact=1, passed=True)
    rep, counts = _scan(_repo(tmp_path, cert))
    assert len(rep) == 1
    assert "passed=True but exact=1 of total=2" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_a_repeated_case_id_is_reported(tmp_path):
    cases = [_case(1, True), _case(1, True)]
    rep, counts = _scan(_repo(tmp_path, _cert(cases=cases)))
    assert len(rep) == 1
    assert "case ids repeat (1 id(s) for 2 case(s))" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_the_certificate_path_and_line_are_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, _cert(total=9)))
    assert rep[0]["path"].endswith("001001/accuracy.json")
    assert rep[0]["line"]


def test_several_problems_are_reported_together(tmp_path):
    cert = _cert(total=5, exact=4, passed=False)
    rep, counts = _scan(_repo(tmp_path, cert))
    assert len(rep) == 1
    assert "total=5" in rep[0]["msg"]
    assert "exact=4" in rep[0]["msg"]
    assert counts == [1, 4, 1]


def test_a_certificate_without_cases_is_skipped(tmp_path):
    cert = {"kind": "accuracy", "total": 12, "exact": 12, "passed": True}
    rep, counts = _scan(_repo(tmp_path, cert))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_certificate_without_an_integer_total_is_skipped(tmp_path):
    cert = _cert()
    cert["total"] = "12"
    rep, counts = _scan(_repo(tmp_path, cert))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_boolean_total_is_skipped(tmp_path):
    cert = _cert()
    cert["total"] = True
    rep, counts = _scan(_repo(tmp_path, cert))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_case_without_an_id_still_counts(tmp_path):
    cases = [_case(1, True), {"exact": True}]
    rep, counts = _scan(_repo(tmp_path, _cert(cases=cases)))
    assert rep == []
    assert counts == [1, 4, 0]


def test_files_that_are_not_certificates_are_ignored(tmp_path):
    cert = _cert()
    rep, counts = _scan(_repo(tmp_path, cert, name="notes.json"))
    assert rep == []
    assert counts == [0, 0, 0]


def test_several_certificates_are_counted(tmp_path):
    repo = _repo(tmp_path, _cert())
    other = repo / "benchmarks" / "results" / "accuracy"
    other.mkdir(parents=True)
    (other / "accuracy.json").write_text(
        json.dumps(_cert(total=7)), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 8, 1]
