"""The harness a proof pins is the harness the tree holds."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proof_pins_the_harness_the_tree_holds_unbound as arm,
)

HARNESS = b"# frozen timing harness\n"


def digest(data: bytes = HARNESS) -> str:
    return hashlib.sha256(data).hexdigest()


def build(
    tmp_path: Path,
    proof: dict[str, object] | None = None,
    run_id: str = "072323",
    raw: str | None = None,
    harness: bytes | None = HARNESS,
) -> Path:
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    if harness is not None:
        (tmp_path / "benchmarks" / "bench_gate.py").write_bytes(harness)
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "timed_path_proof.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if proof is None:
        proof = {"bench_gate_sha256": digest()}
    (base / "timed_path_proof.json").write_text(json.dumps(proof), encoding="utf-8")
    return tmp_path


def test_the_pin_of_the_tree_harness_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_proof_that_pins_nothing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"note": "release-safety round"})
    assert arm(tmp_path) == []


def test_a_pin_that_is_not_text_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, proof={"bench_gate_sha256": 12345})
    assert arm(tmp_path) == []


def test_a_pin_of_another_harness_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, proof={"bench_gate_sha256": digest(b"# another harness\n")})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "timed_path_proof.json" in report[0]


def test_the_message_names_the_run(tmp_path: Path) -> None:
    build(tmp_path, proof={"bench_gate_sha256": digest(b"# another harness\n")})
    assert "gates/072323/" in arm(tmp_path)[0]


def test_the_message_carries_both_short_digests(tmp_path: Path) -> None:
    build(tmp_path, proof={"bench_gate_sha256": digest(b"# another harness\n")})
    message = arm(tmp_path)[0]
    assert digest(b"# another harness\n")[:12] in message
    assert digest()[:12] in message


def test_a_pin_that_differs_in_case_only_is_clean(tmp_path: Path) -> None:
    build(tmp_path, proof={"bench_gate_sha256": digest().upper()})
    assert arm(tmp_path) == []


def test_a_pin_wrapped_in_spaces_is_clean(tmp_path: Path) -> None:
    build(tmp_path, proof={"bench_gate_sha256": "  " + digest() + "\n"})
    assert arm(tmp_path) == []


def test_a_changed_harness_makes_the_old_pin_stale(tmp_path: Path) -> None:
    build(tmp_path, harness=b"# harness with one more line\n")
    assert len(arm(tmp_path)) == 1


def test_a_tree_with_no_harness_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, harness=None)
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_corrupt_proof_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    build(tmp_path, proof={"bench_gate_sha256": digest(b"# other\n")}, run_id="072323-r2")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/072323-r2/" in report[0]


def test_one_bad_pin_beside_a_good_one_is_one_finding(tmp_path: Path) -> None:
    build(tmp_path)
    build(tmp_path, proof={"bench_gate_sha256": digest(b"# other\n")}, run_id="072323-r2")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/072323-r2/" in report[0]


def test_two_good_pins_are_clean(tmp_path: Path) -> None:
    build(tmp_path)
    build(tmp_path, proof={"bench_gate_sha256": digest()}, run_id="072323-r2")
    assert arm(tmp_path) == []


def test_a_proof_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []
