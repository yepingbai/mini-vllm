"""A ledger row that states a schema_version must state the known one."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _ledger_schema_version_is_the_known_one_unbound,
)


def build(tmp_path: Path, rows: dict[str, object]) -> Path:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for name, row in rows.items():
        (ledger / name).write_text(json.dumps(row), encoding="utf-8")
    return tmp_path


def test_the_known_version_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": 1}})
    assert _ledger_schema_version_is_the_known_one_unbound(root) == []


def test_a_string_version_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": "1"}})
    (finding,) = _ledger_schema_version_is_the_known_one_unbound(root)
    assert "benchmarks/ledger/175256.json states schema_version='1'" in finding
    assert "not the row shape" in finding


def test_a_second_version_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": 2}})
    assert len(_ledger_schema_version_is_the_known_one_unbound(root)) == 1


def test_a_null_version_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": None}})
    assert len(_ledger_schema_version_is_the_known_one_unbound(root)) == 1


def test_a_boolean_version_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": True}})
    assert len(_ledger_schema_version_is_the_known_one_unbound(root)) == 1


def test_a_row_without_a_version_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"run_id": "175256"}})
    assert _ledger_schema_version_is_the_known_one_unbound(root) == []


def test_a_non_object_row_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": [1]})
    assert _ledger_schema_version_is_the_known_one_unbound(root) == []


def test_every_offending_row_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "175256.json": {"schema_version": 2},
            "172259.json": {"schema_version": 1},
            "165252.json": {"schema_version": "1"},
        },
    )
    assert len(_ledger_schema_version_is_the_known_one_unbound(root)) == 2


def test_the_finding_names_the_file(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": 0}})
    (finding,) = _ledger_schema_version_is_the_known_one_unbound(root)
    assert finding.startswith("benchmarks/ledger/175256.json")


def test_a_non_ledger_file_is_not_read(tmp_path: Path) -> None:
    root = build(tmp_path, {"175256.json": {"schema_version": 1}})
    (tmp_path / "benchmarks" / "ledger" / "notes.txt").write_text("x", encoding="utf-8")
    assert _ledger_schema_version_is_the_known_one_unbound(root) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _ledger_schema_version_is_the_known_one_unbound(root) == []
