"""A pytest record's scope must cite the files it says it ran."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _scope_sentence_cites_files_the_tree_holds_unbound


def build(tmp_path: Path, scope: object, files: object = 1, run_id: str = "225209") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id, "files": files}
    if scope is not _MISSING:
        payload["scope"] = scope
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def cited(tmp_path: Path, scope: object) -> list[str]:
    module = tmp_path / "tests" / "test_known_module.py"
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text("", encoding="utf-8")
    return _scope_sentence_cites_files_the_tree_holds_unbound(build(tmp_path, scope))


def test_a_cited_module_is_clean(tmp_path: Path) -> None:
    assert cited(tmp_path, "the 1 files the previous round ran plus tests/test_known_module.py") == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert _scope_sentence_cites_files_the_tree_holds_unbound(build(tmp_path, _MISSING)) == []


def test_an_empty_scope_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, "   ")
    assert "says nothing" in finding


def test_a_padded_scope_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, " tests/test_known_module.py")
    assert "whitespace to trim" in finding


def test_a_wrapping_scope_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, "tests/test_known_module.py\n第二行")
    assert "second line" in finding


def test_a_non_string_scope_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, 7)
    assert "not text" in finding


def test_a_null_scope_is_flagged(tmp_path: Path) -> None:
    assert len(cited(tmp_path, None)) == 1


def test_a_scope_naming_no_module_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, "the 421 files the previous round ran")
    assert "names no test module" in finding


def test_a_scope_citing_a_missing_module_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, "plus tests/test_nowhere.py")
    assert "does not hold" in finding


def test_a_scope_naming_a_directory_is_flagged(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, "plus tests/")
    assert "names no test module" in finding


def test_two_cited_modules_are_both_checked(tmp_path: Path) -> None:
    (finding,) = cited(tmp_path, "tests/test_known_module.py and tests/test_absent.py")
    assert "test_absent.py" in finding


def test_a_document_without_a_dict_shape_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "225209" / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([]), encoding="utf-8")
    assert _scope_sentence_cites_files_the_tree_holds_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _scope_sentence_cites_files_the_tree_holds_unbound(root) == []
