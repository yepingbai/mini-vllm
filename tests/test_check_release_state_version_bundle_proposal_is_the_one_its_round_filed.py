"""Tests for the bundle proposal-id arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_proposal_is_the_one_its_round_filed_unbound as arm,
)

PROPOSAL = "runtime-threads-033005"


def _write(
    root: Path,
    bundle: str = "v001",
    stated: object = PROPOSAL,
    recorded: object = PROPOSAL,
    manifest: bool = True,
    row: bool = True,
    cite: str | None = None,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    run_id = f"02020{bundle[-1]}"
    if row:
        (ledger / f"{run_id}.json").write_text(
            json.dumps({"run_id": run_id, "proposal_id": recorded}), encoding="utf-8"
        )
    if manifest:
        payload: dict = {"version": bundle, "proposal_id": stated}
        payload["ledger_entry"] = cite or f"benchmarks/ledger/{run_id}.json"
        (d / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_bundle_naming_its_rounds_proposal_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_proposal_from_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="thd-091641-prefill-threads")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "filed" in rows[0]
    assert PROPOSAL in rows[0]


def test_a_shortened_proposal_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="runtime-threads")
    assert len(arm(tmp_path)) == 1


def test_a_dropped_proposal_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated="")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "names no proposal" in rows[0]


def test_a_manifest_proposal_that_is_not_a_string_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, stated=["runtime-threads-033005"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "names no proposal" in rows[0]


def test_a_row_that_filed_no_proposal_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, recorded=None, stated="anything")
    assert arm(tmp_path) == []


def test_a_row_proposal_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, recorded=33005)
    assert arm(tmp_path) == []


def test_a_row_proposal_that_is_empty_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, recorded="")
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
    (d / "manifest.json").write_text(
        json.dumps({"proposal_id": PROPOSAL}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_citation_that_names_no_file_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, cite="benchmarks/ledger/999999.json")
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_row_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    row = tmp_path / "benchmarks" / "ledger" / "020201.json"
    row.write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v006"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, bundle="v002", stated="attn-kv-081008")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_proposal_is_the_one_its_round_filed_unbound(root)" in text
    assert "bad_version_bundle_proposal_is_the_one_its_round_filed" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle names a proposal its own row never filed" in text
