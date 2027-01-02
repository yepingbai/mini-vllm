"""A round's own records must name the round they live in.

Each round writes proposals, a decision, a gate artifact and a suite artifact into
one directory, and each stamps the run id it was made for.  Every arm read fields
inside a record; nothing compared the stamp to the directory.

Measured: 929 records state a run id, all 929 state their own directory's.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

NAMES = ("proposals.json", "proposals_decision.json", "no_gate.json", "gate.json", "pytest.json")


def _record(root, run, name, stated):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    body = {} if stated is None else {"run_id": stated}
    (folder / name).write_text(json.dumps(body))


def test_every_record_naming_its_own_round_is_green(tmp_path):
    for name in NAMES:
        _record(tmp_path, "210000", name, "210000")
    assert crs._record_run_name_unbound(tmp_path) == []


def test_a_proposal_file_naming_another_round_is_red(tmp_path):
    _record(tmp_path, "210001", "proposals.json", "210099")
    bad = crs._record_run_name_unbound(tmp_path)
    assert len(bad) == 1 and "210099" in bad[0]


def test_a_decision_naming_another_round_is_red(tmp_path):
    _record(tmp_path, "210002", "proposals_decision.json", "200002")
    assert len(crs._record_run_name_unbound(tmp_path)) == 1


def test_a_gate_artifact_naming_another_round_is_red(tmp_path):
    _record(tmp_path, "210003", "gate.json", "200003")
    assert len(crs._record_run_name_unbound(tmp_path)) == 1


def test_a_suite_artifact_naming_another_round_is_red(tmp_path):
    _record(tmp_path, "210004", "pytest.json", "200004")
    assert len(crs._record_run_name_unbound(tmp_path)) == 1


def test_a_no_gate_artifact_naming_another_round_is_red(tmp_path):
    _record(tmp_path, "210005", "no_gate.json", "200005")
    assert len(crs._record_run_name_unbound(tmp_path)) == 1


def test_the_text_names_both_the_directory_and_the_stamp(tmp_path):
    _record(tmp_path, "210006", "no_gate.json", "200006")
    bad = crs._record_run_name_unbound(tmp_path)[0]
    assert "210006" in bad and "200006" in bad


def test_a_record_without_a_stamp_is_not_judged(tmp_path):
    _record(tmp_path, "210007", "no_gate.json", None)
    assert crs._record_run_name_unbound(tmp_path) == []


def test_an_empty_stamp_is_not_judged(tmp_path):
    _record(tmp_path, "210008", "no_gate.json", "")
    assert crs._record_run_name_unbound(tmp_path) == []


def test_a_comparison_file_is_not_judged(tmp_path):
    _record(tmp_path, "210009", "comparison.json", "20261203-041343")
    assert crs._record_run_name_unbound(tmp_path) == []


def test_a_broken_record_is_skipped_not_raised(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "210010"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("{not json")
    assert crs._record_run_name_unbound(tmp_path) == []


def test_a_tree_without_a_gate_directory_is_green(tmp_path):
    assert crs._record_run_name_unbound(tmp_path) == []


def test_one_bad_record_among_good_ones_is_reported(tmp_path):
    _record(tmp_path, "210011", "no_gate.json", "210011")
    _record(tmp_path, "210011", "pytest.json", "210012")
    assert len(crs._record_run_name_unbound(tmp_path)) == 1


def test_a_retry_suffix_is_a_run_id_too(tmp_path):
    _record(tmp_path, "210013-r2", "no_gate.json", "210013")
    assert len(crs._record_run_name_unbound(tmp_path)) == 1


def test_every_round_is_read(tmp_path):
    _record(tmp_path, "210014", "no_gate.json", "210014")
    _record(tmp_path, "210015", "gate.json", "210015")
    assert crs._record_run_name_unbound(tmp_path) == []
