"""A spread of three runs cannot come out below zero."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_three_run_spread_is_not_negative_unbound


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "101552") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / run_id
        / "b1_episode_archive.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _a_three_run_spread_is_not_negative_unbound(build(tmp_path, payload))


def record(spread: object = _MISSING, samples: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"case": "decode_b8", "n": 4}
    if spread is not _MISSING:
        payload["med3_sd"] = spread
    if samples is not _MISSING:
        payload["sample_sd"] = samples
    return payload


def test_a_positive_spread_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.0412)]}) == []


def test_a_zero_spread_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.0)]}) == []


def test_a_negative_spread_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [record(-0.0021)]})
    assert "med3_sd -0.0021 is below zero" in finding


def test_a_spread_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"per_case": {"decode_b1": [{"phase": "on"}, record(-0.5)]}})
    assert "is below zero" in finding


def test_a_spread_nested_in_a_dict_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"summary": {"decode_b8": record(-1e-9)}})
    assert "is below zero" in finding


def test_every_negative_spread_is_reported(tmp_path: Path) -> None:
    findings = one(tmp_path, {"rows": [record(-0.1), record(-0.2)]})
    assert len(findings) == 2


def test_a_record_without_the_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(_MISSING, 0.05)]}) == []


def test_a_text_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record("-0.1")]}) == []


def test_a_null_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(None)]}) == []


def test_a_boolean_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(False)]}) == []


def test_a_wider_three_run_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.09, 0.05)]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / "101552"
        / "b1_episode_archive.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([record(-0.1)]), encoding="utf-8")
    assert _a_three_run_spread_is_not_negative_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _a_three_run_spread_is_not_negative_unbound(root) == []
