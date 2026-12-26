"""A324 -- the approval receipt a gate artifact files is the one its ledger row files.

``tl_approval`` is written twice for one run: into the ledger row and into the gate
artifact beside it.  No arm read the receipt itself before A324 (A169's field table
does not list it), so an artifact could file another proposal's approval while every
reader of the pair stayed green.  The archive keeps six such directories.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

RUN = "171700"
MINE = "stop-holdback-emit-vs-detect"
OTHER = "preempt-self-vs-tail"


def _run_dir(tmp_path, name=RUN):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    return gdir


def _row(tmp_path, receipt, name=RUN, extra=None):
    ldir = tmp_path / "benchmarks" / "ledger"
    ldir.mkdir(parents=True, exist_ok=True)
    row = {"run_id": name, "cycle": name}
    if receipt is not None:
        row["tl_approval"] = receipt
    if extra:
        row.update(extra)
    (ldir / (name + ".json")).write_text(json.dumps(row), encoding="utf-8")


def _artifact(tmp_path, base, payload, name=RUN):
    gdir = _run_dir(tmp_path, name)
    (gdir / base).write_text(json.dumps(payload), encoding="utf-8")


def _scan(tmp_path):
    rep = []
    counts = []
    ce.check_approval_receipt(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_same_receipt_on_both_sides_is_clean(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + MINE})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_artifact_naming_another_proposal_fires(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + OTHER})
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A324-approval-receipt"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["cycle"] == RUN
    assert OTHER in rep[0]["msg"]
    assert MINE in rep[0]["msg"]
    assert rep[0]["path"].endswith(os.path.join(RUN, "no_gate.json"))


def test_the_message_names_the_artifact_that_drifted(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _artifact(tmp_path, "gate.json", {"tl_approval": "APPROVED:" + OTHER})
    rep, _ = _scan(tmp_path)
    assert rep[0]["msg"].startswith("gate.json files tl_approval")


def test_a_row_without_a_receipt_is_not_enrolled(tmp_path):
    _row(tmp_path, None)
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + OTHER})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_artifact_without_a_receipt_is_not_enrolled(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _artifact(tmp_path, "no_gate.json", {"reason": "one_variable"})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_malformed_receipt_on_either_side_is_not_enrolled(tmp_path):
    for bad in ("approved:" + MINE, "APPROVED:", "APPROVED", "  ", "APPROVED:a b"):
        _row(tmp_path, bad)
        _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + MINE})
        rep, counts = _scan(tmp_path)
        assert (rep, counts) == ([], [0, 0, 0]), bad


def test_the_shape_of_the_receipt_is_not_judged_here(tmp_path):
    # "APPROVED:two-words" is a well-formed receipt by A324's own grammar; whether the
    # id exists is A17/A18's job, so an identical unusual id stays clean.
    _row(tmp_path, "APPROVED:two-words")
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:two-words"})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_each_artifact_of_a_run_is_compared_separately(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + MINE})
    _artifact(tmp_path, "proposals_decision.json", {"tl_approval": "APPROVED:" + OTHER,
                                                    "one_variable": OTHER})
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1]
    assert len(rep) == 1
    assert rep[0]["path"].endswith("proposals_decision.json")


def test_trailing_whitespace_does_not_change_the_identity(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE + "\n")
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + MINE + "  "})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_run_whose_ledger_row_is_missing_is_skipped(tmp_path):
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + OTHER})
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_run_whose_gate_directory_is_missing_is_skipped(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _run_dir(tmp_path)  # created, but holds no artifact
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unparseable_artifact_is_skipped_not_crashed(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    gdir = _run_dir(tmp_path)
    (gdir / "no_gate.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_counts_are_overwritten_not_appended(tmp_path):
    _row(tmp_path, "APPROVED:" + MINE)
    _artifact(tmp_path, "no_gate.json", {"tl_approval": "APPROVED:" + OTHER})
    counts = [9, 9, 9]
    ce.check_approval_receipt([], [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert counts == [1, 1, 1]


def test_the_real_archive_keeps_the_six_known_drifted_receipts():
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rep = []
    counts = []
    ce.check_approval_receipt(rep, [os.path.join(repo, "benchmarks", "ledger")], counts)
    assert counts[0] >= 100
    assert counts[0] == counts[1]
    fired = {r["cycle"]: r["msg"] for r in rep if r["check"] == "A324-approval-receipt"}
    for run in ("171700", "175249", "181154"):
        assert run in fired
        assert "preempt-self-vs-tail" in fired[run]
    for run in ("232002-r4", "233311", "234002-r2"):
        assert run in fired
        assert "scheduler-stats-counters" in fired[run]
