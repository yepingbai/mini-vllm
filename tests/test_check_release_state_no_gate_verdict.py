"""A round that ran no gate cannot declare that something passed.

1297 ``no_gate`` artifacts, none carries ``passed: true``; the only two ``true``
verdicts in the archive sit in ``gate.json`` files.  The pins hold ``false`` and
absence green and a pass claim red, and leave gate artifacts to their own arms.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _write(root, run, name, body):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(body))


def test_false_is_green(tmp_path):
    _write(tmp_path, "120000", "no_gate.json", {"kind": "no_gate", "passed": False})
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_missing_field_is_not_judged(tmp_path):
    _write(tmp_path, "120001", "no_gate.json", {"kind": "no_gate"})
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_null_field_is_not_judged(tmp_path):
    _write(tmp_path, "120002", "no_gate.json", {"passed": None})
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_string_field_is_not_judged(tmp_path):
    _write(tmp_path, "120003", "no_gate.json", {"passed": "true"})
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_pass_claim_is_red(tmp_path):
    _write(tmp_path, "120004", "no_gate.json", {"passed": True})
    bad = crs._no_gate_verdict_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("120004:")


def test_the_text_says_the_round_ran_no_gate(tmp_path):
    _write(tmp_path, "120005", "no_gate.json", {"passed": True})
    text = crs._no_gate_verdict_unbound(tmp_path)[0]
    assert "no_gate.json" in text and "ran no gate" in text


def test_a_gate_artifact_verdict_is_not_judged_here(tmp_path):
    _write(tmp_path, "120006", "gate.json", {"passed": True})
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_gate_artifact_beside_a_clean_no_gate_is_green(tmp_path):
    _write(tmp_path, "120007", "no_gate.json", {"passed": False})
    _write(tmp_path, "120007", "gate.json", {"passed": True})
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_bare_list_body_is_not_judged(tmp_path):
    _write(tmp_path, "120008", "no_gate.json", [1, 2, 3])
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_a_missing_gates_tree_is_green(tmp_path):
    assert crs._no_gate_verdict_unbound(tmp_path) == []


def test_every_offending_run_is_reported(tmp_path):
    _write(tmp_path, "120009", "no_gate.json", {"passed": True})
    _write(tmp_path, "120010", "no_gate.json", {"passed": True})
    assert len(crs._no_gate_verdict_unbound(tmp_path)) == 2


def test_the_real_archive_is_green():
    assert crs._no_gate_verdict_unbound(ROOT) == []


def test_the_archive_population_is_the_measured_one():
    artifacts = list((ROOT / "benchmarks/results/gates").glob("*/no_gate.json"))
    assert len(artifacts) >= 1297
    assert not [p for p in artifacts if json.loads(p.read_text()).get("passed") is True]


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_no_gate_verdict" in source
