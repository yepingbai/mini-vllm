"""A proposal that states a lane must state a non-empty name."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _proposal_lane_is_a_stated_name_unbound


def build(tmp_path: Path, rounds: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in rounds.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, proposal: object) -> list[str]:
    return _proposal_lane_is_a_stated_name_unbound(
        build(tmp_path, {"172259/proposals.json": {"proposals": [proposal]}})
    )


def test_a_stated_lane_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "172259-p1", "lane": "基准方法学"}) == []


def test_an_empty_lane_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "172259-p1", "lane": ""})
    assert "proposal '172259-p1' states lane=''" in finding
    assert "names no seat" in finding


def test_a_whitespace_lane_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"id": "172259-p1", "lane": "   "})) == 1


def test_a_null_lane_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"id": "172259-p1", "lane": None})) == 1


def test_a_list_lane_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"id": "172259-p1", "lane": ["a"]})) == 1


def test_a_missing_lane_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "172259-p1", "title": "no lane key"}) == []


def test_a_non_object_proposal_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, "172259-p1") == []


def test_an_unknown_lane_name_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "172259-p1", "lane": "deploy-engineering"}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"172259/proposals.json": [{"id": "p1", "lane": ""}]})
    assert _proposal_lane_is_a_stated_name_unbound(root) == []


def test_every_offending_proposal_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "172259/proposals.json": {
                "proposals": [
                    {"id": "p1", "lane": ""},
                    {"id": "p2", "lane": "正确性/测试"},
                ]
            },
            "165252/proposals.json": {"proposals": [{"id": "p3", "lane": None}]},
        },
    )
    assert len(_proposal_lane_is_a_stated_name_unbound(root)) == 2


def test_the_finding_names_the_round_and_the_file(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "p3", "lane": ""})
    assert finding.startswith("gates/172259/proposals.json")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _proposal_lane_is_a_stated_name_unbound(root) == []
