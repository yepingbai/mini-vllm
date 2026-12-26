"""A row's own run_id must be the run its file is filed under."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_ledger_row_is_filed_under_the_run_it_names_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, stem: str = "113352") -> Path:
    path = tmp_path / "benchmarks" / "ledger" / f"{stem}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object, stem: str = "113352") -> list[str]:
    return _a_ledger_row_is_filed_under_the_run_it_names_unbound(build(tmp_path, payload, stem))


def row(run_id: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"decision": "rejected", "agent": "agent1"}
    if run_id is not _MISSING:
        payload["run_id"] = run_id
    return payload


def test_a_row_naming_its_own_file_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, row("113352")) == []


def test_an_integer_that_spells_the_same_run_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, row(113352)) == []


def test_surrounding_space_is_not_a_different_run(tmp_path: Path) -> None:
    assert one(tmp_path, row("  113352 ")) == []


def test_a_row_naming_another_run_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, row("101552"))
    assert "the row states run_id '101552'" in finding


def test_the_finding_names_the_file_it_lives_under(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, row("094247"))
    assert finding.startswith("113352: ")


def test_a_row_without_a_run_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, row()) == []


def test_a_null_run_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, row(None)) == []


def test_a_boolean_run_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, row(True)) == []


def test_a_blank_run_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, row("   ")) == []


def test_a_container_run_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, row(["113352"])) == []


def test_a_non_six_digit_stem_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, row("113352"), stem="not-a-run") == []


def test_a_list_shaped_row_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [row("101552")]) == []


def test_a_tree_without_a_ledger_is_clean(tmp_path: Path) -> None:
    assert _a_ledger_row_is_filed_under_the_run_it_names_unbound(tmp_path) == []


def test_every_flagged_row_states_both_names(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, row(900001))
    assert "900001" in finding and "which is not the run" in finding
