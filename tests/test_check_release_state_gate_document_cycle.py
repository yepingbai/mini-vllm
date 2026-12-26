"""Every document under a run directory must name that run.

``_record_identifier_unbound`` reads four shapes: the gate artifact, the suite and
the two proposal files.  A run directory also holds timing proofs, the read-only
lanes' proposals, breakdowns and resolutions -- 147 documents whose ``cycle`` no
binding read.  The identifier is what ties a document to its round.

Measured: 5509 JSON documents live under run directories, 2513 state ``cycle``,
and every one names the run whose directory it is in.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _doc(root, run, name, block):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(block))


def test_a_document_naming_its_run_is_green(tmp_path):
    _doc(tmp_path, "170000", "timed_path_proof.json", {"cycle": "170000"})
    assert crs._gate_document_cycle_unbound(tmp_path) == []


def test_a_document_naming_another_run_is_red(tmp_path):
    _doc(tmp_path, "170001", "timed_path_proof.json", {"cycle": "170999"})
    bad = crs._gate_document_cycle_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("170001: timed_path_proof.json")


def test_the_text_names_both_the_stated_run_and_the_file(tmp_path):
    _doc(tmp_path, "170002", "lane_p3.json", {"cycle": "165555"})
    text = crs._gate_document_cycle_unbound(tmp_path)[0]
    assert "cycle='165555'" in text and "lane_p3.json" in text


def test_a_lane_proposal_is_judged(tmp_path):
    """The shapes no earlier binding read are exactly what this arm adds."""
    _doc(tmp_path, "170003", "lane_p1.json", {"cycle": "170004"})
    assert len(crs._gate_document_cycle_unbound(tmp_path)) == 1


def test_a_nested_document_is_judged_against_the_run_at_the_top(tmp_path):
    _doc(tmp_path, "170005", "lane-b/probe4.json", {"cycle": "170006"})
    bad = crs._gate_document_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "lane-b/probe4.json" in bad[0]


def test_a_nested_document_naming_its_run_is_green(tmp_path):
    _doc(tmp_path, "170007", "lane-b/probe4.json", {"cycle": "170007"})
    assert crs._gate_document_cycle_unbound(tmp_path) == []


def test_an_integer_cycle_is_compared_by_value(tmp_path):
    _doc(tmp_path, "205315", "no_gate.json", {"cycle": 205315})
    assert crs._gate_document_cycle_unbound(tmp_path) == []


def test_an_integer_cycle_naming_another_run_is_red(tmp_path):
    _doc(tmp_path, "170008", "no_gate.json", {"cycle": 170009})
    assert len(crs._gate_document_cycle_unbound(tmp_path)) == 1


def test_a_document_without_a_cycle_is_not_judged(tmp_path):
    _doc(tmp_path, "170010", "b8_breakdown.json", {"b8": 12.5})
    assert crs._gate_document_cycle_unbound(tmp_path) == []


def test_a_boolean_cycle_is_not_an_identifier(tmp_path):
    _doc(tmp_path, "170011", "comparison.json", {"cycle": True})
    bad = crs._gate_document_cycle_unbound(tmp_path)
    assert len(bad) == 1 and "not a run identifier" in bad[0]


def test_a_document_that_is_not_a_mapping_is_not_judged(tmp_path):
    _doc(tmp_path, "170012", "comparison.json", ["170012"])
    assert crs._gate_document_cycle_unbound(tmp_path) == []


def test_a_json_file_outside_a_run_directory_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates"
    folder.mkdir(parents=True)
    (folder / "loose.json").write_text(json.dumps({"cycle": "something-else"}))
    assert crs._gate_document_cycle_unbound(tmp_path) == []


def test_the_older_arm_reads_only_its_four_shapes(tmp_path):
    """The gap this arm closes: a timing proof is invisible to the earlier binding."""
    _doc(tmp_path, "170013", "timed_path_proof.json", {"cycle": "170014"})
    assert crs._record_identifier_unbound(tmp_path) == []
    assert len(crs._gate_document_cycle_unbound(tmp_path)) == 1


def test_a_padded_identifier_is_a_different_name(tmp_path):
    """A run id is a name: 170015 and 0170015 are not the same directory."""
    _doc(tmp_path, "170015", "lane_p2.json", {"cycle": "0170015"})
    assert len(crs._gate_document_cycle_unbound(tmp_path)) == 1


def test_an_empty_tree_is_green(tmp_path):
    assert crs._gate_document_cycle_unbound(tmp_path) == []
