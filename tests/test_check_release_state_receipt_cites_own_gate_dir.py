"""Tests for the receipt arm: a receipt lists only its own gate directory."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_receipt_cites_only_its_own_gate_dir" + "_unbound")


def write_receipt(root: Path, run_id: str, files: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "no_gate.json").write_text(json.dumps({"changed_files": files}), encoding="utf-8")


def own(run_id: str = "163028") -> list[str]:
    return [
        f"benchmarks/results/gates/{run_id}/no_gate.json",
        f"benchmarks/results/gates/{run_id}/pytest.json",
        "docs/CYCLE_RUNBOOK.md",
    ]


def test_its_own_gate_paths_are_silent(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", own())
    assert arm(tmp_path) == []


def test_a_foreign_gate_path_is_reported(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", own() + ["benchmarks/results/gates/160440/pytest.json"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "160440" in bad[0]


def test_the_message_quotes_the_round_and_the_path(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", ["benchmarks/results/gates/160440/no_gate.json"])
    message = arm(tmp_path)[0]
    assert "163028" in message
    assert "benchmarks/results/gates/160440/no_gate.json" in message


def test_two_foreign_paths_are_two_findings(tmp_path: Path) -> None:
    write_receipt(
        tmp_path,
        "163028",
        [
            "benchmarks/results/gates/160440/no_gate.json",
            "benchmarks/results/gates/160440/pytest.json",
        ],
    )
    assert len(arm(tmp_path)) == 2


def test_a_retry_suffix_directory_counts_as_a_round(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", ["benchmarks/results/gates/160440-r2/pytest.json"])
    assert len(arm(tmp_path)) == 1


def test_a_receipt_without_changed_files_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "163028"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "no_gate.json").write_text(json.dumps({"decision": "rejected"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_changed_files_field_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", "benchmarks/results/gates/160440/no_gate.json")
    assert arm(tmp_path) == []


def test_a_receipt_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "163028"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "no_gate.json").write_text(json.dumps(["x"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_receipt_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "163028"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "no_gate.json").write_text("{nope", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_skipped(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", own() + [7])
    assert arm(tmp_path) == []


def test_a_path_outside_the_gate_tree_is_skipped(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", ["docs/CYCLE_RUNBOOK.md", "scripts/run_gate.py"])
    assert arm(tmp_path) == []


def test_a_shared_calibration_directory_is_not_a_round(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", ["benchmarks/results/gates/aa_calibration/summary.json"])
    assert arm(tmp_path) == []


def test_a_named_directory_that_is_not_a_run_id_is_skipped(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", ["benchmarks/results/gates/probe/summary.json"])
    assert arm(tmp_path) == []


def test_a_prose_mention_is_skipped(tmp_path: Path) -> None:
    write_receipt(tmp_path, "163028", ["the file lives under benchmarks/results/gates/160440/"])
    assert arm(tmp_path) == []


def test_a_grandfathered_round_is_silent(tmp_path: Path) -> None:
    write_receipt(tmp_path, "051401", ["benchmarks/results/gates/040355/pytest.json"])
    assert arm(tmp_path) == []


def test_the_same_break_in_another_round_is_reported(tmp_path: Path) -> None:
    write_receipt(tmp_path, "051401", ["benchmarks/results/gates/040355/pytest.json"])
    write_receipt(tmp_path, "163028", ["benchmarks/results/gates/040355/pytest.json"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "163028" in bad[0]


def test_every_round_is_reported_in_order(tmp_path: Path) -> None:
    write_receipt(tmp_path, "120000", ["benchmarks/results/gates/090000/a.json"])
    write_receipt(tmp_path, "090001", ["benchmarks/results/gates/080000/b.json"])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "090001" in bad[0]
    assert "120000" in bad[1]


def test_a_good_round_beside_a_bad_one_is_silent(tmp_path: Path) -> None:
    write_receipt(tmp_path, "090000", own("090000"))
    write_receipt(tmp_path, "120000", ["benchmarks/results/gates/160440/x.json"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]
