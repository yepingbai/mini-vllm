"""An approval's note must say why this one variable was taken."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _approval_note_says_why_this_one_unbound


def build(tmp_path: Path, approval: object, run_id: str = "012447") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "proposals_decision.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if approval is not _MISSING:
        payload["approved"] = approval
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, approval: object) -> list[str]:
    return _approval_note_says_why_this_one_unbound(build(tmp_path, approval))


def test_a_stated_reason_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "012447-p5", "title": "某一件事", "note": "只批 p5：其余四条都是同轮回声"}) == []


def test_a_missing_approval_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_approval_without_a_note_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "012447-p5", "title": "某一件事"}) == []


def test_an_empty_note_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "x", "title": "某一件事", "note": "  "})
    assert "without saying why" in finding


def test_a_padded_note_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "x", "title": "某一件事", "note": " 只批 p5"})
    assert "whitespace to trim" in finding


def test_a_wrapping_note_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "x", "title": "某一件事", "note": "只批 p5\n其余否掉"})
    assert "second line" in finding


def test_a_title_copied_back_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "x", "title": "某一件事", "note": "某一件事"})
    assert "copying its title" in finding


def test_a_title_with_whitespace_does_not_hide_a_copy(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "x", "title": " 某一件事 ", "note": "某一件事"})
    assert "copying its title" in finding


def test_a_structured_note_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "x", "title": "某一件事", "note": {"why": "结构"}}) == []


def test_an_approval_field_at_the_top_level_is_read(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "012447" / "proposals_decision.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"approval": {"id": "x", "note": " 裁白"}}), encoding="utf-8")
    assert len(_approval_note_says_why_this_one_unbound(tmp_path)) == 1


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "012447" / "proposals_decision.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _approval_note_says_why_this_one_unbound(tmp_path) == []


def test_a_note_beside_an_empty_title_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "x", "title": "", "note": "只批 p5"}) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _approval_note_says_why_this_one_unbound(root) == []
