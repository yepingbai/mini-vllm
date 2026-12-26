"""A43: a bundle this arm cannot read is reported, never skipped.

A13's rule is that an unreadable witness is never a skip.  A43 used to count an
unknown case name (or a missing label/unit/note column) into ``csvid_counts[3]``
and ``continue``: that cell feeds a stdout summary line and no finding, so a
one-character drift in the ``case`` column dropped the whole frozen bundle out
of the audit while the run still reported PASS.  The two "reported" tests below
are the red-first pair -- they fail on the pre-patch auditor (measured: zero
findings, counts ``[0, 0, 0, 1]``) and pass once the path reports under the arm
id it already owns.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

HEADER = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"
ROWS = [
    "decode_b1,B1 decode,tok/s,78.76,79.10,1.0043,higher_is_better\n",
    "decode_b8,B8 decode,tok/s,78.76,79.10,1.0043,higher_is_better\n",
    "prefill_512,prefill 512 TTFT,ms,901.6,900.0,0.9982,lower_is_better\n",
]


def _bundle(tmp_path, header=HEADER, rows=None):
    """A minimal archive: benchmarks/ledger plus versions/v001/metrics.csv."""
    rows = ROWS if rows is None else rows
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    vdir = repo / "benchmarks" / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    (vdir / "metrics.csv").write_text(header + "".join(rows), encoding="utf-8")
    return str(ledger)


def _run(ledger):
    rep, counts = [], []
    ce.check_version_metrics_identity(rep, [ledger], counts)
    return rep, counts


def test_a_clean_bundle_stays_clean(tmp_path):
    """Positive control: a canonical bundle still reports nothing."""
    rep, counts = _run(_bundle(tmp_path))
    assert rep == []
    assert counts == [1, 9, 9, 0]


def test_a_case_name_typo_is_reported_not_skipped(tmp_path):
    """RED on the pre-patch arm: the bundle used to vanish with zero findings."""
    rows = ["decode-b1" + ROWS[0][len("decode_b1"):]] + ROWS[1:]
    rep, counts = _run(_bundle(tmp_path, rows=rows))
    assert counts == [0, 0, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A43-metrics-identity-drift"
    assert rep[0]["level"] == "ERROR"
    assert "decode-b1" in rep[0]["msg"]


def test_a_missing_note_column_is_reported(tmp_path):
    """RED on the pre-patch arm: a column this arm reads is silently absent."""
    header = "case,label,unit,baseline,candidate,ratio_vs_baseline\n"
    rows = [r.rsplit(",", 1)[0] + "\n" for r in ROWS]
    rep, counts = _run(_bundle(tmp_path, header=header, rows=rows))
    assert counts == [0, 0, 0, 1]
    assert len(rep) == 1
    assert "note" in rep[0]["msg"]


def test_a_label_drift_is_still_reported(tmp_path):
    """Control, green before and after: the readable-drift path is untouched."""
    rows = [ROWS[0].replace("B1 decode", "B1 Decode")] + ROWS[1:]
    rep, counts = _run(_bundle(tmp_path, rows=rows))
    assert counts == [1, 9, 8, 0]
    assert len(rep) == 1
    assert "B1 Decode" in rep[0]["msg"]
