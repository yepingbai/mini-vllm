"""The B8 a round quotes must be the B8 its own timing proof holds.

``timed_path_proof.json`` records whether the round touched the timed roots and
stamps the B8 figure it stands on.  The artifact stamps the same figure as the
number the round quotes.  Nothing put the two side by side.

Measured: 213 run directories hold a proof that states the figure beside an
artifact that states it too, and every pair agrees.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _dir(root, run):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _run(root, run, proof, artifact, name="no_gate.json"):
    folder = _dir(root, run)
    (folder / "timed_path_proof.json").write_text(json.dumps(proof))
    (folder / name).write_text(json.dumps(artifact))


def test_a_quote_matching_its_proof_is_green(tmp_path):
    _run(tmp_path, "210000", {"b8_tok_s": 78.76}, {"b8_tok_s": 78.76})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_quote_the_proof_does_not_hold_is_red(tmp_path):
    _run(tmp_path, "210001", {"b8_tok_s": 78.76}, {"b8_tok_s": 82.31})
    bad = crs._timed_path_proof_b8_unbound(tmp_path)
    assert len(bad) == 1 and "b8_tok_s=82.31" in bad[0] and "78.76" in bad[0]


def test_the_text_names_the_artifact_and_the_run(tmp_path):
    _run(tmp_path, "210002", {"b8_tok_s": 1.0}, {"b8_tok_s": 2.0})
    text = crs._timed_path_proof_b8_unbound(tmp_path)[0]
    assert text.startswith("210002:") and "no_gate.json" in text


def test_a_gate_artifact_is_judged_too(tmp_path):
    _run(tmp_path, "210003", {"b8_tok_s": 1.0}, {"b8_tok_s": 3.0}, name="gate.json")
    bad = crs._timed_path_proof_b8_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_proof_without_a_figure_is_not_judged(tmp_path):
    """The release-safety rounds record a note instead of a measurement."""
    _run(tmp_path, "210004", {"measured": False, "note": "reused"}, {"b8_tok_s": 5.0})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_an_artifact_without_a_figure_is_not_judged(tmp_path):
    _run(tmp_path, "210005", {"b8_tok_s": 1.0}, {"perf_index": 1.0})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_directory_without_an_artifact_is_not_judged(tmp_path):
    folder = _dir(tmp_path, "210006")
    (folder / "timed_path_proof.json").write_text(json.dumps({"b8_tok_s": 1.0}))
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_directory_without_a_proof_is_not_judged(tmp_path):
    folder = _dir(tmp_path, "210007")
    (folder / "no_gate.json").write_text(json.dumps({"b8_tok_s": 1.0}))
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_spelled_figure_is_not_a_number(tmp_path):
    _run(tmp_path, "210008", {"b8_tok_s": "78.76"}, {"b8_tok_s": 82.31})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_boolean_figure_is_not_a_number(tmp_path):
    _run(tmp_path, "210009", {"b8_tok_s": True}, {"b8_tok_s": 1.0})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_proof_that_is_not_a_mapping_is_not_judged(tmp_path):
    folder = _dir(tmp_path, "210010")
    (folder / "timed_path_proof.json").write_text(json.dumps([1.0]))
    (folder / "no_gate.json").write_text(json.dumps({"b8_tok_s": 1.0}))
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_the_tolerance_is_float_noise(tmp_path):
    _run(tmp_path, "210011", {"b8_tok_s": 78.76000000000001}, {"b8_tok_s": 78.76})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_a_second_decimal_is_a_different_figure(tmp_path):
    _run(tmp_path, "210012", {"b8_tok_s": 78.76}, {"b8_tok_s": 78.75})
    assert len(crs._timed_path_proof_b8_unbound(tmp_path)) == 1


def test_an_integer_and_a_float_of_the_same_value_agree(tmp_path):
    _run(tmp_path, "210013", {"b8_tok_s": 79}, {"b8_tok_s": 79.0})
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._timed_path_proof_b8_unbound(tmp_path) == []
