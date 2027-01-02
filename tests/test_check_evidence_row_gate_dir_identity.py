"""A228 -- a row citing a gate artifact must cite its own cycle's directory."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(tmp_path, run_id, artifact, ledger=True):
    path = tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id)
    if ledger:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": run_id, "gate_artifact": artifact}), encoding="utf-8")
    return path


def _scan(tmp_path):
    rep = []
    counts = []
    ce.check_row_gate_dir_identity(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_row_filed_under_its_own_cycle_is_clean(tmp_path):
    _row(tmp_path, "175433", "benchmarks/results/gates/175433/no_gate.json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_row_citing_another_cycles_directory_warns(tmp_path):
    _row(tmp_path, "175433", "benchmarks/results/gates/173004/no_gate.json")
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_the_warning_names_both_cycles(tmp_path):
    _row(tmp_path, "175433", "benchmarks/results/gates/173004/no_gate.json")
    rep, _ = _scan(tmp_path)
    blob = repr(rep[0])
    assert "175433" in blob and "173004" in blob
    assert "A228-row-gate-dir-identity" in blob


def test_an_out_of_archive_pointer_makes_no_claim(tmp_path):
    _row(tmp_path, "124848", "/tmp/gate124848/comparison.json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_row_without_an_artifact_makes_no_claim(tmp_path):
    path = tmp_path / "benchmarks" / "ledger" / "175433.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"run_id": "175433"}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_string_artifact_makes_no_claim(tmp_path):
    _row(tmp_path, "175433", None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_path_without_a_directory_component_makes_no_claim(tmp_path):
    _row(tmp_path, "175433", "benchmarks/results/gates/")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_dot_slash_prefix_is_normalised(tmp_path):
    _row(tmp_path, "175433", "./benchmarks/results/gates/175433/pytest.json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_dashed_suffix_cycle_is_its_own_directory(tmp_path):
    _row(tmp_path, "171001-r3", "benchmarks/results/gates/171001-r3/no_gate.json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_row_falls_back_to_its_filename_when_run_id_is_absent(tmp_path):
    path = tmp_path / "benchmarks" / "ledger" / "175433.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"gate_artifact": "benchmarks/results/gates/175433/no_gate.json"}),
                    encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_every_offending_row_is_reported(tmp_path):
    _row(tmp_path, "175433", "benchmarks/results/gates/175433/no_gate.json")
    _row(tmp_path, "172004", "benchmarks/results/gates/173004/no_gate.json")
    _row(tmp_path, "170002-r2", "benchmarks/results/gates/164001/no_gate.json")
    rep, counts = _scan(tmp_path)
    assert counts == [3, 1, 2]
    assert len(rep) == 2


def test_counts_start_from_zero_on_every_run(tmp_path):
    _row(tmp_path, "175433", "benchmarks/results/gates/173004/no_gate.json")
    rep, counts = [], [9, 9, 9]
    ce.check_row_gate_dir_identity(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert counts == [1, 0, 1]


def test_a_broken_row_is_skipped(tmp_path):
    path = tmp_path / "benchmarks" / "ledger" / "175433.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_ledger_root_that_is_gone_is_silent(tmp_path):
    rep, counts = [], [4, 4, 4]
    ce.check_row_gate_dir_identity(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
