"""Pin what the ledger writer freezes in the row's ``provenance`` field.

``config`` (:501) and ``provenance`` (:502) are copied independently from the
comparison, and every hand-authored ``no_gate`` comparison states a config and
nothing else.  The row therefore froze ``provenance: null`` beside a fully
stated config -- it named the machine and stayed silent about where the numbers
came from -- which is exactly the shape A315-config-without-provenance has to
accuse.  The archive is append-only and reads each row file, so 4 rows are
already accused forever (205219, 213706, 224001-r3, 232842); the next one is
avoidable at the only place the absence is knowable.

The writer now *states* the absence: a config-bearing comparison with no
provenance records ``{"kind": "unavailable", "why": ...}``.  These tests pin
that value, the two shapes that must keep the value they had, the reader
guards the marker has to survive, and the call site itself (a helper nobody
calls pins nothing).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from scripts import record_ledger

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "scripts" / "record_ledger.py"

CONFIG = {
    "device": "cpu",
    "dtype": "float32",
    "threads": 8,
    "model": "/models/Qwen3-0.6B",
}

# Every field the recorder reads, so the guards above the entry dict are happy.
NO_GATE_COMPARISON = {
    "kind": "no_gate",
    "passed": False,
    "perf_index": 1.0,
    "rounds": 0,
    "model": None,
    "model_sha256": None,
    "candidate": None,
    "baseline": None,
    "metrics": {},
    "accuracy": {"passed": False, "exact": 0, "total": 0, "mode": "none"},
    "failure_reasons": [],
    "duration_s": None,
    "main_touched": False,
}


def _comparison(tmp_path: Path, payload: dict, name: str = "comparison.json") -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _record(tmp_path: Path, monkeypatch, payload: dict, run_id: str = "999411") -> dict:
    """Run the real CLI against ``payload`` and return the frozen row."""
    comparison = _comparison(tmp_path, payload)
    monkeypatch.setattr(sys, "argv", [
        str(RECORD),
        "--comparison", str(comparison),
        "--out-dir", str(tmp_path / "ledger"),
        "--run-id", run_id,
        "--branch", "bench-dev-improved-999411-agent1",
        "--decision", "rejected",
        "--reason", "synthetic no_gate row",
    ])
    record_ledger.main()
    return json.loads((tmp_path / "ledger" / f"{run_id}.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# the defect: a stated config with an unstated provenance
# --------------------------------------------------------------------------- #


def test_config_bearing_comparison_records_the_unavailable_marker(tmp_path, monkeypatch):
    """The row that used to freeze provenance: null now says why it has none."""
    payload = dict(NO_GATE_COMPARISON, config=dict(CONFIG))
    row = _record(tmp_path, monkeypatch, payload)

    assert row["config"] == CONFIG, "the config must be copied unchanged"
    assert isinstance(row["provenance"], dict), (
        "a no_gate row states a config, so it must state the absence too")
    assert row["provenance"]["kind"] == "unavailable"
    assert row["provenance"]["why"] == record_ledger.UNAVAILABLE_PROVENANCE_WHY
    # the marker explains the absence; it does not invent the missing facts
    assert "no gate invocation" in row["provenance"]["why"]


def test_comparison_with_neither_config_nor_provenance_keeps_null(tmp_path, monkeypatch):
    """A comparison that states neither keeps the null it had: nothing to explain."""
    row = _record(tmp_path, monkeypatch, dict(NO_GATE_COMPARISON))

    assert row["config"] is None
    assert row["provenance"] is None, (
        "with no config there is no config-without-provenance shape to mark")


# --------------------------------------------------------------------------- #
# the shapes that must not move
# --------------------------------------------------------------------------- #


def test_gate_provenance_is_copied_byte_identically(tmp_path, monkeypatch):
    """A real gate provenance object (and a wrong-typed one) is never replaced."""
    gate_provenance = {
        "argv": ["run_gate.py", "--rounds", "4"],
        "gate_script_sha256": "1" * 64,
        "torch_version": "2.15.0+cpu",
    }
    row = _record(tmp_path, monkeypatch, dict(
        NO_GATE_COMPARISON, kind="gate_comparison", passed=True,
        perf_index=1.02, config=dict(CONFIG), provenance=dict(gate_provenance)))
    assert row["provenance"] == gate_provenance
    assert row["provenance"] == json.loads(
        json.dumps(gate_provenance)), "the object must survive the JSON round trip"

    # a wrong-typed value is a defect worth seeing, not something to paper over
    junk = _record(tmp_path / "junk", monkeypatch, dict(
        NO_GATE_COMPARISON, config=dict(CONFIG), provenance="not-an-object"),
        run_id="999412")
    assert junk["provenance"] == "not-an-object"


# --------------------------------------------------------------------------- #
# the readers the marker has to survive
# --------------------------------------------------------------------------- #


def test_marker_is_a_provenance_object_for_A315s_isinstance_guard(tmp_path, monkeypatch):
    """A315 counts a row as stating provenance when ``isinstance(prov, dict)``."""
    row = _record(tmp_path, monkeypatch, dict(NO_GATE_COMPARISON, config=dict(CONFIG)))
    provenance = row["provenance"]

    # A315's own predicate (scripts/check_evidence.py: config-without-provenance)
    states_provenance = isinstance(provenance, dict)
    assert states_provenance is True, (
        "the marker only works if A315's isinstance guard counts it")

    # A70/A73/A75 read a key out of the dict and skip when it is absent, so the
    # marker must not carry a key it cannot back with a real gate invocation.
    for key in ("argv", "gate_script_sha256", "torch_version"):
        assert key not in provenance


def test_marker_names_no_fact_the_archive_does_not_hold(tmp_path, monkeypatch):
    """"unavailable" is a statement about the record, not a fabricated identity."""
    row = _record(tmp_path, monkeypatch, dict(NO_GATE_COMPARISON, config=dict(CONFIG)))

    assert set(row["provenance"]) == {"kind", "why"}, (
        "any other key would be a claim the no_gate comparison cannot support")
    assert row["provenance"]["kind"] == "unavailable"
    assert row["provenance"]["why"] == record_ledger.UNAVAILABLE_PROVENANCE_WHY


# --------------------------------------------------------------------------- #
# the call site, not just the helper
# --------------------------------------------------------------------------- #


def test_helper_is_the_only_changed_call_site(tmp_path, monkeypatch):
    """Reverting :502 to ``comparison.get("provenance")`` must be visible here."""
    sentinel = {"kind": "sentinel"}
    monkeypatch.setattr(record_ledger, "_ledger_provenance",
                        lambda comparison: sentinel)
    row = _record(tmp_path, monkeypatch, dict(NO_GATE_COMPARISON, config=dict(CONFIG)))

    assert row["provenance"] == sentinel, (
        "the entry must take its provenance from _ledger_provenance, not from "
        "comparison.get")
