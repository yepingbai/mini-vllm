"""A170: the verdict a no-gate artifact publishes is compared with its ledger row."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROW = {
    "run_id": "001001",
    "decision": "rejected",
    "perf_index": 1.0,
    "main_touched": False,
}
ART = {
    "cycle": "001001",
    "decision": "rejected",
    "perf_index": 1.0,
    "main_touched": False,
    "passed": False,
}


class _Drop(object):
    pass


_DROP = _Drop()


def _row(changes=None):
    row = json.loads(json.dumps(ROW))
    for field, value in (changes or {}).items():
        row[field] = value
    return row


def _art(changes=None):
    art = json.loads(json.dumps(ART))
    for field, value in (changes or {}).items():
        art[field] = value
    return art


def _repo(tmp_path, row=None, art=None, comparison=False):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    (ledger / "001001.json").write_text(
        json.dumps(_row() if row is None else row), encoding="utf-8")
    if art is not _DROP:
        (g / "no_gate.json").write_text(
            json.dumps(_art() if art is None else art), encoding="utf-8")
    if comparison:
        (g / "comparison.json").write_text(json.dumps({"kind": "gate_comparison"}),
                                           encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_no_gate_row_pairing(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_paired_row_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_drifted_perf_index_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, art=_art({"perf_index": 1.03})))
    assert len(rep) == 1
    assert "A170-no-gate-row-pairing" in rep[0]["check"]
    assert "perf_index" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_an_older_verdict_word_still_agrees(tmp_path):
    # ``inconclusive`` and ``timeout`` are the archive's words for "not accepted"
    rep, counts = _scan(_repo(tmp_path, row=_row({"decision": "timeout"})))
    assert rep == []
    assert counts == [1, 3, 0]


def test_an_annotated_verdict_still_agrees(tmp_path):
    art = _art({"decision": "rejected (gate-inert correctness landing, no gate burned)"})
    rep, counts = _scan(_repo(tmp_path, art=art))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_reversed_verdict_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, art=_art({"decision": "accepted"})))
    assert len(rep) == 1
    assert "decision" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_drifted_main_touched_flag_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, art=_art({"main_touched": True})))
    assert len(rep) == 1
    assert "main_touched" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_zero_perf_index_drift_is_tolerated(tmp_path):
    rep, counts = _scan(_repo(tmp_path, art=_art({"perf_index": 1.0 + 1e-12})))
    assert rep == []
    assert counts == [1, 3, 0]


def test_several_drifted_claims_are_one_finding(tmp_path):
    art = _art({"perf_index": 1.03, "main_touched": True})
    rep, counts = _scan(_repo(tmp_path, art=art))
    assert len(rep) == 1
    assert counts == [1, 3, 2]


def test_a_claim_only_one_side_records_is_skipped(tmp_path):
    row = _row()
    row.pop("main_touched", None)
    rep, counts = _scan(_repo(tmp_path, row=row))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_row_with_a_comparison_is_left_to_the_other_arms(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparison=True))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_row_without_an_artifact_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, art=_DROP))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_no_gate_artifact(tmp_path):
    rep, _ = _scan(_repo(tmp_path, art=_art({"perf_index": 1.05})))
    assert rep[0]["path"].endswith("no_gate.json")
    assert rep[0]["line"]
