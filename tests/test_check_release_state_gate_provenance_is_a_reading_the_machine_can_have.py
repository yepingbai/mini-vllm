"""Tests for the gate-provenance-is-a-reading-the-machine-can-have arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_provenance_is_a_reading_the_machine_can_have_unbound as arm,
)

DIGEST = "455a53b2bfb7cbacbaddbccff53b2e098fdcff033d36c535e23090d158b1ece7"
GOOD = {
    "gate_script_sha256": DIGEST,
    "python_version": "3.11.6",
    "torch_version": "2.15.0+cpu",
    "platform": "Linux-6.6.119-49.27.tl4.x86_64",
    "cpu_count": 32,
}


def _write(root: Path, provenance: object, name: str = "231859") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"provenance": provenance}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_complete_reading_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD))
    assert arm(tmp_path) == []


def test_a_record_without_provenance_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "231859"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"run_id": "231859"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_provenance_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [1, 2])
    assert arm(tmp_path) == []


def test_a_digest_that_is_not_hex_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, gate_script_sha256="deadbeef"))
    assert len(arm(tmp_path)) == 1


def test_an_uppercase_digest_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, gate_script_sha256=DIGEST.upper()))
    assert len(arm(tmp_path)) == 1


def test_a_digest_that_is_not_text_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, gate_script_sha256=12345))
    assert len(arm(tmp_path)) == 1


def test_a_version_that_opens_without_a_number_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, python_version="dev"))
    assert len(arm(tmp_path)) == 1


def test_a_torch_version_without_a_minor_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, torch_version="2"))
    assert len(arm(tmp_path)) == 1


def test_a_version_that_is_not_text_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, python_version=(3, 11)))
    assert len(arm(tmp_path)) == 1


def test_a_blank_platform_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, platform="   "))
    assert len(arm(tmp_path)) == 1


def test_a_platform_that_is_not_text_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, platform=6))
    assert len(arm(tmp_path)) == 1


def test_a_zero_core_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, cpu_count=0))
    assert len(arm(tmp_path)) == 1


def test_a_negative_core_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, cpu_count=-8))
    assert len(arm(tmp_path)) == 1


def test_a_boolean_core_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, cpu_count=True))
    assert len(arm(tmp_path)) == 1


def test_an_absurd_core_count_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, dict(GOOD, cpu_count=100000))
    assert len(arm(tmp_path)) == 1


def test_a_field_the_gate_does_not_state_is_silent(tmp_path: Path) -> None:
    partial = {k: v for k, v in GOOD.items() if k != "cpu_count"}
    _write(tmp_path, partial)
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "231859"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_provenance_is_a_reading_the_machine_can_have_unbound(root)" in text
    assert "bad_gate_provenance_is_a_reading_the_machine_can_have" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate files a provenance reading a machine cannot have" in text
