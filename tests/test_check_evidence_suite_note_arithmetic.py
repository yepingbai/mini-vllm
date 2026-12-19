"""A123: the arithmetic a row states in test_suite.note must be its own."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

NOTE = "full suite on branch x with the arm in place ({total} = {base} baseline, which already carries A77, + 8 new tests)."


def _repo(tmp_path, rows=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, payload in (rows if rows is not None else [("001000", {})]):
        d = gates / name
        d.mkdir(parents=True)
        body = {"cycle": name, "test_suite": {
            "artifact": f"benchmarks/results/gates/{name}/pytest.json",
            "baseline": 2192, "delta": 8, "failed": 0,
            "note": NOTE.format(total=2200, base=2192), "passed": 2200,
            "raw": "2200 passed, 1 warning"}}
        body["test_suite"].update(payload)
        (d / "no_gate.json").write_text(json.dumps(body), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_suite_note_arithmetic(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_note_that_adds_up_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_note_quoting_another_total_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"note": NOTE.format(total=2192, base=2192)})]))
    assert len(rep) == 1
    assert "states 2192 passed but records 2200" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_note_quoting_another_baseline_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"note": NOTE.format(total=2200, base=2184)})]))
    assert len(rep) == 1
    assert "states 2184 baseline" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_note_whose_sum_is_wrong_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {
        "note": "suite: 2200 = 2192 baseline + 9 new tests"})]))
    assert len(rep) == 1
    assert "is not 2192 + 9" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_a_prose_note_without_the_form_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"note": "the suite grew by eight tests"})]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_proposal_decision_copy_is_read_too(tmp_path):
    repo = _repo(tmp_path)
    src = repo / "benchmarks" / "results" / "gates" / "001000" / "no_gate.json"
    (src.parent / "proposals_decision.json").write_text(src.read_text(), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_every_row_is_checked(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {}), ("002000", {})]))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_row_without_a_note_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"note": None})]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_note_that_omits_the_baseline_word_is_read_too(tmp_path):
    """The word `baseline` is one spelling of the same arithmetic, not the shape itself.

    Rows 085743/094529/102604/114026 state it as "4855 = 4854 + 1": the label is
    absent, so on the strict spelling the row is free text and a wrong sum behind
    it is never computed. The three numbers mean exactly what the labelled form
    means, so the invariant has to reach them too.
    """
    rep, counts = _scan(_repo(tmp_path, [("001000", {"note": "2201 = 2192 + 8 new tests"})]))
    assert len(rep) == 1
    assert "states 2201 passed but records 2200" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_an_unlabelled_note_that_adds_up_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"note": "2200 = 2192 + 8 new tests"})]))
    assert rep == []
    assert counts == [1, 1, 0]
