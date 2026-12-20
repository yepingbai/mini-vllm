"""A registry entry's own reading of its row must be that row's reading.

Measured on the intact archive: 1457 entries against 1457 rows, 93 called
``measured``, 11 ``empty`` and 1353 ``null``, each matching the shape of the
row's own metrics block, and every ``recorded_g4`` equal to the row's
G4_reproducibility tick.  Zero contradictions.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

RUN = "010008"
ROW = {"run_id": RUN, "created_at": "2026-11-30T01:17:36+0800",
       "decision": "accepted", "metrics": {"primary_tok_s": {"b1": 5.5}},
       "gates": {"G4_reproducibility": True}}


def _tree(root, entry=None, row=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not False:
        (ledger / f"{RUN}.json").write_text(json.dumps(row if row is not None else ROW))
    registry = Path(root) / "benchmarks" / "results" / "gate_registry.json"
    registry.parent.mkdir(parents=True, exist_ok=True)
    body = {"run_id": RUN, "metrics": "measured", "recorded_g4": True} \
        if entry is None else entry
    registry.write_text(json.dumps({"entries": [body]}))


def test_the_real_registry_reads_its_rows():
    assert crs._registry_entry_reading_unbound(ROOT) == []


def test_an_agreeing_entry_passes(tmp_path):
    _tree(tmp_path)
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_measured_over_a_metricless_row_is_a_contradiction(tmp_path):
    _tree(tmp_path, row=dict(ROW, metrics=None))
    bad = crs._registry_entry_reading_unbound(tmp_path)
    assert len(bad) == 1 and "measured" in bad[0]


def test_null_over_a_measured_row_is_a_contradiction(tmp_path):
    _tree(tmp_path, entry={"run_id": RUN, "metrics": "null", "recorded_g4": True})
    bad = crs._registry_entry_reading_unbound(tmp_path)
    assert len(bad) == 1 and "null" in bad[0]


def test_an_empty_metrics_block_is_its_own_shape(tmp_path):
    _tree(tmp_path, entry={"run_id": RUN, "metrics": "empty", "recorded_g4": True},
          row=dict(ROW, metrics={}))
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_calling_an_empty_block_measured_is_a_contradiction(tmp_path):
    _tree(tmp_path, row=dict(ROW, metrics={}))
    bad = crs._registry_entry_reading_unbound(tmp_path)
    assert len(bad) == 1 and "empty" in bad[0]


def test_recording_a_gate_the_row_did_not_is_a_contradiction(tmp_path):
    _tree(tmp_path, row=dict(ROW, gates={"G4_reproducibility": False}))
    bad = crs._registry_entry_reading_unbound(tmp_path)
    assert len(bad) == 1 and "records G4" in bad[0]


def test_a_row_that_states_no_g4_tick_is_not_judged(tmp_path):
    _tree(tmp_path, row=dict(ROW, gates={"G4_reproducibility": None}))
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_a_row_without_a_gates_block_is_not_judged(tmp_path):
    row = {key: value for key, value in ROW.items() if key != "gates"}
    _tree(tmp_path, row=row)
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_an_unknown_metrics_word_states_nothing(tmp_path):
    _tree(tmp_path, entry={"run_id": RUN, "metrics": "whatever", "recorded_g4": True},
          row=dict(ROW, metrics=None))
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_an_entry_without_a_row_states_nothing(tmp_path):
    _tree(tmp_path, row=False)
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_an_archive_without_a_registry_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_a_registry_without_entries_is_silent(tmp_path):
    registry = Path(tmp_path) / "benchmarks" / "results" / "gate_registry.json"
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(json.dumps({"summary": {}}))
    assert crs._registry_entry_reading_unbound(tmp_path) == []


def test_a_missing_row_hides_nothing_else(tmp_path):
    _tree(tmp_path)
    row = dict(ROW, metrics=None, gates={"G4_reproducibility": False})
    (Path(tmp_path) / "benchmarks" / "ledger" / f"{RUN}.json").write_text(json.dumps(row))
    assert len(crs._registry_entry_reading_unbound(tmp_path)) == 2
