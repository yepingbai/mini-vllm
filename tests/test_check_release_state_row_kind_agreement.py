"""The ledger row and its artifact must agree on what kind of round it was.

The row is what dashboards, trend lines and reports read; the artifact is what the
gate reader reads.  A row calling a gated round ``no_gate`` files a passing round as
a tooling round in every view built on rows, while the artifact still reads as a
gate -- and each file is internally fine.

Measured: 1272 rounds state one of the two roles on the row side beside an artifact
of that shape, and every row names its artifact's kind.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _pair(root, run, kind, name="no_gate.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"kind": kind, "run_id": run}))
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"kind": kind}))


def test_matching_kinds_are_green(tmp_path):
    _pair(tmp_path, "170000", "no_gate")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_gated_round_recorded_as_no_gate_is_red(tmp_path):
    _pair(tmp_path, "170001", "no_gate", name="gate.json")
    bad = crs._row_kind_agreement_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("170001:")


def test_a_tooling_round_recorded_as_a_gate_is_red(tmp_path):
    _pair(tmp_path, "170002", "gate", name="no_gate.json")
    bad = crs._row_kind_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "no_gate.json" in bad[0]


def test_the_text_names_the_row_kind_and_the_artifact_role(tmp_path):
    _pair(tmp_path, "170003", "gate", name="no_gate.json")
    text = crs._row_kind_agreement_unbound(tmp_path)[0]
    assert "'gate'" in text and "no_gate.json" in text and "'no_gate'" in text


def test_a_gated_pair_is_green(tmp_path):
    _pair(tmp_path, "170004", "gate", name="gate.json")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_the_older_vocabulary_is_not_judged(tmp_path):
    _pair(tmp_path, "170005", "gate_comparison")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_pytest_row_kind_is_not_judged(tmp_path):
    _pair(tmp_path, "170006", "pytest")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_row_without_a_kind_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "170007"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}))
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "170007.json").write_text(json.dumps({"run_id": "170007"}))
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_non_string_kind_is_not_judged(tmp_path):
    _pair(tmp_path, "170008", 3)
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_round_without_a_row_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "170009"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text(json.dumps({"kind": "gate"}))
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_surrounding_space_is_not_a_disagreement(tmp_path):
    _pair(tmp_path, "170010", " no_gate ")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_case_still_matters(tmp_path):
    _pair(tmp_path, "170011", "No_Gate")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_row_that_does_not_parse_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "170012"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}))
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "170012.json").write_text("{oops")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_a_bare_list_row_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "170013"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}))
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "170013.json").write_text("[]")
    assert crs._row_kind_agreement_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._row_kind_agreement_unbound(tmp_path) == []
