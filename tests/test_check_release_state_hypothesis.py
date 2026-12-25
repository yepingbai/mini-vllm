"""A lane's hypothesis must be its own claim, stated once per round."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _hypothesis_is_the_lane_s_own_claim_unbound,
)


def build(tmp_path: Path, runs: dict[str, dict[str, object]]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for run, docs in runs.items():
        for name, doc in docs.items():
            path = gates / run / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, docs: dict[str, object]) -> list[str]:
    return _hypothesis_is_the_lane_s_own_claim_unbound(build(tmp_path, {"194631": docs}))


def test_eight_distinct_claims_are_clean(tmp_path: Path) -> None:
    docs = {
        f"lane_p{i}.json": {"lane": f"p{i}", "hypothesis": f"第 {i} 条可证伪的断言，说的是不同路径。"}
        for i in range(1, 9)
    }
    assert one(tmp_path, docs) == []


def test_an_empty_hypothesis_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"lane_p1.json": {"hypothesis": "   "}})
    assert "gates/194631/lane_p1.json" in finding
    assert "says nothing" in finding


def test_a_null_hypothesis_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"lane_p1.json": {"hypothesis": None}})) == 1


def test_a_list_shaped_hypothesis_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"lane_p1.json": {"hypothesis": ["一条"]}})) == 1


def test_two_lanes_stating_the_same_claim_are_flagged(tmp_path: Path) -> None:
    findings = one(tmp_path, {
        "lane_p1.json": {"hypothesis": "同一句断言。"},
        "lane_p2.json": {"hypothesis": "  同一句断言。  "},
    })
    assert len(findings) == 1
    assert "lane_p2.json" in findings[0]
    assert "lane_p1.json" in findings[0]


def test_a_record_without_the_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"lane_p1.json": {"lane": "p1"}}) == []


def test_the_same_claim_in_two_rounds_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {
        "194631": {"lane_p1.json": {"hypothesis": "同一句断言。"}},
        "195000": {"lane_p1.json": {"hypothesis": "同一句断言。"}},
    })
    assert _hypothesis_is_the_lane_s_own_claim_unbound(root) == []


def test_a_clean_record_beside_a_repeated_one_is_not_flagged(tmp_path: Path) -> None:
    findings = one(tmp_path, {
        "lane_p1.json": {"hypothesis": "第一条断言。"},
        "lane_p2.json": {"hypothesis": "第二条断言。"},
        "lane_p3.json": {"hypothesis": "第一条断言。"},
    })
    assert len(findings) == 1
    assert "lane_p3.json" in findings[0]


def test_an_unnamed_lane_directory_is_still_read(tmp_path: Path) -> None:
    root = build(tmp_path, {"194631": {"in_situ_vs_isolated.json": {"hypothesis": "一条断言。"}}})
    assert _hypothesis_is_the_lane_s_own_claim_unbound(root) == []


def test_a_document_without_a_dict_shape_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"194631": {}})
    path = root / "benchmarks" / "results" / "gates" / "194631" / "lane_p1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["不是对象"]), encoding="utf-8")
    assert _hypothesis_is_the_lane_s_own_claim_unbound(root) == []


def test_a_missing_archive_is_clean(tmp_path: Path) -> None:
    assert _hypothesis_is_the_lane_s_own_claim_unbound(tmp_path) == []


def test_the_finding_names_the_repeated_record(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {
        "lane_p1.json": {"hypothesis": "同一句。"},
        "lane_p2.json": {"hypothesis": "同一句。"},
    })
    assert finding.startswith("gates/194631/lane_p2.json: ")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _hypothesis_is_the_lane_s_own_claim_unbound(root) == []
