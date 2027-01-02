"""Arm 629: every cpu set a placement probe observed appears in the run's summary."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arm(checked):
    return checked._a_placement_run_summarises_every_set_its_probes_observed_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(index, cpus):
    return {"i": index, "distinct_cpus": cpus}


def _run(summary, rows):
    return {"rows": rows, "distinct_cpu_sets": summary}


def test_a_run_summarising_the_set_it_observed_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1, 2]], [_row(0, [1, 2])]))) == []


def test_a_summary_entry_in_another_order_still_covers(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[2, 1]], [_row(0, [1, 2])]))) == []


def test_a_probe_observing_the_same_set_twice_passes(arm, tmp_path):
    rows = [_row(0, [1, 2]), _row(1, [2, 1])]
    assert arm(_record(tmp_path, _run([[1, 2]], rows))) == []


def test_an_unsummarised_set_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([[1, 2]], [_row(0, [1, 3])])))
    assert len(bad) == 1
    assert "observed a cpu set the run's distinct_cpu_sets omit: [1, 3]" in bad[0]


def test_two_unsummarised_probes_are_both_reported(arm, tmp_path):
    rows = [_row(0, [1, 2]), _row(1, [3, 4])]
    assert len(arm(_record(tmp_path, _run([[1, 2]], rows)))) == 1


def test_two_unsummarised_sets_in_two_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([[9]], [_row(0, [1])]), run="000001")
    _record(root, _run([[9]], [_row(0, [2])]), run="000002")
    assert len(arm(root)) == 2


def test_a_run_with_an_empty_summary_reports_every_probe(arm, tmp_path):
    rows = [_row(0, [1]), _row(1, [2])]
    assert len(arm(_record(tmp_path, _run([], rows)))) == 2


def test_a_probe_without_a_cpu_set_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1]], [{"i": 0}]))) == []


def test_a_probe_with_an_empty_cpu_set_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([], [_row(0, [])]))) == []


def test_a_probe_whose_cpu_set_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([], [_row(0, 1)]))) == []


def test_a_probe_naming_a_non_integer_cpu_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([], [_row(0, ["1"])]))) == []


def test_a_summary_group_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1], 2], [_row(0, [1])]))) == []


def test_a_summary_group_with_a_non_integer_cpu_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1], ["2"]], [_row(0, [1])]))) == []


def test_a_run_without_a_summary_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [_row(0, [1])]})) == []


def test_a_run_whose_rows_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": 1, "distinct_cpu_sets": [[1]]})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run([[1]], [_row(0, [1])])]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([[9]], [_row(0, [1])]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
