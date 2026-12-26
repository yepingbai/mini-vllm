"""A record's deferred_findings must name what it set aside, once."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _deferred_findings_name_what_the_round_deferred_unbound


def build(tmp_path: Path, findings: object, run_id: str = "234822") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if findings is not _MISSING:
        payload["deferred_findings"] = findings
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, findings: object) -> list[str]:
    return _deferred_findings_name_what_the_round_deferred_unbound(build(tmp_path, findings))


def test_a_stated_finding_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, ["同一轮否掉的收据回声：filed 顺序不一致"]) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_finding_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["  "])
    assert "says nothing" in finding


def test_a_padded_finding_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [" 一条要留到下一轮的事"])
    assert "whitespace to trim" in finding


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, ["一条要留到下一轮的事 "])) == 1


def test_a_wrapping_finding_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["一条要留到下一轮的事\n第二行"])
    assert "second line" in finding


def test_a_repeated_finding_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["同一件事", "同一件事"])
    assert "twice" in finding


def test_whitespace_does_not_hide_a_repeat(tmp_path: Path) -> None:
    findings = one(tmp_path, [" 事", "事 "])
    assert len(findings) == 2


def test_a_structured_entry_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "x", "why": "结构不收这句判"}] ) == []


def test_a_structure_beside_a_string_is_read(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "x"}, "  "])
    assert "says nothing" in finding


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "234822" / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _deferred_findings_name_what_the_round_deferred_unbound(tmp_path) == []


def test_a_non_list_value_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, "不是列表") == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _deferred_findings_name_what_the_round_deferred_unbound(root) == []
