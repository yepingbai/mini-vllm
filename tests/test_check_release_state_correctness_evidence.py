"""A record's correctness_evidence must say what actually bit."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    CORRECTNESS_EVIDENCE_GRANDFATHERED,
    _correctness_evidence_says_what_bit_unbound,
)


def build(tmp_path: Path, evidence: object, run_id: str = "004631") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if evidence is not _MISSING:
        payload["correctness_evidence"] = evidence
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, evidence: object, run_id: str = "004631") -> list[str]:
    return _correctness_evidence_says_what_bit_unbound(build(tmp_path, evidence, run_id))


def test_a_stated_observation_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "tests/test_kv_budget_charges_mirror.py: 2 failed on base bytes") == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "   ")
    assert "says nothing" in finding


def test_a_padded_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, " 测试在基线字节上先红")
    assert "whitespace to trim" in finding


def test_a_wrapping_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["第一行\n第二行"])
    assert "second line" in finding


def test_a_repeated_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["同一条观测", "同一条观测"])
    assert "twice" in finding


def test_a_padded_repeat_reports_the_trim(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["观测", " 观测"])
    assert "whitespace to trim" in finding


def test_a_named_statement_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"bite": "tests/test_x.py 在基线字节上 1 failed"}) == []


def test_an_empty_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"  ": "tests/test_x.py 1 failed"})
    assert "name that says nothing" in finding


def test_a_structure_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"mutation_matrix": {"a": 1}}) == []


def test_an_empty_mapping_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {}) == []


def test_the_grandfathered_round_is_not_judged(tmp_path: Path) -> None:
    assert "124249" in CORRECTNESS_EVIDENCE_GRANDFATHERED
    assert one(tmp_path, ["not applicable", "not applicable"], run_id="124249") == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _correctness_evidence_says_what_bit_unbound(root) == []
