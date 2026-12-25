"""A no-gate receipt that lists authored files must state the rule behind the list."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _the_authored_file_list_states_its_own_rule_unbound


def build(tmp_path: Path, record: object, run_id: str = "034928") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(record, dict):
        payload: object = {"cycle": run_id, **record}
    else:
        payload = record
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


_MISSING: object = object()


def receipt(authored: object = _MISSING, rule: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"cycle": "034928"}
    if authored is not _MISSING:
        payload["authored_files"] = authored
    if rule is not _MISSING:
        payload["changed_files_rule"] = rule
    return payload


def one(tmp_path: Path, record: object, run_id: str = "034928") -> list[str]:
    return _the_authored_file_list_states_its_own_rule_unbound(build(tmp_path, record, run_id))


def test_a_stated_rule_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, receipt(["scripts/a.py"], "changed_files = authored ∪ regenerated")) == []


def test_a_structured_rule_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, receipt(["scripts/a.py"], {"command": "git diff --name-only", "kept": 2})) == []


def test_a_rule_without_a_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt(_MISSING, "changed_files = authored ∪ regenerated")) == []


def test_an_empty_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt([], _MISSING)) == []


def test_a_missing_authored_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt(_MISSING, _MISSING)) == []


def test_a_missing_rule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, receipt(["scripts/a.py", "scripts/b.py"]))
    assert "2 authored paths" in finding


def test_an_empty_rule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, receipt(["scripts/a.py"], ""))
    assert "what rule built the list" in finding


def test_a_padded_rule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, receipt(["scripts/a.py"], "   "))
    assert "what rule built the list" in finding


def test_an_empty_mapping_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, receipt(["scripts/a.py"], {}))
    assert "what rule built the list" in finding


def test_an_empty_list_rule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, receipt(["scripts/a.py"], []))
    assert "what rule built the list" in finding


def test_a_null_rule_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, receipt(["scripts/a.py"], None))
    assert "what rule built the list" in finding


def test_a_prose_authored_field_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, receipt("scripts/a.py", _MISSING)) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["not", "a", "dict"]) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _the_authored_file_list_states_its_own_rule_unbound(root) == []
