"""A proposal's clock string must be the time it stamped."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proposal_clock_is_the_time_it_stamped_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, name: str = "133734") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / name / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object, name: str = "133734") -> list[str]:
    return _a_proposal_clock_is_the_time_it_stamped_unbound(
        build(tmp_path, payload, name)
    )


def item(clock: object = _MISSING, stamped: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"id": "133734-p5", "lane": "probe"}
    if clock is not _MISSING:
        payload["filed_clock"] = clock
    if stamped is not _MISSING:
        payload["filed_at"] = stamped
    return payload


def test_a_matching_pair_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item("13:40:27", "2026-12-26T13:40:27+08:00")]}) == []


def test_a_matching_pair_with_another_offset_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item("05:40:27", "2026-12-26T05:40:27Z")]}) == []


def test_a_disagreeing_pair_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"proposals": [item("09:15:00", "2026-12-26T13:40:02+08:00")]})
    assert "says filed_clock 09:15:00 but stamps 2026-12-26T13:40:02+08:00" in finding


def test_the_finding_names_the_proposal(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"proposals": [item("09:15:00", "2026-12-26T13:40:02+08:00")]})
    assert "'133734-p5'" in finding


def test_the_finding_names_the_round_file(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"proposals": [item("09:15:00", "2026-12-26T13:40:02+08:00")]})
    assert finding.startswith("gates/133734/proposals.json: ")


def test_an_unparseable_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item("09:15:00", "yesterday")]}) == []


def test_a_missing_clock_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item(stamped="2026-12-26T13:40:02+08:00")]}) == []


def test_a_missing_stamp_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item(clock="09:15:00")]}) == []


def test_a_non_string_clock_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item(91500, "2026-12-26T13:40:02+08:00")]}) == []


def test_an_item_that_is_not_a_dict_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": ["133734-p5"]}) == []


def test_a_document_without_proposals_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"cycle": "133734"}) == []


def test_a_proposals_value_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": "133734-p5"}) == []


def test_a_grandfathered_round_is_set_aside(tmp_path: Path) -> None:
    assert one(tmp_path, {"proposals": [item("12:11:41", "2026-12-26T12:11:56+08:00")]}, "121123") == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [item("09:15:00", "2026-12-26T13:40:02+08:00")]) == []


def test_a_tree_without_gates_is_clean(tmp_path: Path) -> None:
    assert _a_proposal_clock_is_the_time_it_stamped_unbound(tmp_path) == []
