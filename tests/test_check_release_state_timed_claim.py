"""A round's row and its artifact must agree on whether timed files moved.

``timed_path_untouched`` is what lets a round land without burning a gate.  It is
written in the artifact and again in the ledger row, and every arm read one side
at a time.

Measured: 80 rounds state the flag as a boolean in both records, all 80 agree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _round(root, run, row_value, art_value, name="no_gate.json"):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "timed_path_untouched": row_value}))
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"run_id": run, "timed_path_untouched": art_value}))


def test_both_saying_untouched_is_green(tmp_path):
    _round(tmp_path, "210000", True, True)
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_both_saying_touched_is_green(tmp_path):
    _round(tmp_path, "210001", False, False)
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_an_artifact_that_claims_untouched_against_the_row_is_red(tmp_path):
    _round(tmp_path, "210002", False, True)
    bad = crs._timed_path_claim_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_a_row_that_claims_untouched_against_the_artifact_is_red(tmp_path):
    _round(tmp_path, "210003", True, False)
    bad = crs._timed_path_claim_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "210003" in bad[0]


def test_the_text_names_the_run_and_the_values(tmp_path):
    _round(tmp_path, "210004", False, True)
    bad = crs._timed_path_claim_agreement_unbound(tmp_path)[0]
    assert "210004" in bad and "True" in bad and "False" in bad


def test_a_gate_artifact_is_read_too(tmp_path):
    _round(tmp_path, "210005", True, False, name="gate.json")
    assert len(crs._timed_path_claim_agreement_unbound(tmp_path)) == 1


def test_a_row_without_the_flag_is_not_judged(tmp_path):
    _round(tmp_path, "210006", None, True)
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_an_artifact_without_the_flag_is_not_judged(tmp_path):
    _round(tmp_path, "210007", True, None)
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_a_flag_stated_as_a_string_is_not_judged(tmp_path):
    _round(tmp_path, "210008", "true", True)
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_a_row_with_no_artifact_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210009.json").write_text(json.dumps({"timed_path_untouched": True}))
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_one_bad_round_among_good_ones_is_reported(tmp_path):
    _round(tmp_path, "210010", True, True)
    _round(tmp_path, "210011", True, False)
    assert len(crs._timed_path_claim_agreement_unbound(tmp_path)) == 1


def test_a_broken_row_is_skipped_not_raised(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210012.json").write_text("{not json")
    (Path(tmp_path) / "benchmarks" / "results" / "gates" / "210012").mkdir(parents=True)
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []


def test_a_retry_suffix_is_a_run_id_too(tmp_path):
    _round(tmp_path, "210013-r2", True, False)
    assert len(crs._timed_path_claim_agreement_unbound(tmp_path)) == 1


def test_every_round_is_read(tmp_path):
    _round(tmp_path, "210014", True, True)
    _round(tmp_path, "210015", False, False, name="gate.json")
    assert crs._timed_path_claim_agreement_unbound(tmp_path) == []
