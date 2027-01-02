"""A round's defect_provenance must say where the defect came from."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    DEFECT_PROVENANCE_GRANDFATHERED,
    _defect_provenance_says_where_it_came_from_unbound,
)


def build(tmp_path: Path, provenance: object, run_id: str = "024903") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if provenance is not _MISSING:
        payload["defect_provenance"] = provenance
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, provenance: object, run_id: str = "024903") -> list[str]:
    return _defect_provenance_says_where_it_came_from_unbound(build(tmp_path, provenance, run_id))


def test_a_stated_chain_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "src 里先写 lease，再在 release 时把它删掉") == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "   ")
    assert "says nothing" in finding


def test_a_padded_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [" 先写 lease 再删"])
    assert "whitespace to trim" in finding


def test_a_wrapping_statement_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["第一行\n第二行"])
    assert "second line" in finding


def test_a_named_statement_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"bite": "锁文件里 lease 的字面量与释放路径不一致"}) == []


def test_an_empty_name_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"  ": "锁文件里 lease 不一致"})
    assert "name that says nothing" in finding


def test_a_structure_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"chain": {"a": 1}}) == []


def test_an_empty_mapping_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {}) == []


def test_an_empty_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, []) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "024903" / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _defect_provenance_says_where_it_came_from_unbound(tmp_path) == []


def test_the_grandfathered_rounds_are_not_judged(tmp_path: Path) -> None:
    assert {"001801", "003052", "010934", "013815", "022954", "101450"} == DEFECT_PROVENANCE_GRANDFATHERED
    assert one(tmp_path, " 裁白", run_id="003052") == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _defect_provenance_says_where_it_came_from_unbound(root) == []
