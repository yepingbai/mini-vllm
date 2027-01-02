"""Tests for the bundle reason-line arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_reason_is_the_reason_its_row_filed_unbound as arm,
)

LONG = "perf_index 1.1659 vs the 1.03 bar, driven by one variable: the process-wide int decode loop"


def _write(
    root: Path,
    bundle: str = "v001",
    stated: object = LONG,
    recorded: object = LONG,
    manifest: bool = True,
    row: bool = True,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    run_id = f"01010{bundle[-1]}"
    if row:
        (ledger / f"{run_id}.json").write_text(
            json.dumps({"run_id": run_id, "reason": recorded}), encoding="utf-8"
        )
    if manifest:
        (d / "manifest.json").write_text(
            json.dumps(
                {"version": bundle, "reason": stated,
                 "ledger_entry": f"benchmarks/ledger/{run_id}.json"}
            ),
            encoding="utf-8",
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_reason_quoted_word_for_word_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_shortened_reason_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, stated=LONG[:40])
    assert arm(tmp_path) == []


def test_two_empty_reasons_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, stated="", recorded="")
    assert arm(tmp_path) == []


def test_an_invented_reason_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="perf_index 1.9 on a warm cache")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "never filed" in rows[0]


def test_a_reason_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, recorded="bounded dense KV mirror for b>=2 decode: decode_b8 up")
    assert len(arm(tmp_path)) == 1


def test_a_dropped_reason_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "states no reason" in rows[0]


def test_a_reason_where_the_row_filed_none_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, recorded="")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "filed none" in rows[0]


def test_a_reason_that_only_shares_a_prefix_of_a_word_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, stated=LONG[:-3] + "xyz")
    assert len(arm(tmp_path)) == 1


def test_a_manifest_reason_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, stated=11659)
    assert arm(tmp_path) == []


def test_a_row_reason_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, recorded=["perf_index"])
    assert arm(tmp_path) == []


def test_a_bundle_without_a_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, row=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_without_a_citation_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v004"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"reason": "anything"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", stated="a sentence the row never filed")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_reason_is_the_reason_its_row_filed_unbound(root)" in text
    assert "bad_version_bundle_reason_is_the_reason_its_row_filed" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle states a reason its own row never filed" in text
