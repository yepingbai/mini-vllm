"""Tests for the arm that holds the results table to the raw archive."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_row_is_a_run_the_raw_archive_holds_unbound"

COLUMNS = ["scenario", "batch", "prompt_len", "output_len", "threads"]

S1 = {"scenario": "S1", "batch": 8, "prompt_len": 128, "output_len": 32, "threads": 8}
S2 = {"scenario": "S2", "batch": 4, "prompt_len": 128, "output_len": 32, "threads": 8}
S3 = {"scenario": "S3", "batch": 1, "prompt_len": 512, "output_len": 32, "threads": 8}


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _root(tmp_path: Path, rows: list[dict] | None = None,
          raws: list[tuple[str, dict]] | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    raw = results / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    table_rows = rows if rows is not None else [dict(S1)]
    with (results / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for row in table_rows:
            writer.writerow(row)
    entries = raws if raws is not None else [
        ("S1_B8_L128_out32_T8_r0.jsonl", dict(S1, type="summary"))
    ]
    for name, entry in entries:
        (raw / name).write_text(json.dumps(entry) + "\n", encoding="utf-8")
    return tmp_path


def test_a_row_the_archive_holds_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_row_without_an_archived_run_breaks(arm, tmp_path):
    assert len(arm(_root(tmp_path, rows=[dict(S1), dict(S3)]))) == 1


def test_an_archived_run_without_a_row_breaks(arm, tmp_path):
    raws = [("S1_B8_L128_out32_T8_r0.jsonl", dict(S1, type="summary")),
            ("S2_B4_L128_out32_T8_r0.jsonl", dict(S2, type="summary"))]
    assert len(arm(_root(tmp_path, raws=raws))) == 1


def test_a_row_naming_other_threads_breaks(arm, tmp_path):
    rows = [dict(S1, threads=16)]
    assert len(arm(_root(tmp_path, rows=rows))) == 2


def test_a_row_naming_another_batch_breaks(arm, tmp_path):
    rows = [dict(S1, batch=1)]
    assert len(arm(_root(tmp_path, rows=rows))) == 2


def test_a_row_naming_another_prompt_length_breaks(arm, tmp_path):
    rows = [dict(S1, prompt_len=512)]
    assert len(arm(_root(tmp_path, rows=rows))) == 2


def test_a_row_naming_another_output_length_breaks(arm, tmp_path):
    rows = [dict(S1, output_len=64)]
    assert len(arm(_root(tmp_path, rows=rows))) == 2


def test_repeats_of_one_configuration_are_one_row(arm, tmp_path):
    raws = [("S1_B8_L128_out32_T8_r0.jsonl", dict(S1, type="summary")),
            ("S1_B8_L128_out32_T8_r1.jsonl", dict(S1, type="summary"))]
    assert arm(_root(tmp_path, raws=raws)) == []


def test_the_break_names_the_unrowed_archived_run(arm, tmp_path):
    raws = [("S1_B8_L128_out32_T8_r0.jsonl", dict(S1, type="summary")),
            ("S2_B4_L128_out32_T8_r7.jsonl", dict(S2, type="summary"))]
    assert "S2_B4_L128_out32_T8_r7.jsonl" in arm(_root(tmp_path, raws=raws))[0]


def test_the_break_names_the_row_configuration(arm, tmp_path):
    message = arm(_root(tmp_path, rows=[dict(S1), dict(S3)]))[0]
    assert "S3 B1 L512 out32 T8" in message


def test_a_row_with_an_unparsable_cell_is_skipped(arm, tmp_path):
    rows = [dict(S1), dict(S1, batch="many")]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_a_raw_line_that_is_not_a_summary_is_skipped(arm, tmp_path):
    raws = [("S1_B8_L128_out32_T8_r0.jsonl", dict(S1, type="summary")),
            ("S9_C1.jsonl", dict(S2, type="request"))]
    assert arm(_root(tmp_path, raws=raws)) == []


def test_a_raw_line_without_a_scenario_is_skipped(arm, tmp_path):
    raws = [("S1_B8_L128_out32_T8_r0.jsonl", dict(S1, type="summary")),
            ("S9_C2.jsonl", {"type": "summary", "batch": 4})]
    assert arm(_root(tmp_path, raws=raws)) == []


def test_a_row_with_the_columns_as_strings_is_read(arm, tmp_path):
    rows = [dict(S1, batch="8", prompt_len="128", output_len="32", threads="8")]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_a_missing_table_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "results" / "raw").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_a_missing_archive_is_silent(arm, tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "summary.csv").write_text("scenario,batch\nS1,8\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_results_row_is_a_run_the_raw_archive_holds = "
        "_results_row_is_a_run_the_raw_archive_holds_unbound(root)\n"
    ) in source
    assert "the results table and the raw archive file different runs: " in source
