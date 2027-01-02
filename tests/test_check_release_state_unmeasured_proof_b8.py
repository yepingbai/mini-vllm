"""A proof that measured nothing may only quote a B8 the archive measured."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_unmeasured_proof_quotes_a_b8_the_archive_measured_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _case(tmp_path: Path, proof, rows=(("120000", {"metrics": {"decode_b8": {"baseline": {"decode_tok_s": 78.7643590802359}}}}),)) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "130000"
    gate.mkdir(parents=True, exist_ok=True)
    text = proof if isinstance(proof, str) else json.dumps(proof)
    (gate / "timed_path_proof.json").write_text(text, encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run, row in rows:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    return tmp_path


REUSED = {"measured": False, "b8_tok_s": 78.76, "note": "reused"}


def test_a_reused_figure_the_archive_holds_is_green(checked, tmp_path):
    _case(tmp_path, REUSED)
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_reused_figure_no_row_holds_is_reported(checked, tmp_path):
    _case(tmp_path, {"measured": False, "b8_tok_s": 83.0376})
    findings = checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path)
    assert len(findings) == 1
    assert "83.0376" in findings[0] and "130000" in findings[0]


def test_the_comparison_is_to_a_hundredth(checked, tmp_path):
    _case(tmp_path, {"measured": False, "b8_tok_s": 78.7612})
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_number_from_another_kind_of_reading_does_not_count(checked, tmp_path):
    rows = (
        ("120000", {"metrics": {"decode_b8": {"baseline": {"decode_tok_s": 78.7643590802359}}}}),
        ("130000", {"metrics": {"ttft_ms": {"baseline": {"ttft_ms": 83.0376}}}}),
    )
    _case(tmp_path, {"measured": False, "b8_tok_s": 83.0376}, rows=rows)
    assert len(checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path)) == 1


def test_a_tok_s_figure_in_any_case_counts(checked, tmp_path):
    rows = (("120000", {"metrics": {"decode_b8": {"baseline": {"primary_tok_s": 90.5}}}}),)
    _case(tmp_path, {"measured": False, "b8_tok_s": 90.5}, rows=rows)
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_measured_proof_is_not_judged(checked, tmp_path):
    _case(tmp_path, {"measured": True, "b8_tok_s": 83.0376})
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_proof_without_the_flag_is_not_judged(checked, tmp_path):
    _case(tmp_path, {"b8_tok_s": 83.0376})
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_proof_without_a_figure_is_not_judged(checked, tmp_path):
    _case(tmp_path, {"measured": False, "note": "release safety"})
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_boolean_figure_is_not_judged(checked, tmp_path):
    _case(tmp_path, {"measured": False, "b8_tok_s": True})
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_row_without_metrics_is_skipped(checked, tmp_path):
    rows = (("120000", {"decision": "rejected"}),)
    _case(tmp_path, {"measured": False, "b8_tok_s": 83.0376}, rows=rows)
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_proof_that_will_not_parse_is_not_judged(checked, tmp_path):
    _case(tmp_path, "{not json")
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_a_root_without_gates_is_green(checked, tmp_path):
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._unmeasured_proof_quotes_a_b8_the_archive_measured_unbound(ROOT) == []
