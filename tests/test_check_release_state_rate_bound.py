"""An end-to-end rate cannot exceed the decode rate it contains."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _an_end_to_end_rate_does_not_beat_the_decode_rate_unbound


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "070141") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "b1_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _an_end_to_end_rate_does_not_beat_the_decode_rate_unbound(build(tmp_path, payload))


def row(decode: object = _MISSING, end_to_end: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"case": "decode_b8"}
    if decode is not _MISSING:
        payload["decode_tok_s"] = decode
    if end_to_end is not _MISSING:
        payload["out_tok_s"] = end_to_end
    return payload


def test_an_end_to_end_rate_below_the_decode_rate_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(82.4, 37.7)]}) == []


def test_an_equal_rate_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(18.28, 18.28)]}) == []


def test_a_rate_above_the_decode_rate_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [row(13.9, 18.2)]})
    assert "out_tok_s 18.2 is above decode_tok_s 13.9" in finding


def test_a_row_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"per_case": {"decode_b1": [{"phase": "on"}, row(1.0, 2.0)]}})
    assert "is above decode_tok_s" in finding


def test_a_document_with_nested_blocks_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"blocks": [{"rows": [row(5.0, 5.5)]}]})
    assert "is above decode_tok_s" in finding


def test_a_decode_rate_without_an_end_to_end_rate_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(82.4)]}) == []


def test_an_end_to_end_rate_without_a_decode_rate_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(_MISSING, 37.7)]}) == []


def test_a_text_rate_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row("82.4", 99.0)]}) == []


def test_a_null_rate_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(None, 37.7)]}) == []


def test_a_boolean_rate_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [row(True, 2.0)]}) == []


def test_a_document_without_rates_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [{"case": "decode_b8", "t_s": 4.5}]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "070141" / "b1_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([row(1.0, 2.0)]), encoding="utf-8")
    assert _an_end_to_end_rate_does_not_beat_the_decode_rate_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _an_end_to_end_rate_does_not_beat_the_decode_rate_unbound(root) == []
