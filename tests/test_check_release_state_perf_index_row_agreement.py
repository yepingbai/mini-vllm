"""A row and the artifact it was recorded from must state the same perf index.

``perf_index`` is the number the merge decision rests on: the artifact computes
it, ``record_ledger.py`` copies it into the row, and the dashboard reads rows while
the gate reader reads artifacts.  Two numbers for one round is how the two readers
disagree.

Measured: 1256 verdict artifacts have a row beside them and both state the index;
one pair differs by 7e-8 because the artifact rounds to six decimals (045005), so
the tolerance is the rounding width, not slack.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _pair(root, run, artifact_value, row_value, name="no_gate.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"perf_index": artifact_value}))
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"perf_index": row_value}))


def test_the_same_index_is_green(tmp_path):
    _pair(tmp_path, "160000", 1.02917, 1.02917)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_the_six_decimal_rounding_is_green(tmp_path):
    """The one honest gap in the archive: 0.994729 against 0.9947289307976362."""
    _pair(tmp_path, "160001", 0.994729, 0.9947289307976362)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_a_gate_verdict_is_judged_too(tmp_path):
    _pair(tmp_path, "160002", 1.05, 1.04, name="gate.json")
    assert len(crs._perf_index_row_agreement_unbound(tmp_path)) == 1


def test_a_row_claiming_more_than_the_artifact_is_red(tmp_path):
    _pair(tmp_path, "160003", 0.98, 1.05)
    bad = crs._perf_index_row_agreement_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("160003:")


def test_a_row_claiming_less_than_the_artifact_is_red(tmp_path):
    _pair(tmp_path, "160004", 1.04, 0.99)
    assert len(crs._perf_index_row_agreement_unbound(tmp_path)) == 1


def test_the_text_names_both_numbers(tmp_path):
    _pair(tmp_path, "160005", 0.98, 1.05)
    text = crs._perf_index_row_agreement_unbound(tmp_path)[0]
    assert "0.98" in text and "1.05" in text and "ledger row" in text


def test_a_third_decimal_difference_is_past_the_tolerance(tmp_path):
    _pair(tmp_path, "160006", 1.029, 1.031)
    assert len(crs._perf_index_row_agreement_unbound(tmp_path)) == 1


def test_a_round_without_a_row_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "160007"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"perf_index": 1.0}))
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_an_artifact_without_the_field_is_not_judged(tmp_path):
    _pair(tmp_path, "160008", None, 1.0)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_a_row_without_the_field_is_not_judged(tmp_path):
    _pair(tmp_path, "160009", 1.0, None)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_a_string_index_is_not_judged(tmp_path):
    _pair(tmp_path, "160010", "1.0", 1.0)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_a_boolean_index_is_not_a_metric(tmp_path):
    _pair(tmp_path, "160011", True, 1.0)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_an_integer_index_is_a_metric(tmp_path):
    _pair(tmp_path, "160012", 1, 1.0)
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_a_row_that_does_not_parse_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "160013"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"perf_index": 1.0}))
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "160013.json").write_text("{oops")
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._perf_index_row_agreement_unbound(tmp_path) == []
