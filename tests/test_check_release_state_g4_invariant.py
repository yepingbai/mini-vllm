"""The registry's recorded G4 invariant must hold on the archive it claims.

Measured: boundary 131730, 1400 rows after it, 23 exemptions all flagged exempt,
and no row recorded after the window ticking G4_reproducibility without metrics.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

EDGE = "2026-11-30T13:33:44+0800"
ROWS = (
    {"run_id": "100001", "created_at": "2026-11-30T10:00:00+0800",
     "gates": {"G4_reproducibility": True}, "metrics": {"decode_b1": {}}},
    {"run_id": "131730", "created_at": EDGE, "gates": {"G4_reproducibility": True},
     "metrics": {}},
    {"run_id": "140001", "created_at": "2026-11-30T14:00:00+0800",
     "gates": {"G4_reproducibility": True}, "metrics": {"decode_b1": {}}},
    {"run_id": "150001", "created_at": "2026-11-30T15:00:00+0800",
     "gates": {"G4_reproducibility": False}, "metrics": {}},
)
EXEMPT = ["160001"]


def _tree(root, rows=ROWS, invariant=None, entries=None, drop_registry=False,
          drop_ledger=False):
    if not drop_ledger:
        ledger = Path(root) / "benchmarks" / "ledger"
        ledger.mkdir(parents=True, exist_ok=True)
        for row in rows:
            (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    if drop_registry:
        return
    block = {"boundary_run_id": "131730", "exempt_run_ids": list(EXEMPT),
             "rule": "no ledger entry recorded after 131730 may have "
                     "G4_reproducibility=true with empty metrics",
             "violations": []}
    if invariant is not None:
        block = invariant
    if entries is None:
        entries = [{"run_id": run, "exempt": True} for run in EXEMPT]
    base = Path(root) / "benchmarks" / "results"
    base.mkdir(parents=True, exist_ok=True)
    (base / "gate_registry.json").write_text(json.dumps(
        {"invariant": block, "entries": entries}))


def test_the_intact_archive_holds_the_invariant(tmp_path):
    _tree(tmp_path)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_tree_without_the_registry_is_not_judged(tmp_path):
    _tree(tmp_path, drop_registry=True)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_registry_without_an_invariant_is_not_judged(tmp_path):
    _tree(tmp_path)
    base = tmp_path / "benchmarks" / "results" / "gate_registry.json"
    base.write_text(json.dumps({"entries": []}))
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_boundary_the_ledger_lacks_is_not_judged(tmp_path):
    block = {"boundary_run_id": "999999", "exempt_run_ids": [], "violations": []}
    _tree(tmp_path, invariant=block)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_an_unlisted_violation_is_a_problem(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "170001", "created_at": "2026-11-30T17:00:00+0800",
                           "gates": {"G4_reproducibility": True}, "metrics": {}},)
    _tree(tmp_path, rows=rows)
    bad = crs._registry_g4_invariant_unbound(tmp_path)
    assert any("170001" in msg and "does not list it" in msg for msg in bad), bad


def test_a_listed_row_that_is_clean_is_a_problem(tmp_path):
    block = {"boundary_run_id": "131730", "exempt_run_ids": list(EXEMPT),
             "violations": ["140001"]}
    _tree(tmp_path, invariant=block)
    bad = crs._registry_g4_invariant_unbound(tmp_path)
    assert any("140001" in msg and "does not record" in msg for msg in bad), bad


def test_an_exempt_row_is_not_a_violation(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "160001", "created_at": "2026-11-30T16:00:00+0800",
                           "gates": {"G4_reproducibility": True}, "metrics": {}},)
    _tree(tmp_path, rows=rows)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_row_before_the_boundary_is_not_judged(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "120001", "created_at": "2026-11-30T12:00:00+0800",
                           "gates": {"G4_reproducibility": True}, "metrics": {}},)
    _tree(tmp_path, rows=rows)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_row_at_the_boundary_is_not_judged(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "131731", "created_at": EDGE,
                           "gates": {"G4_reproducibility": True}, "metrics": {}},)
    _tree(tmp_path, rows=rows)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_row_with_metrics_is_not_a_violation(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "180001", "created_at": "2026-11-30T18:00:00+0800",
                           "gates": {"G4_reproducibility": True},
                           "metrics": {"decode_b8": {"baseline": {}}}},)
    _tree(tmp_path, rows=rows)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_row_that_does_not_tick_the_gate_is_not_a_violation(tmp_path):
    rows = tuple(ROWS) + ({"run_id": "190001", "created_at": "2026-11-30T19:00:00+0800",
                           "gates": {"G4_reproducibility": None}, "metrics": {}},)
    _tree(tmp_path, rows=rows)
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_an_exemption_its_entry_does_not_flag_is_a_problem(tmp_path):
    _tree(tmp_path, entries=[{"run_id": "160001", "exempt": False}])
    bad = crs._registry_g4_invariant_unbound(tmp_path)
    assert any("160001" in msg and "not marked exempt" in msg for msg in bad), bad


def test_an_exemption_without_an_entry_is_not_judged(tmp_path):
    _tree(tmp_path, entries=[])
    assert crs._registry_g4_invariant_unbound(tmp_path) == []


def test_a_violation_listed_as_a_mapping_is_read(tmp_path):
    block = {"boundary_run_id": "131730", "exempt_run_ids": list(EXEMPT),
             "violations": [{"run_id": "140001"}]}
    _tree(tmp_path, invariant=block)
    bad = crs._registry_g4_invariant_unbound(tmp_path)
    assert any("140001" in msg and "does not record" in msg for msg in bad), bad
