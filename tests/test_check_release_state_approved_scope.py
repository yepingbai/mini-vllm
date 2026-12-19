"""The files the TL approved are among the files the round records changing.

35 runs state a string list for both ``approved_scope`` and ``changed_files``
and every approved file appears among the changed ones.  The pins hold a
covered scope green, a missing file red, and the prose shapes unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _run(root, run, scope, changed, *, decision=True):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    if decision:
        (gate / "proposals_decision.json").write_text(
            json.dumps({"approved": {"id": "x"}, "approved_scope": scope}))
    if changed is not None:
        (gate / "no_gate.json").write_text(json.dumps({"changed_files": changed}))


def test_a_covered_scope_is_green(tmp_path):
    _run(tmp_path, "120000", ["a.py", "b.py"], ["a.py", "b.py", "docs/x.md"])
    assert crs._approved_scope_unbound(tmp_path) == []


def test_a_changed_file_outside_the_scope_is_allowed(tmp_path):
    # The run may record its own artifacts and the ledger row too; the rule is
    # one direction: everything approved was touched, not everything touched
    # was approved.
    _run(tmp_path, "120001", ["a.py"], ["a.py", "benchmarks/ledger/120001.json"])
    assert crs._approved_scope_unbound(tmp_path) == []


def test_a_missing_scope_file_is_red(tmp_path):
    _run(tmp_path, "120002", ["a.py", "b.py"], ["a.py"])
    problems = crs._approved_scope_unbound(tmp_path)
    assert len(problems) == 1 and "b.py" in problems[0]


def test_the_row_supplies_the_changed_files_when_the_artifact_has_none(tmp_path):
    _run(tmp_path, "120003", ["a.py"], None)
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120003.json").write_text(json.dumps({"changed_files": ["a.py"]}))
    assert crs._approved_scope_unbound(tmp_path) == []


def test_the_row_can_make_it_red_too(tmp_path):
    _run(tmp_path, "120004", ["a.py", "c.py"], None)
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120004.json").write_text(json.dumps({"changed_files": ["a.py"]}))
    assert "c.py" in crs._approved_scope_unbound(tmp_path)[0]


def test_an_empty_scope_is_not_judged(tmp_path):
    _run(tmp_path, "120005", [], ["a.py"])
    assert crs._approved_scope_unbound(tmp_path) == []


def test_a_prose_scope_is_not_judged(tmp_path):
    _run(tmp_path, "120006", "a.py and b.py", ["a.py"])
    assert crs._approved_scope_unbound(tmp_path) == []


def test_a_scope_of_non_strings_is_not_judged(tmp_path):
    _run(tmp_path, "120007", [{"file": "a.py"}], ["a.py"])
    assert crs._approved_scope_unbound(tmp_path) == []


def test_a_run_without_changed_files_anywhere_is_not_judged(tmp_path):
    _run(tmp_path, "120008", ["a.py"], None)
    assert crs._approved_scope_unbound(tmp_path) == []


def test_a_run_without_a_decision_is_not_judged(tmp_path):
    _run(tmp_path, "120009", ["a.py"], ["a.py"], decision=False)
    assert crs._approved_scope_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._approved_scope_unbound(ROOT) == []


def test_the_judged_population_states_both_lists():
    judged = 0
    for path in (ROOT / "benchmarks/results/gates").glob("*/proposals_decision.json"):
        decision = json.loads(path.read_text())
        scope = decision.get("approved_scope")
        if not isinstance(scope, list) or not scope:
            continue
        if not all(isinstance(item, str) for item in scope):
            continue
        if (path.parent / "no_gate.json").exists() or (path.parent / "gate.json").exists():
            judged += 1
    assert judged >= 30


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_scope" in source
