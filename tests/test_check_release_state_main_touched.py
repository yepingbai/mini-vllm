"""Nothing in the archive may record that ``main`` was touched.

1155 artifacts and 1388 rows state ``false``, 173 artifacts and 17 rows state
nothing, and none states ``true``.  The pins hold false and absent green and a
true claim red in either file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, value, *, name="no_gate.json"):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps({"main_touched": value}))


def _row(root, run, value):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"main_touched": value}))


def test_false_in_both_files_is_green(tmp_path):
    _artifact(tmp_path, "120000", False)
    _row(tmp_path, "120000", False)
    assert crs._main_touched_unbound(tmp_path) == []


def test_a_missing_field_is_not_judged(tmp_path):
    _artifact(tmp_path, "120001", None)
    _row(tmp_path, "120001", None)
    assert crs._main_touched_unbound(tmp_path) == []


def test_the_field_absent_entirely_is_not_judged(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120002"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(json.dumps({"kind": "gate"}))
    assert crs._main_touched_unbound(tmp_path) == []


def test_an_artifact_claiming_true_is_red(tmp_path):
    _artifact(tmp_path, "120003", True)
    problems = crs._main_touched_unbound(tmp_path)
    assert len(problems) == 1 and "120003" in problems[0]


def test_a_row_claiming_true_is_red(tmp_path):
    _row(tmp_path, "120004", True)
    problems = crs._main_touched_unbound(tmp_path)
    assert len(problems) == 1 and "ledger row" in problems[0]


def test_both_claiming_true_is_two_problems(tmp_path):
    _artifact(tmp_path, "120005", True)
    _row(tmp_path, "120005", True)
    assert len(crs._main_touched_unbound(tmp_path)) == 2


def test_gate_json_is_judged_like_no_gate(tmp_path):
    _artifact(tmp_path, "120006", True, name="gate.json")
    assert len(crs._main_touched_unbound(tmp_path)) == 1


def test_a_string_spelling_is_not_judged_as_true(tmp_path):
    # Only the boolean true is a claim; "false" as text is a spelling the
    # archive does not use and this arm does not read as a claim.
    _artifact(tmp_path, "120007", "false")
    assert crs._main_touched_unbound(tmp_path) == []


def test_a_non_boolean_true_like_value_is_not_judged(tmp_path):
    _row(tmp_path, "120008", 1)
    assert crs._main_touched_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._main_touched_unbound(ROOT) == []


def test_the_archive_never_records_a_touch():
    claimed = 0
    for name in ("no_gate.json", "gate.json"):
        for path in (ROOT / "benchmarks/results/gates").glob(f"*/{name}"):
            if json.loads(path.read_text()).get("main_touched") is True:
                claimed += 1
    for path in (ROOT / "benchmarks/ledger").glob("*.json"):
        if json.loads(path.read_text()).get("main_touched") is True:
            claimed += 1
    assert claimed == 0


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_main_touched" in source
