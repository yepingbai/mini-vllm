"""A proposal's risk must be the risk it states, not the claim again."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _risk_is_its_own_statement_unbound


def build(tmp_path: Path, proposals: object, run_id: str = "222140") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"proposals": proposals}), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, proposals: object) -> list[str]:
    return _risk_is_its_own_statement_unbound(build(tmp_path, proposals))


def test_a_stated_risk_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "222140-p1", "title": "某条断言", "risk": "老记录口径不统一，可能又多出例外"}]) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "222140-p1", "title": "只写了标题"}]) == []


def test_an_empty_risk_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "risk": "   "}])
    assert "says nothing" in finding


def test_a_padded_risk_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "risk": " 老记录有例外"}])
    assert "whitespace to trim" in finding


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "222140-p1", "risk": "老记录有例外 "}])) == 1


def test_a_wrapping_risk_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "risk": "老记录有例外\n第二行"}])
    assert "second line" in finding


def test_a_non_string_risk_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "risk": 7}])
    assert "not text" in finding


def test_a_null_risk_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "222140-p1", "risk": None}])) == 1


def test_a_risk_that_restates_the_title_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "title": "同一句", "risk": "同一句"}])
    assert "own title" in finding


def test_a_risk_that_restates_the_why_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "why": "同一句理由", "risk": "同一句理由"}])
    assert "own why" in finding


def test_a_risk_that_restates_the_hypothesis_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "222140-p1", "hypothesis": "同一句断言", "risk": "同一句断言"}])
    assert "own hypothesis" in finding


def test_an_unrelated_risk_is_not_a_restatement(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "222140-p1", "title": "小声明的标题", "why": "小声明的理由", "risk": "老记录里有两份写着 none"}]) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _risk_is_its_own_statement_unbound(root) == []
