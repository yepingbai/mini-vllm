"""A gate record cannot be stamped before its round opened."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_gate_record_is_not_stamped_before_its_round_opened_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, name: str = "144238") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / name
        / "comparison.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object, name: str = "144238") -> list[str]:
    return _a_gate_record_is_not_stamped_before_its_round_opened_unbound(
        build(tmp_path, payload, name)
    )


def stamp(created_at: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"kind": "gate_comparison", "run_id": "144238"}
    if created_at is not _MISSING:
        payload["created_at"] = created_at
    return payload


def test_a_record_stamped_after_the_round_opened_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("2026-12-26T14:51:07+08:00")) == []


def test_a_record_stamped_at_the_opening_second_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("2026-12-26T14:42:38+08:00")) == []


def test_a_record_stamped_on_another_offset_day_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("2026-12-26T06:51:07Z")) == []


def test_a_record_stamped_before_the_opening_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, stamp("2026-12-26T09:15:00+08:00"))
    assert "it is stamped 2026-12-26T09:15:00+08:00" in finding


def test_the_finding_says_the_directory_names_the_clock(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, stamp("2026-12-26T09:15:00+08:00"))
    assert "before the clock its own directory names" in finding


def test_the_finding_names_the_round_directory(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, stamp("2026-12-26T09:15:00+08:00"))
    assert finding.startswith("gates/144238/comparison.json: ")


def test_a_record_without_a_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, stamp()) == []


def test_an_unparseable_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("just now")) == []


def test_a_non_string_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, stamp(144238)) == []


def test_a_directory_that_is_not_a_clock_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("2026-12-26T09:15:00+08:00"), "aa_calibration") == []


def test_a_five_digit_directory_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("2026-12-26T09:15:00+08:00"), "14423") == []


def test_a_directory_with_a_suffix_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, stamp("2026-12-26T09:15:00+08:00"), "141002-r2") == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [stamp("2026-12-26T09:15:00+08:00")]) == []


def test_another_record_name_is_not_read(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "144238"
    path.mkdir(parents=True, exist_ok=True)
    (path / "no_gate.json").write_text(
        json.dumps(stamp("2026-12-26T09:15:00+08:00")), encoding="utf-8"
    )
    assert _a_gate_record_is_not_stamped_before_its_round_opened_unbound(tmp_path) == []


def test_a_tree_without_gates_is_clean(tmp_path: Path) -> None:
    assert _a_gate_record_is_not_stamped_before_its_round_opened_unbound(tmp_path) == []
