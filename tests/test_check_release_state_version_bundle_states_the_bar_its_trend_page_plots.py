"""Tests for the bundle gate-bar arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_states_the_bar_its_trend_page_plots_unbound as arm,
)


def _write(
    root: Path,
    bundle: str = "v001",
    manifest_gate: object = 1.03,
    trend_gate: object = 1.03,
    manifest: bool = True,
    trend: bool = True,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        (d / "manifest.json").write_text(
            json.dumps({"version": bundle, "gate": manifest_gate}), encoding="utf-8"
        )
    if trend:
        (d / "trend.json").write_text(
            json.dumps({"gate": trend_gate, "points": []}), encoding="utf-8"
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_agreeing_bundle_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_many_agreeing_bundles_are_silent(tmp_path: Path) -> None:
    for n in range(1, 4):
        _write(tmp_path, bundle=f"v00{n}")
    assert arm(tmp_path) == []


def test_a_manifest_bar_above_the_page_bar_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, manifest_gate=1.05)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "manifest.json" in rows[0]
    assert "trend.json" in rows[0]


def test_a_page_bar_above_the_manifest_bar_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, trend_gate=1.10)
    assert len(arm(tmp_path)) == 1


def test_a_bar_a_cent_low_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, trend_gate=1.02)
    assert len(arm(tmp_path)) == 1


def test_a_manifest_without_a_bar_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, manifest_gate=None)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "no numeric gate bar" in rows[0]


def test_a_page_without_a_bar_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, trend_gate=None)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "plots against no numeric gate bar" in rows[0]


def test_a_boolean_bar_is_not_a_bar(tmp_path: Path) -> None:
    _write(tmp_path, manifest_gate=True, trend_gate=True)
    assert len(arm(tmp_path)) == 1


def test_a_bar_at_parity_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, manifest_gate=1.0, trend_gate=1.0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not above parity" in rows[0]


def test_a_bar_below_parity_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, manifest_gate=0.97, trend_gate=0.97)
    assert len(arm(tmp_path)) == 1


def test_a_bundle_that_drifts_from_the_chain_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001", manifest_gate=1.03, trend_gate=1.03)
    _write(tmp_path, bundle="v002", manifest_gate=1.05, trend_gate=1.05)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]
    assert "v001" in rows[0]


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_page_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, trend=False)
    assert arm(tmp_path) == []


def test_a_page_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v003"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"gate": 1.03}), encoding="utf-8")
    (d / "trend.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v004"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{}", encoding="utf-8")
    (d / "trend.json").write_text(json.dumps({"gate": 1.03}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_states_the_bar_its_trend_page_plots_unbound(root)" in text
    assert "bad_version_bundle_states_the_bar_its_trend_page_plots" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle does not state the bar its own page draws" in text
