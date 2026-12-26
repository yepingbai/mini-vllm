"""The registry page's full table must list the registry's own entries.

Measured on the intact archive: 1458 table rows over 1458 JSON entries, in the
JSON's own order, with every decision, recorded G4, structural G4 and metrics
cell equal to its entry's once the page's bold/warning marks and its em dash for
an unmeasured gate are read the way the page wrote them.  Zero contradictions.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

ENTRIES = (
    {"run_id": "010008", "decision": "accepted", "recorded_g4": True,
     "structural_g4": True, "metrics": "measured", "status": "measured_clean"},
    {"run_id": "011820", "decision": "rejected", "recorded_g4": True,
     "structural_g4": None, "metrics": "null", "status": "recorded_true_unmeasured"},
)


def _table(rows):
    body = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    return ("## 全表\n\n"
            "| run_id | decision | recorded G4 | structural G4 | metrics | 状态 | 证据 |\n"
            "| --- | --- | --- | --- | --- | --- | --- |\n"
            + body + "\n")


def _tree(root, rows=None, entries=ENTRIES):
    if rows is None:
        rows = [["010008", "accepted", "true", "true", "measured", "clean", "—"],
                ["011820", "rejected", "**true ⚠**", "—", "null", "unmeasured", "—"]]
    base = Path(root) / "benchmarks" / "results"
    base.mkdir(parents=True, exist_ok=True)
    (base / "gate_registry.json").write_text(json.dumps({"entries": list(entries)}))
    (base / "GATE_REGISTRY.md").write_text(_table(rows))


def test_the_real_page_lists_its_entries():
    assert crs._gate_registry_md_table_unbound(ROOT) == []


def test_an_agreeing_page_passes(tmp_path):
    _tree(tmp_path)
    assert crs._gate_registry_md_table_unbound(tmp_path) == []


def test_a_missing_page_is_silent(tmp_path):
    base = Path(tmp_path) / "benchmarks" / "results"
    base.mkdir(parents=True)
    (base / "gate_registry.json").write_text(json.dumps({"entries": list(ENTRIES)}))
    assert crs._gate_registry_md_table_unbound(tmp_path) == []


def test_a_table_with_another_decision_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "rejected", "true", "true", "measured", "x", "—"],
                          ["011820", "rejected", "true", "—", "null", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert len(bad) == 1 and "decision" in bad[0]


def test_a_table_recording_the_wrong_gate_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "false", "true", "measured", "x", "—"],
                          ["011820", "rejected", "true", "—", "null", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert len(bad) == 1 and "recorded_g4" in bad[0]


def test_a_structural_reading_the_entry_does_not_have_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "true", "true", "measured", "x", "—"],
                          ["011820", "rejected", "true", "false", "null", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert len(bad) == 1 and "structural_g4" in bad[0]


def test_a_wrong_metrics_word_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "true", "true", "null", "x", "—"],
                          ["011820", "rejected", "true", "—", "null", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert len(bad) == 1 and "metrics" in bad[0]


def test_a_row_over_no_entry_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "true", "true", "measured", "x", "—"],
                          ["011820", "rejected", "true", "—", "null", "x", "—"],
                          ["999999", "accepted", "true", "true", "measured", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert any("999999" in line for line in bad)


def test_a_row_count_that_misses_an_entry_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "true", "true", "measured", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert len(bad) == 1 and "1 rows over the registry's 2" in bad[0]


def test_a_round_listed_twice_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "true", "true", "measured", "x", "—"],
                          ["011820", "rejected", "true", "—", "null", "x", "—"],
                          ["010008", "accepted", "true", "true", "measured", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert any("twice" in line for line in bad)


def test_a_reordered_table_is_a_contradiction(tmp_path):
    _tree(tmp_path, rows=[["011820", "rejected", "true", "—", "null", "x", "—"],
                          ["010008", "accepted", "true", "true", "measured", "x", "—"]])
    bad = crs._gate_registry_md_table_unbound(tmp_path)
    assert len(bad) == 1 and "order" in bad[0]


def test_the_em_dash_states_no_reading(tmp_path):
    _tree(tmp_path, rows=[["010008", "accepted", "true", "—", "measured", "x", "—"],
                          ["011820", "rejected", "true", "—", "null", "x", "—"]],
          entries=[dict(ENTRIES[0], structural_g4=None), ENTRIES[1]])
    assert crs._gate_registry_md_table_unbound(tmp_path) == []


def test_a_page_without_the_table_is_silent(tmp_path):
    base = Path(tmp_path) / "benchmarks" / "results"
    base.mkdir(parents=True)
    (base / "gate_registry.json").write_text(json.dumps({"entries": list(ENTRIES)}))
    (base / "GATE_REGISTRY.md").write_text("# nothing here\n")
    assert crs._gate_registry_md_table_unbound(tmp_path) == []


def test_a_registry_without_entries_is_silent(tmp_path):
    base = Path(tmp_path) / "benchmarks" / "results"
    base.mkdir(parents=True)
    (base / "gate_registry.json").write_text(json.dumps({"summary": {}}))
    (base / "GATE_REGISTRY.md").write_text(_table([["010008", "accepted", "true", "true",
                                                    "measured", "x", "—"]]))
    assert crs._gate_registry_md_table_unbound(tmp_path) == []
