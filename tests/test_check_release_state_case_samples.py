"""A case files as many readings as it says it took."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_case_files_the_readings_it_says_it_took_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, metrics: object, name: str = "161802") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "comparison.json").write_text(
        json.dumps({"run_id": name, "metrics": metrics}), encoding="utf-8"
    )
    return tmp_path


def one(tmp_path: Path, metrics: object) -> list[str]:
    return _a_case_files_the_readings_it_says_it_took_unbound(build(tmp_path, metrics))


def block(samples: object = 8, rates: object = _MISSING, ttft: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"out_tok_s": 1.0, "decode_tok_s": 1.0}
    if samples is not _MISSING:
        payload["samples"] = samples
    if rates is not _MISSING:
        payload["primary_tok_s_values"] = rates
    if ttft is not _MISSING:
        payload["ttft_values"] = ttft
    return payload


def metrics(**sides: object) -> dict[str, object]:
    return {"decode_b8": sides}


def test_a_side_filing_eight_readings_for_eight_samples_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, metrics(candidate=block(8, [1.0] * 8, [2.0] * 8))) == []


def test_both_sides_are_judged(tmp_path: Path) -> None:
    assert (
        one(
            tmp_path,
            metrics(
                baseline=block(4, [1.0] * 4, [2.0] * 4),
                candidate=block(8, [1.0] * 8, [2.0] * 8),
            ),
        )
        == []
    )


def test_a_side_filing_fewer_readings_than_it_states_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, metrics(candidate=block(8, [1.0] * 3, [2.0] * 8)))
    assert "states samples=8" in finding
    assert "3 reading(s) in primary_tok_s_values" in finding


def test_a_side_filing_more_readings_than_it_states_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, metrics(candidate=block(2, [1.0] * 3, [2.0] * 2)))
    assert "3 reading(s) in primary_tok_s_values" in finding


def test_the_ttft_list_is_read_too(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, metrics(candidate=block(8, [1.0] * 8, [2.0] * 5)))
    assert "5 reading(s) in ttft_values" in finding


def test_both_lists_short_are_reported_twice(tmp_path: Path) -> None:
    found = one(tmp_path, metrics(candidate=block(8, [1.0] * 3, [2.0] * 2)))
    assert len(found) == 2


def test_the_finding_names_the_case_and_the_side(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, metrics(candidate=block(8, [1.0] * 3, [2.0] * 8)))
    assert "case 'decode_b8'" in finding
    assert "side 'candidate'" in finding
    assert finding.startswith("gates/161802/comparison.json")


def test_a_side_without_a_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, metrics(candidate=block(_MISSING, [1.0] * 3, [2.0] * 2))) == []


def test_a_non_integer_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, metrics(candidate=block("8", [1.0] * 3, [2.0] * 2))) == []


def test_a_boolean_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, metrics(candidate=block(True, [1.0] * 3, [2.0] * 2))) == []


def test_a_side_without_either_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, metrics(candidate=block(8))) == []


def test_a_non_list_values_field_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, metrics(candidate=block(8, "readings", [2.0] * 8))) == []


def test_an_empty_metrics_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {}) == []


def test_a_non_object_metrics_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["decode_b8"]) == []


def test_a_non_object_case_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"decode_b8": ["candidate"]}) == []
