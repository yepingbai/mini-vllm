"""A lane's ceiling_estimate must say how far the variable could go."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    CEILING_ESTIMATE_GRANDFATHERED,
    _ceiling_estimate_states_how_far_it_could_go_unbound,
)


def build(tmp_path: Path, estimate: object, run_id: str = "015250") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "lane_p5.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if estimate is not _MISSING:
        payload["ceiling_estimate"] = estimate
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, estimate: object, run_id: str = "015250") -> list[str]:
    return _ceiling_estimate_states_how_far_it_could_go_unbound(build(tmp_path, estimate, run_id))


def test_a_stated_estimate_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "0.62 - the KV read tail is the whole of the gap") == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_estimate_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "   ")
    assert "says nothing" in finding


def test_a_padded_estimate_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, " 0.62 的墙")
    assert "whitespace to trim" in finding


def test_a_wrapping_estimate_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "0.62 的墙\n第二行")
    assert "second line" in finding


def test_a_named_estimate_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"ceiling": "0.62 的墙"}) == []


def test_an_empty_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"  ": "0.62"})
    assert "name that says nothing" in finding


def test_a_padded_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {" ceiling": "0.62"})
    assert "whitespace to trim" in finding


def test_a_number_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, 0.62) == []


def test_a_structure_beside_a_string_is_read(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"basis": {"why": "结构"}, "ceiling": "   "})
    assert "says nothing" in finding


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "015250" / "lane_p5.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _ceiling_estimate_states_how_far_it_could_go_unbound(tmp_path) == []


def test_the_grandfathered_lane_is_not_judged(tmp_path: Path) -> None:
    assert "054855" in CEILING_ESTIMATE_GRANDFATHERED
    assert one(tmp_path, "第一段\n第二段", run_id="054855") == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _ceiling_estimate_states_how_far_it_could_go_unbound(root) == []
