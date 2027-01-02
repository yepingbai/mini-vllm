"""Tests for the bundle page arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_bundle_page_names_the_release_it_draws_unbound as arm,
)

SHA = "abcdef1234567890"


def _write(
    root: Path,
    body: str | None = None,
    manifest: dict | None = None,
    bundle: str = "v001",
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    m = {
        "version": bundle,
        "run_id": "010101",
        "candidate_sha": SHA,
    }
    if manifest:
        m.update(manifest)
    (d / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    if body is None:
        body = f"<html><body><h1>{bundle}</h1><p>run 010101</p><p>{SHA}</p></body></html>"
    (d / "dashboard.html").write_text(body, encoding="utf-8")


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_page_that_names_its_release_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_page_that_never_names_its_version_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, body=f"<html><p>010101</p><p>{SHA}</p></html>")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v001" in rows[0]


def test_a_page_that_never_names_its_run_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, body=f"<html><p>v001</p><p>{SHA}</p></html>")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]


def test_a_page_that_never_names_its_commit_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, body="<html><p>v001</p><p>010101</p></html>")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert SHA in rows[0]


def test_all_three_missing_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, body="<html></html>")
    assert len(arm(tmp_path)) == 3


def test_a_manifest_without_a_commit_is_read_for_the_rest(tmp_path: Path) -> None:
    _write(tmp_path, manifest={"candidate_sha": ""})
    assert arm(tmp_path) == []


def test_a_manifest_without_a_run_is_read_for_the_rest(tmp_path: Path) -> None:
    _write(tmp_path, manifest={"run_id": ""})
    assert arm(tmp_path) == []


def test_a_bundle_without_a_page_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"version": "v002", "run_id": "010102"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "versions" / "v003"
    d.mkdir(parents=True)
    (d / "dashboard.html").write_text("<html></html>", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, bundle="v001")
    _write(tmp_path, body="<html><p>v002 010101</p></html>", bundle="v002")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_a_page_naming_another_version_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, body=f"<html><h1>v009</h1><p>010101</p><p>{SHA}</p></html>")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v009" not in rows[0] or "never names" in rows[0]


def test_an_empty_page_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, body="")
    assert len(arm(tmp_path)) == 3


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_bundle_page_names_the_release_it_draws_unbound(root)" in text
    assert "bad_version_bundle_page_names_the_release_it_draws" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle's page does not name the release it was drawn for" in text
