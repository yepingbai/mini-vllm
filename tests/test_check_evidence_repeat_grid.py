"""A191 -- a trace cell's declared repetition count must be its run count."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _trace(raw, name, reps, kind="summary"):
    path = os.path.join(raw, name + ".jsonl")
    with open(path, "w", encoding="utf-8") as f:
        if kind == "summary":
            f.write(json.dumps({"type": "summary", "reps": reps, "out_tok_s": 1.0}) + "\n")
            f.write(json.dumps({"type": "request", "req_id": 0, "itl_ms": [1.0]}) + "\n")
        elif kind == "noreps":
            f.write(json.dumps({"type": "summary", "reps": None}) + "\n")
        else:
            f.write('{"type": "summary", "reps": \n')


def _scan(tmp_path, files, kind="summary"):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True, exist_ok=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    for name, reps in files:
        _trace(str(raw), name, reps, kind)
    rep = []
    counts = []
    ce.check_trace_repetitions(rep, [str(root)], counts)
    return rep, counts


def test_empty_archive_reports_nothing(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trace_repetitions(rep, [str(root)], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_single_run_cell_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 1)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_matching_grid_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 2), ("S1_B1_L8_out16_T8_r2", 2)])
    assert rep == []
    assert counts == [2, 2, 0]


def test_four_declared_two_kept_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 4), ("S1_B1_L8_out16_T8_r2", 4)])
    assert counts == [2, 2, 2]
    assert [r["check"] for r in rep] == ["A191-trace-repetitions", "A191-trace-repetitions"]
    assert all(r["level"] == "WARN" for r in rep)


def test_two_declared_one_kept_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 2), ("S1_B1_L8_out16_T8_r2", 2),
                                   ("S1_B1_L8_out16_T8_r3", 2)])
    assert counts == [3, 3, 3]


def test_mixed_cells_counted_separately(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 2), ("S1_B1_L8_out16_T8_r2", 2),
                                   ("S2_B4_L8_out16_T8_r1", 3), ("S2_B4_L8_out16_T8_r2", 3)])
    assert counts == [4, 4, 2]


def test_null_reps_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S9_C1_r1", None), ("S9_C1_r2", None)], kind="noreps")
    assert rep == []
    assert counts == [0, 0, 0]


def test_unsuffixed_name_is_not_a_cell(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8", 2), ("S1_B1_L8_out16_T8b", 2)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_trace_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 2), ("S1_B1_L8_out16_T8_r2", 2)],
                        kind="broken")
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_raw_directory_is_quiet(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trace_repetitions(rep, [str(tmp_path / "elsewhere")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_message_names_the_cell_and_its_run_count(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r1", 4), ("S1_B1_L8_out16_T8_r2", 4)])
    assert "reps=4" in rep[0]["msg"]
    assert "holds 2 trace(s)" in rep[0]["msg"]


def test_non_jsonl_files_are_ignored(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    (raw / "notes.txt").write_text("x", encoding="utf-8")
    (raw / "S1_B1_L8_out16_T8_r1.jsonl").write_text(
        json.dumps({"type": "summary", "reps": 2}) + "\n", encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_repetitions(rep, [str(root)], counts)
    assert rep == []
    assert counts == [0, 0, 0]
