"""A record's runbook_heading must name the section it wrote, once."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _runbook_heading_names_its_own_section_unbound,
)


def build(tmp_path: Path, heading: object, run_id: str = "215215") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"run_id": run_id}
    if heading is not _MISSING:
        payload["runbook_heading"] = heading
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, heading: object) -> list[str]:
    return _runbook_heading_names_its_own_section_unbound(build(tmp_path, heading))


def test_a_stated_heading_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "8.305 一次只改一个变量，标题本身也得说清是哪一段") == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_heading_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "")
    assert "says nothing" in finding


def test_a_whitespace_only_heading_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, "   ")) == 1


def test_a_padded_heading_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, " 8.305 标题")
    assert "whitespace to trim" in finding


def test_a_trailing_space_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, "8.305 标题 ")) == 1


def test_a_wrapping_heading_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "8.305 标题\n第二行")
    assert "second line" in finding


def test_a_non_string_heading_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, 8.305)
    assert "not text" in finding


def test_a_null_heading_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, None)) == 1


def test_two_rounds_with_one_heading_are_flagged(tmp_path: Path) -> None:
    build(tmp_path, "8.305 同一段", run_id="215215")
    findings = _runbook_heading_names_its_own_section_unbound(tmp_path)
    build(tmp_path, "8.305 同一段", run_id="215216")
    findings = _runbook_heading_names_its_own_section_unbound(tmp_path)
    (finding,) = findings
    assert "already written by gates/215215/no_gate.json" in finding


def test_the_first_of_two_rounds_is_not_flagged(tmp_path: Path) -> None:
    build(tmp_path, "8.305 同一段", run_id="215215")
    assert _runbook_heading_names_its_own_section_unbound(tmp_path) == []


def test_a_document_without_a_dict_shape_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "215215" / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([]), encoding="utf-8")
    assert _runbook_heading_names_its_own_section_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _runbook_heading_names_its_own_section_unbound(root) == []
