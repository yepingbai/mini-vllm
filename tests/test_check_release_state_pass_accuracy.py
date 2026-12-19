"""A gate that says it passed must report every case exact.

Exactly 2 artifacts declare a pass and both report ``exact`` 12 of ``total`` 12
(082254, 091641); the other 1245 reject and are not judged.  The pins hold a
pass beside a full block green, a pass beside a missed case red, and a
rejection beside any block unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, accuracy, *, name="gate.json", **fields):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps({"accuracy": accuracy, **fields}))


def test_a_pass_beside_a_full_block_is_green(tmp_path):
    _artifact(tmp_path, "120000", {"exact": 12, "total": 12}, passed=True)
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_pass_beside_a_missed_case_is_red(tmp_path):
    _artifact(tmp_path, "120001", {"exact": 11, "total": 12}, passed=True)
    problems = crs._artifact_pass_accuracy_unbound(tmp_path)
    assert len(problems) == 1 and "11 of 12" in problems[0]


def test_a_pass_beside_zero_exact_is_red(tmp_path):
    _artifact(tmp_path, "120002", {"exact": 0, "total": 12}, passed=True)
    assert len(crs._artifact_pass_accuracy_unbound(tmp_path)) == 1


def test_a_rejection_beside_a_missed_case_is_not_judged(tmp_path):
    _artifact(tmp_path, "120003", {"exact": 11, "total": 12}, passed=False)
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_missing_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "120004", {"exact": 11, "total": 12})
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_missing_block_is_not_judged(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120005"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(json.dumps({"passed": True}))
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_prose_block_is_not_judged(tmp_path):
    _artifact(tmp_path, "120006", "12/12", passed=True)
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_missing_total_is_not_judged(tmp_path):
    _artifact(tmp_path, "120007", {"exact": 11}, passed=True)
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_boolean_count_is_not_judged(tmp_path):
    _artifact(tmp_path, "120008", {"exact": True, "total": 12}, passed=True)
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_a_non_boolean_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "120009", {"exact": 1, "total": 12}, passed="yes")
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []


def test_no_gate_artifacts_are_judged_like_gate(tmp_path):
    _artifact(tmp_path, "120010", {"exact": 5, "total": 12}, name="no_gate.json", passed=True)
    assert len(crs._artifact_pass_accuracy_unbound(tmp_path)) == 1


def test_the_real_archive_is_green():
    assert crs._artifact_pass_accuracy_unbound(ROOT) == []


def test_the_two_passing_artifacts_report_every_case():
    seen = []
    for name in ("gate.json", "no_gate.json"):
        for path in (ROOT / "benchmarks/results/gates").glob(f"*/{name}"):
            record = json.loads(path.read_text())
            if record.get("passed") is True and isinstance(record.get("accuracy"), dict):
                seen.append((path.parent.name, record["accuracy"].get("exact"),
                             record["accuracy"].get("total")))
    assert len(seen) >= 2
    assert all(exact == total for _, exact, total in seen)


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_pass_accuracy" in source
