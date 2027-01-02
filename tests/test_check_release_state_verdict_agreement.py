"""A round's artifact and its ledger row must state the same verdict.

Each round writes its verdict twice -- in the gate artifact it ships and in its
ledger row.  Every arm read one record at a time; nothing compared the two.

Measured: 1284 pairs state a bare ``accepted``/``rejected``, and all 1284 agree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _round(root, run, row_decision, art_decision, name="no_gate.json"):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "decision": row_decision}))
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"run_id": run, "decision": art_decision}))


def test_agreeing_rejections_are_green(tmp_path):
    _round(tmp_path, "210000", "rejected", "rejected")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_agreeing_acceptances_are_green(tmp_path):
    _round(tmp_path, "210001", "accepted", "accepted", name="gate.json")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_an_artifact_that_accepts_while_the_row_rejects_is_red(tmp_path):
    _round(tmp_path, "210002", "rejected", "accepted")
    bad = crs._verdict_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_a_row_that_accepts_while_the_artifact_rejects_is_red(tmp_path):
    _round(tmp_path, "210003", "accepted", "rejected")
    bad = crs._verdict_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "210003" in bad[0]


def test_the_text_names_both_verdicts(tmp_path):
    _round(tmp_path, "210004", "rejected", "accepted")
    bad = crs._verdict_agreement_unbound(tmp_path)[0]
    assert "rejected" in bad and "accepted" in bad


def test_a_prose_verdict_is_not_compared(tmp_path):
    _round(tmp_path, "210005", "rejected", "rejected (gate-inert landing)")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_another_word_is_not_compared(tmp_path):
    _round(tmp_path, "210006", "timeout", "rejected")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_a_row_without_a_verdict_is_not_compared(tmp_path):
    _round(tmp_path, "210007", None, "rejected")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_a_gate_artifact_is_read_too(tmp_path):
    _round(tmp_path, "210008", "rejected", "accepted", name="gate.json")
    assert len(crs._verdict_agreement_unbound(tmp_path)) == 1


def test_a_row_with_no_artifact_is_not_compared(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210009.json").write_text(json.dumps({"decision": "rejected"}))
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_every_round_is_read(tmp_path):
    _round(tmp_path, "210010", "rejected", "rejected")
    _round(tmp_path, "210011", "accepted", "accepted", name="gate.json")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_one_bad_round_among_good_ones_is_reported(tmp_path):
    _round(tmp_path, "210012", "rejected", "rejected")
    _round(tmp_path, "210013", "rejected", "accepted")
    assert len(crs._verdict_agreement_unbound(tmp_path)) == 1


def test_a_broken_artifact_is_skipped_not_raised(tmp_path):
    _round(tmp_path, "210014", "rejected", "rejected")
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "210014"
    (folder / "no_gate.json").write_text("{not json")
    assert crs._verdict_agreement_unbound(tmp_path) == []


def test_a_retry_suffix_is_a_run_id_too(tmp_path):
    _round(tmp_path, "210015-r2", "rejected", "accepted")
    assert len(crs._verdict_agreement_unbound(tmp_path)) == 1
