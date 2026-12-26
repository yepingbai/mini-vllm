"""The accuracy block must name the clone the timed rounds ran in."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _the_accuracy_beside_a_gate_names_the_repo_it_timed_unbound,
)


_MISSING: object = object()


def build(
    tmp_path: Path,
    accuracy: object,
    candidate: object = _MISSING,
    name: str = "154813",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"run_id": name}
    if accuracy is not _MISSING:
        doc["accuracy"] = accuracy
    if candidate is not _MISSING:
        doc["candidate"] = candidate
    (base / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, accuracy: object, candidate: object = _MISSING) -> list[str]:
    return _the_accuracy_beside_a_gate_names_the_repo_it_timed_unbound(
        build(tmp_path, accuracy, candidate)
    )


def candidate(repo: object = "/data/home/lucasbai/code/mini-vllm") -> dict[str, object]:
    return {"sha": "a" * 40, "branch": "bench-dev-improved-154813-agent1", "repo": repo}


def accuracy(repo: object = "/data/home/lucasbai/code/mini-vllm") -> dict[str, object]:
    return {"kind": "accuracy", "repo": repo, "exact": 12, "total": 12}


def test_a_block_scored_in_the_timed_clone_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy(), candidate()) == []


def test_a_block_scored_in_the_timed_clone_under_another_name_is_clean(
    tmp_path: Path,
) -> None:
    assert one(
        tmp_path,
        accuracy("/data/home/lucasbai/code/mini-vllm"),
        candidate("/data/home/lucasbai/code/mini-vllm"),
    ) == []


def test_a_block_scored_in_another_clone_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(
        tmp_path,
        accuracy("/tmp/mini-vllm-baseline-j3eerajl/repo"),
        candidate(),
    )
    assert "was scored in '/tmp/mini-vllm-baseline-j3eerajl/repo'" in finding
    assert "were timed in '/data/home/lucasbai/code/mini-vllm'" in finding


def test_the_finding_names_the_round_file(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, accuracy("/elsewhere"), candidate())
    assert finding.startswith("gates/154813/comparison.json:")


def test_a_gate_without_an_accuracy_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING, candidate()) == []


def test_a_gate_without_a_candidate_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy("/elsewhere")) == []


def test_a_non_object_accuracy_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, ["accuracy"], candidate()) == []


def test_a_non_object_candidate_block_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy("/elsewhere"), ["candidate"]) == []


def test_an_absent_accuracy_repo_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"kind": "accuracy"}, candidate()) == []


def test_an_absent_candidate_repo_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy("/elsewhere"), {"sha": "a" * 40}) == []


def test_a_null_accuracy_repo_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy(None), candidate()) == []


def test_a_null_candidate_repo_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy("/elsewhere"), candidate(None)) == []


def test_an_empty_accuracy_repo_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy("   "), candidate()) == []


def test_the_two_sides_are_compared_as_written(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, accuracy("/data//x/"), candidate("/data/x"))
    assert "'/data//x/'" in finding


def test_a_trailing_space_on_either_side_is_ignored(tmp_path: Path) -> None:
    assert one(tmp_path, accuracy(" /data/x "), candidate("/data/x")) == []
