"""A lag correlation is a correlation: it cannot leave [-1, 1]."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_lag_correlation_stays_within_one_unbound


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "062953") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "b1_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _a_lag_correlation_stays_within_one_unbound(build(tmp_path, payload))


def row(lag1: object = _MISSING, lag2: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"case": "decode_b8"}
    if lag1 is not _MISSING:
        payload["lag1"] = lag1
    if lag2 is not _MISSING:
        payload["lag2"] = lag2
    return payload


def test_a_lag_inside_the_bound_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(0.62, 0.35)]}) == []


def test_a_lag_of_one_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(1.0)]}) == []


def test_a_lag_of_minus_one_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(_MISSING, -1.0)]}) == []


def test_a_lag_above_one_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [row(1.2)]})
    assert "lag1 is 1.2" in finding


def test_a_lag_below_minus_one_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [row(_MISSING, -1.5)]})
    assert "lag2 is -1.5" in finding


def test_a_lag_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"per_case": {"decode_b1": [{"phase": "on"}, {"lag1": -1.04}]}})
    assert "outside [-1, 1]" in finding


def test_a_boolean_lag_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(True)]}) == []


def test_a_text_lag_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row("0.62")]}) == []


def test_an_object_shaped_lag_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row({"decode_b1": 1.7})]}) == []


def test_a_null_lag_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(None)]}) == []


def test_a_document_without_lags_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [{"case": "decode_b8", "t_s": 4.5}]}) == []


def test_a_lag_inside_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "062953" / "b1_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([row(1.9)]), encoding="utf-8")
    assert _a_lag_correlation_stays_within_one_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _a_lag_correlation_stays_within_one_unbound(root) == []
