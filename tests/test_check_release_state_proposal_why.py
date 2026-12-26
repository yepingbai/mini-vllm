"""A proposal's why must be a sentence of its own, not its title again."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _proposal_why_is_its_own_sentence_unbound,
)


def build(tmp_path: Path, runs: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in runs.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, proposals: object) -> list[str]:
    return _proposal_why_is_its_own_sentence_unbound(
        build(tmp_path, {"190209/proposals.json": {"proposals": proposals}})
    )


def test_a_reason_of_its_own_is_clean(tmp_path: Path) -> None:
    doc = {"proposals": [
        {"id": "190209-p1", "title": "pytest 的 command 要真的在跑 pytest", "why": "一份写着 not run 的报告会让整轮套件计数无处可查。"},
        {"id": "190209-p2", "title": "passed 不低于自己的 baseline", "why": "计数回落而不留一句解释，读者分不清是删了用例还是漏了用例。"},
    ]}
    assert one(tmp_path, doc["proposals"]) == []


def test_a_title_copied_into_the_reason_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [
        {"id": "190209-p1", "title": "pytest 的 command 要真的在跑 pytest",
         "why": "pytest 的 command 要真的在跑 pytest"},
    ])
    assert "190209-p1" in finding
    assert "title as the reason" in finding


def test_a_title_that_only_shares_whitespace_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"title": "同一条", "why": "  同一条  "}])) == 1


def test_a_different_reason_with_the_same_length_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [{"title": "abcdef", "why": "ghijkl"}]) == []


def test_two_lanes_stating_the_same_reason_are_flagged(tmp_path: Path) -> None:
    findings = one(tmp_path, [
        {"id": "190209-p1", "why": "模板里就这一句。"},
        {"id": "190209-p2", "why": "模板里就这一句。"},
    ])
    assert len(findings) == 1
    assert "190209-p2" in findings[0]
    assert "190209-p1" in findings[0]


def test_the_same_reason_in_two_rounds_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {
        "190209/proposals.json": {"proposals": [{"id": "190209-p1", "why": "同一句。"}]},
        "192438/proposals.json": {"proposals": [{"id": "192438-p1", "why": "同一句。"}]},
    })
    assert _proposal_why_is_its_own_sentence_unbound(root) == []


def test_an_empty_reason_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "190209-p1", "why": "   "}])) == 1


def test_a_null_reason_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "190209-p1", "why": None}])) == 1


def test_a_list_shaped_reason_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "190209-p1", "why": ["一条"]}])) == 1


def test_a_proposal_without_a_reason_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "190209-p1", "title": "只写了标题"}]) == []


def test_a_document_without_a_list_of_proposals_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"190209/proposals.json": {"proposals": 3}})
    assert _proposal_why_is_its_own_sentence_unbound(root) == []


def test_the_finding_names_the_record(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "190209-p1", "why": ""}])
    assert finding.startswith("gates/190209/proposals.json: ")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _proposal_why_is_its_own_sentence_unbound(root) == []
