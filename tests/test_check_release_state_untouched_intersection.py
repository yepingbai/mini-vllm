"""A timed-path proof must not contradict the intersection it names."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_proof_that_says_untouched_names_nothing_on_the_path_unbound


def build(tmp_path: Path, record: object, run_id: str = "052530") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "timed_path_proof.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(record, dict):
        payload: object = {"cycle": run_id, **record}
    else:
        payload = record
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


_MISSING: object = object()


def proof(untouched: object = _MISSING, intersection: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"cycle": "052530"}
    if untouched is not _MISSING:
        payload["timed_path_untouched"] = untouched
    if intersection is not _MISSING:
        payload["timed_path_intersection"] = intersection
    return payload


def one(tmp_path: Path, record: object, run_id: str = "052530") -> list[str]:
    return _a_proof_that_says_untouched_names_nothing_on_the_path_unbound(build(tmp_path, record, run_id))


def test_untouched_over_an_empty_intersection_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, proof(True, [])) == []


def test_touched_over_a_named_file_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, proof(False, ["mini_vllm/layers/linear.py"])) == []


def test_untouched_over_a_named_file_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, proof(True, ["mini_vllm/layers/linear.py"]))
    assert "naming 1 file(s)" in finding


def test_touched_over_an_empty_intersection_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, proof(False, []))
    assert "without naming a file" in finding


def test_a_claim_without_a_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof(True, _MISSING)) == []


def test_a_list_without_a_claim_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof(_MISSING, ["mini_vllm/layers/sampler.py"])) == []


def test_neither_field_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof(_MISSING, _MISSING)) == []


def test_a_prose_claim_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof("yes", ["mini_vllm/layers/linear.py"])) == []


def test_a_null_claim_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof(None, ["mini_vllm/layers/linear.py"])) == []


def test_a_prose_intersection_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof(True, "mini_vllm/layers/linear.py")) == []


def test_a_null_intersection_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, proof(True, None)) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["not", "a", "dict"]) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _a_proof_that_says_untouched_names_nothing_on_the_path_unbound(root) == []
