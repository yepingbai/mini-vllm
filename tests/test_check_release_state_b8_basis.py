"""The B8 basis a record cites must name a bundle the archive holds."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _b8_basis_names_a_bundle_the_tree_has_unbound


def build(tmp_path: Path, records: dict[str, object], versions: tuple[str, ...] = ("v010", "v011")) -> Path:
    root = tmp_path
    for name in versions:
        (root / "benchmarks" / "results" / "versions" / name).mkdir(parents=True)
    gates = root / "benchmarks" / "results" / "gates"
    for rel, doc in records.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return root


def test_a_basis_that_names_a_held_bundle_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": "unchanged; accepted v011 level"}})
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []


def test_a_basis_that_names_a_missing_bundle_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": "carried over from v099"}})
    assert len(_b8_basis_names_a_bundle_the_tree_has_unbound(root)) == 1


def test_the_finding_names_the_row_and_the_bundle(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/pytest.json": {"b8_basis": "v099 level"}})
    (finding,) = _b8_basis_names_a_bundle_the_tree_has_unbound(root)
    assert finding.startswith("gates/140604/pytest.json cites the B8 basis 'v099'")
    assert "does not hold" in finding


def test_one_missing_bundle_among_two_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": "v010 measured, restated at v098"}})
    assert len(_b8_basis_names_a_bundle_the_tree_has_unbound(root)) == 1


def test_a_repeated_bundle_is_judged_once(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": "v011 and again v011"}})
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []


def test_a_basis_that_names_no_bundle_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": "not measured this cycle"}})
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []


def test_a_non_string_basis_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": {"version": "v099"}}})
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []


def test_a_record_without_a_basis_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"cycle": "140604"}})
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []


def test_a_non_object_record_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": ["v099"]})
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []


def test_a_bundle_name_that_is_a_file_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"140604/no_gate.json": {"b8_basis": "v012 level"}})
    (root / "benchmarks" / "results" / "versions" / "v012").write_text("not a bundle", encoding="utf-8")
    assert len(_b8_basis_names_a_bundle_the_tree_has_unbound(root)) == 1


def test_every_offending_record_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "140604/no_gate.json": {"b8_basis": "v090 level"},
            "135001/no_gate.json": {"b8_basis": "v091 level"},
        },
    )
    assert len(_b8_basis_names_a_bundle_the_tree_has_unbound(root)) == 2


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _b8_basis_names_a_bundle_the_tree_has_unbound(root) == []
