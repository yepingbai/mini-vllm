"""Averaging samples into pairs cannot widen their spread."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _the_paired_spread_is_not_wider_than_the_samples_unbound


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "080505") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "b1_episode_archive.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _the_paired_spread_is_not_wider_than_the_samples_unbound(build(tmp_path, payload))


def record(samples: object = _MISSING, pairs: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"case": "decode_b8", "arm": "off"}
    if samples is not _MISSING:
        payload["sample_sd"] = samples
    if pairs is not _MISSING:
        payload["pair_sd"] = pairs
    return payload


def test_a_narrower_paired_spread_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.1329, 0.0641)]}) == []


def test_an_equal_paired_spread_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.05, 0.05)]}) == []


def test_a_wider_paired_spread_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [record(0.05, 0.09)]})
    assert "pair_sd 0.09 is wider than sample_sd 0.05" in finding


def test_a_record_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"per_case": {"decode_b1": [{"phase": "on"}, record(0.01, 0.02)]}})
    assert "is wider than sample_sd" in finding


def test_a_record_nested_in_a_dict_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"summary": {"decode_b8": record(0.02, 0.03)}})
    assert "is wider than sample_sd" in finding


def test_samples_without_pairs_are_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.05)]}) == []


def test_pairs_without_samples_are_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(_MISSING, 0.09)]}) == []


def test_a_text_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record("0.05", 0.09)]}) == []


def test_a_null_paired_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(0.05, None)]}) == []


def test_a_boolean_spread_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(True, 0.09)]}) == []


def test_the_three_run_median_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [{**record(0.001, _MISSING), "med3_sd": 0.5}]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "080505" / "b1_episode_archive.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([record(0.01, 0.09)]), encoding="utf-8")
    assert _the_paired_spread_is_not_wider_than_the_samples_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _the_paired_spread_is_not_wider_than_the_samples_unbound(root) == []
