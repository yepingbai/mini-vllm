"""A171: the accuracy summary a gate record copies is the certificate beside it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CERT = {
    "kind": "accuracy",
    "mode": "teacher_forced",
    "exact": 12,
    "total": 12,
    "token_agreement": 1.0,
    "passed": True,
    "invalid_token_ids": [],
    "git_commit": "b75dee48baf960afe7bc2b7282039e8dc72b9126",
}


class _Drop(object):
    pass


_DROP = _Drop()


def _cert(changes=None):
    cert = json.loads(json.dumps(CERT))
    for field, value in (changes or {}).items():
        cert[field] = value
    return cert


def _claim(changes=None, record="no_gate.json"):
    claim = {"artifact": "benchmarks/results/gates/001001/accuracy.json"}
    for field in ce.A171_FIELDS:
        if field in CERT:
            claim[field] = CERT[field]
    for field, value in (changes or {}).items():
        claim[field] = value
    return claim


def _repo(tmp_path, cert=None, claim=None, records=("no_gate.json",)):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    (g / "accuracy.json").write_text(json.dumps(_cert() if cert is None else cert),
                                     encoding="utf-8")
    for record in records:
        data = {"cycle": "001001"}
        mine = _claim() if claim is None else claim
        if mine is not _DROP:
            data["accuracy"] = mine
        (g / record).write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_accuracy_summary_pairing(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_copied_summary_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_drifted_exact_count_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, claim=_claim({"exact": 11})))
    assert len(rep) == 1
    assert "A171-accuracy-summary-pairing" in rep[0]["check"]
    assert "exact" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_drifted_pass_flag_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, claim=_claim({"passed": False})))
    assert len(rep) == 1
    assert "passed" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_drifted_mode_is_reported(tmp_path):
    # the certificate measured a free-running decode, the record claims teacher forcing
    rep, counts = _scan(_repo(tmp_path, claim=_claim({"mode": "free_running"})))
    assert len(rep) == 1
    assert "mode" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_drifted_token_agreement_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, claim=_claim({"token_agreement": 0.98})))
    assert len(rep) == 1
    assert "token_agreement" in rep[0]["msg"]
    assert counts == [1, 5, 1]


def test_a_zero_token_agreement_drift_is_tolerated(tmp_path):
    rep, counts = _scan(_repo(tmp_path, claim=_claim({"token_agreement": 1.0 + 1e-12})))
    assert rep == []
    assert counts == [1, 5, 0]


def test_several_drifted_fields_are_one_finding(tmp_path):
    claim = _claim({"exact": 11, "passed": False})
    rep, counts = _scan(_repo(tmp_path, claim=claim))
    assert len(rep) == 1
    assert counts == [1, 5, 2]


def test_a_field_only_one_side_states_is_skipped(tmp_path):
    claim = _claim()
    claim.pop("mode", None)
    rep, counts = _scan(_repo(tmp_path, claim=claim))
    assert rep == []
    assert counts == [1, 4, 0]


def test_the_abbreviated_commit_is_not_this_arms_claim(tmp_path):
    # records state git_commit as seven characters; A16/A138 own the certificate
    claim = _claim({"git_commit": "b75dee4", "invalid": 0})
    rep, counts = _scan(_repo(tmp_path, claim=claim))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_gate_record_is_read_too(tmp_path):
    rep, counts = _scan(_repo(tmp_path, claim=_claim({"total": 11}),
                              records=("gate.json",)))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("gate.json")
    assert counts == [1, 5, 1]


def test_a_record_without_a_summary_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, claim=_DROP))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_gate_dir_without_a_certificate_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001001" / "accuracy.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
