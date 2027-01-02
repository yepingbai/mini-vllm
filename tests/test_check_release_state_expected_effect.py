"""A proposal's expected_effect must be what it predicts, once."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _expected_effect_is_its_own_statement_unbound


def build(tmp_path: Path, proposals: object, run_id: str = "232038") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"proposals": proposals}), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, proposals: object) -> list[str]:
    return _expected_effect_is_its_own_statement_unbound(build(tmp_path, proposals))


def test_a_stated_effect_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "232038-p1", "title": "某条断言", "expected_effect": "省掉 3 次 dispatch，步时降 4%"}]) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "232038-p1", "title": "只写了标题"}]) == []


def test_a_mapping_effect_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "232038-p1", "expected_effect": {"tokens": "unchanged"}}]) == []


def test_a_numeric_effect_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "232038-p1", "expected_effect": 1.02}]) == []


def test_an_empty_effect_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "232038-p1", "expected_effect": "   "}])
    assert "says nothing" in finding


def test_a_padded_effect_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "232038-p1", "expected_effect": " 省掉 3 次 dispatch"}])
    assert "whitespace to trim" in finding


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "232038-p1", "expected_effect": "省掉 3 次 dispatch "}])) == 1


def test_a_wrapping_effect_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "232038-p1", "expected_effect": "省掉 3 次 dispatch\n第二行"}])
    assert "second line" in finding


def test_an_effect_that_restates_the_title_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "232038-p1", "title": "同一句", "expected_effect": "同一句"}])
    assert "own title" in finding


def test_an_effect_that_restates_the_why_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "232038-p1", "why": "同一句理由", "expected_effect": "同一句理由"}])
    assert "own why" in finding


def test_an_effect_that_restates_the_risk_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "232038-p1", "risk": "同一句风险", "expected_effect": "同一句风险"}])
    assert "own risk" in finding


def test_a_document_without_a_dict_shape_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "232038" / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([]), encoding="utf-8")
    assert _expected_effect_is_its_own_statement_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _expected_effect_is_its_own_statement_unbound(root) == []
