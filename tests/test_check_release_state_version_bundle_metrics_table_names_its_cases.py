"""Tests for the bundle metrics-table arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_metrics_table_names_its_cases_unbound as arm,
)

HEADER = "case,label,unit,baseline,candidate,ratio_vs_baseline,note\n"
ROW = "decode_b1,B1 decode,tok/s,15.09,15.94,1.0558,higher_is_better\n"


def _write(root: Path, table: str | None = None, cases=None, bundle: str = "v001") -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    manifest = {
        "version": bundle,
        "run_id": "010101",
        "cases": cases if cases is not None else {"decode_b1": {"ratio": 1.05}},
    }
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if table is None:
        table = HEADER + ROW
    (d / "metrics.csv").write_text(table, encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_table_that_names_its_cases_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_two_cases_are_silent(tmp_path: Path) -> None:
    _write(
        tmp_path,
        table=HEADER + ROW + "decode_b8,B8 decode,tok/s,80.3,78.7,0.98,higher_is_better\n",
        cases={"decode_b1": {}, "decode_b8": {}},
    )
    assert arm(tmp_path) == []


def test_a_case_the_table_drops_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, cases={"decode_b1": {}, "prefill_512": {}})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "prefill_512" in rows[0]


def test_a_case_the_manifest_never_names_is_reported(tmp_path: Path) -> None:
    _write(
        tmp_path,
        table=HEADER + ROW + "decode_b9,B9 decode,tok/s,1,1,1,higher_is_better\n",
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b9" in rows[0]


def test_a_duplicated_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, table=HEADER + ROW + ROW)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "twice" in rows[0]


def test_a_missing_column_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, table="case,label,unit\n")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "lacks the column" in rows[0]


def test_every_missing_column_is_named(tmp_path: Path) -> None:
    _write(tmp_path, table="case,label,unit\n")
    row = arm(tmp_path)[0]
    assert "baseline" in row and "candidate" in row and "ratio_vs_baseline" in row


def test_a_table_without_rows_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, table=HEADER)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b1" in rows[0]


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    d.mkdir(parents=True)
    (d / "metrics.csv").write_text(HEADER + ROW, encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_manifest_without_cases_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v003"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"version": "v003"}), encoding="utf-8")
    (d / "metrics.csv").write_text(HEADER + ROW, encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_bundle_without_a_table_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v004"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"cases": {"decode_b1": {}}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, cases={"decode_b1": {}, "decode_b8": {}}, bundle="v002")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_metrics_table_names_its_cases_unbound(root)" in text
    assert "bad_version_bundle_metrics_table_names_its_cases" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle's metrics table does not carry the cases its manifest names" in text
