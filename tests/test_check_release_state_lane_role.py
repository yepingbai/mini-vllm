"""A lane file must say which lane it speaks for."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _each_lane_file_states_its_own_role_unbound


def build(tmp_path: Path, role: object, run_id: str = "043901") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "lane_p3.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if role is not _MISSING:
        payload["role"] = role
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, role: object, run_id: str = "043901") -> list[str]:
    return _each_lane_file_states_its_own_role_unbound(build(tmp_path, role, run_id))


def test_a_named_role_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "linear/prefill/operator-fusion") == []


def test_a_prose_role_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, "linear-compute") == []


def test_a_missing_role_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_an_empty_role_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "")
    assert "says nothing" in finding


def test_a_padded_role_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, " linear ")
    assert "whitespace to trim" in finding


def test_a_wrapping_role_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "linear\nprefill")
    assert "second line" in finding


def test_a_role_of_spaces_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, "   ")
    assert "says nothing" in finding


def test_a_numeric_role_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, 3)
    assert "not text" in finding


def test_a_null_role_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, None)
    assert "not text" in finding


def test_a_list_role_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, ["linear", "prefill"])
    assert "not text" in finding


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "043901" / "lane_p3.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _each_lane_file_states_its_own_role_unbound(tmp_path) == []


def test_a_receipt_without_a_role_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "043901" / "no_gate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cycle": "043901", "decision": "rejected"}), encoding="utf-8")
    assert _each_lane_file_states_its_own_role_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _each_lane_file_states_its_own_role_unbound(root) == []
