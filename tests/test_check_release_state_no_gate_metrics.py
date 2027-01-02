"""A row filed as no_gate may not carry a metrics block."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_no_gate_row_carries_no_measurement_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _row(root: Path, run: str, row) -> Path:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    text = row if isinstance(row, str) else json.dumps(row)
    (ledger / f"{run}.json").write_text(text, encoding="utf-8")
    return root


MEASUREMENT = {"decode_b8": {"baseline": {"primary_tok_s": 78.76}}}


def test_a_no_gate_row_without_metrics_is_green(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no_gate", "metrics": None})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_a_no_gate_row_with_metrics_is_reported(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no_gate", "metrics": MEASUREMENT})
    findings = checked._no_gate_row_carries_no_measurement_unbound(tmp_path)
    assert len(findings) == 1
    assert "172458" in findings[0] and "no_gate" in findings[0]


def test_a_gate_row_with_metrics_is_not_judged(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "gate", "metrics": MEASUREMENT})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_a_row_without_kind_is_not_judged(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "metrics": MEASUREMENT})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_an_empty_metrics_block_is_not_a_measurement(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no_gate", "metrics": {}})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_a_metrics_value_that_is_not_an_object_is_not_judged(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no_gate", "metrics": "none"})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_a_metrics_list_is_not_an_object(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no_gate", "metrics": [1]})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_the_kind_must_be_the_no_gate_spelling(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no-gate", "metrics": MEASUREMENT})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_two_rows_are_judged_on_their_own(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": "no_gate", "metrics": None})
    _row(tmp_path, "172500", {"run_id": "172500", "kind": "no_gate", "metrics": MEASUREMENT})
    findings = checked._no_gate_row_carries_no_measurement_unbound(tmp_path)
    assert len(findings) == 1 and "172500" in findings[0]


def test_a_row_that_will_not_parse_is_not_judged(checked, tmp_path):
    _row(tmp_path, "172458", "{not json")
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_a_boolean_kind_is_not_judged(checked, tmp_path):
    _row(tmp_path, "172458", {"run_id": "172458", "kind": True, "metrics": MEASUREMENT})
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_a_root_without_a_ledger_is_green(checked, tmp_path):
    assert checked._no_gate_row_carries_no_measurement_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._no_gate_row_carries_no_measurement_unbound(ROOT) == []
