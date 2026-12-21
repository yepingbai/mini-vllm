"""Tests for the bundle metrics-values arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_metrics_table_repeats_its_manifest_numbers_unbound as arm,
)

HEADER = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"


def _write(
    root: Path,
    bundle: str = "v001",
    cases: dict | None = None,
    rows: list[str] | None = None,
    manifest: bool = True,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        held = cases if cases is not None else {
            "decode_b1": {"baseline": 5.447051556022358, "candidate": 5.50108804930078,
                          "ratio": 1.0099203197771605}
        }
        (d / "manifest.json").write_text(json.dumps({"version": bundle, "cases": held}),
                                         encoding="utf-8")
    body = rows if rows is not None else [
        "decode_b1,decode b1,tok/s,5.4471,5.5011,1.0099,\n"
    ]
    (d / "metrics.csv").write_text(HEADER + "".join(body), encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_table_that_repeats_its_manifest_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_table_rounded_to_four_decimals_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, cases={"decode_b8": {"baseline": 1.0400138286997485,
                                          "candidate": 2.0, "ratio": 1.04}},
           rows=["decode_b8,decode b8,tok/s,1.0400,2.0000,1.0400,\n"])
    assert arm(tmp_path) == []


def test_a_baseline_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,5.0000,5.5011,1.0099,\n"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b1" in rows[0]
    assert "baseline" in rows[0]


def test_a_candidate_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,5.4471,6.0000,1.0099,\n"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate" in rows[0]


def test_a_ratio_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,5.4471,5.5011,1.1000,\n"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "ratio_vs_baseline" in rows[0]


def test_a_number_off_in_the_fourth_decimal_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,5.4472,5.5011,1.0099,\n"])
    assert len(arm(tmp_path)) == 1


def test_every_column_of_a_row_is_judged(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,5.0000,6.0000,1.5000,\n"])
    assert len(arm(tmp_path)) == 3


def test_a_case_the_manifest_never_named_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rows=["prefill_512,prefill,tok/s,1.0000,2.0000,2.0000,\n"])
    assert arm(tmp_path) == []


def test_a_manifest_case_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cases={"decode_b1": 1.5})
    assert arm(tmp_path) == []


def test_a_manifest_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"version": "v002"}), encoding="utf-8")
    (d / "metrics.csv").write_text(HEADER, encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v003"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    (d / "metrics.csv").write_text(HEADER + "decode_b1,x,tok/s,1.0,2.0,2.0,\n",
                                   encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_cell_that_is_not_a_number_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,n/a,5.5011,1.0099,\n"])
    assert arm(tmp_path) == []


def test_an_empty_cell_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,,5.5011,1.0099,\n"])
    assert arm(tmp_path) == []


def test_a_row_without_the_ratio_column_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, rows=["decode_b1,decode b1,tok/s,5.4471,5.5011,\n"])
    assert arm(tmp_path) == []


def test_a_table_without_a_header_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v004"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(
        json.dumps({"cases": {"decode_b1": {"baseline": 1.0}}}), encoding="utf-8")
    (d / "metrics.csv").write_text("", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002",
           rows=["decode_b1,decode b1,tok/s,5.0000,5.5011,1.0099,\n"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_metrics_table_repeats_its_manifest_numbers_unbound(root)" in text
    assert "bad_version_bundle_metrics_table_repeats_its_manifest_numbers" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle's metrics table prints a number its manifest does not hold" in text
