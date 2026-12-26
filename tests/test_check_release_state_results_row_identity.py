"""Tests for the arm that holds a results row to its run's identity."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_results_row_identity_is_the_run_it_summarizes_unbound"

COLUMNS = ["scenario", "batch", "prompt_len", "output_len", "threads",
           "tier", "model", "dtype", "device", "status"]

S1 = {"scenario": "S1", "batch": 8, "prompt_len": 128, "output_len": 32, "threads": 8,
      "tier": "core", "model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu",
      "status": "ok"}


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
          raws: list[dict] | None = None) -> Path:
    results = tmp_path / "benchmarks" / "results"
    raw = results / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    table_rows = rows if rows is not None else [dict(S1)]
    with (results / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in table_rows:
            writer.writerow(row)
    entries = raws if raws is not None else [dict(S1, type="summary")]
    for index, entry in enumerate(entries):
        name = f"S1_B8_L128_out32_T8_r{index}.jsonl"
        (raw / name).write_text(json.dumps(entry) + "\n", encoding="utf-8")
    return tmp_path


def test_a_row_whose_identity_matches_is_silent(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_a_row_calling_float32_bfloat16_breaks(arm, tmp_path):
    rows = [dict(S1, dtype="bfloat16")]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_a_row_calling_bfloat16_float32_breaks(arm, tmp_path):
    raws = [dict(S1, type="summary", dtype="bfloat16")]
    assert len(arm(_root(tmp_path, raws=raws))) == 1


def test_a_row_filing_a_failed_run_as_ok_breaks(arm, tmp_path):
    rows = [dict(S1, status="ok")]
    raws = [dict(S1, type="summary", status="error")]
    assert len(arm(_root(tmp_path, rows=rows, raws=raws))) == 1


def test_a_row_naming_another_tier_breaks(arm, tmp_path):
    rows = [dict(S1, tier="smoke")]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_a_row_naming_another_model_breaks(arm, tmp_path):
    rows = [dict(S1, model="Qwen3-8B")]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_a_row_naming_another_device_breaks(arm, tmp_path):
    rows = [dict(S1, device="cuda")]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_the_break_names_the_configuration(arm, tmp_path):
    rows = [dict(S1, dtype="bfloat16")]
    message = arm(_root(tmp_path, rows=rows))[0]
    assert "S1 B8 L128 out32 T8" in message


def test_the_break_names_the_field_and_both_values(arm, tmp_path):
    rows = [dict(S1, dtype="bfloat16")]
    message = arm(_root(tmp_path, rows=rows))[0]
    assert "dtype='bfloat16'" in message and "dtype='float32'" in message


def test_repeats_may_state_the_value_once(arm, tmp_path):
    raws = [dict(S1, type="summary"),
            dict(S1, type="summary", dtype="float32")]
    assert arm(_root(tmp_path, raws=raws)) == []


def test_a_row_without_an_archived_run_is_skipped(arm, tmp_path):
    rows = [dict(S1, dtype="bfloat16")]
    raws = [dict(S1, type="summary", scenario="S9", batch=1)]
    assert arm(_root(tmp_path, rows=rows, raws=raws)) == []


def test_an_empty_identity_cell_is_skipped(arm, tmp_path):
    rows = [dict(S1, dtype="")]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_a_field_the_archive_does_not_state_is_skipped(arm, tmp_path):
    rows = [dict(S1, dtype="bfloat16")]
    raws = [dict(S1, type="summary", dtype=None)]
    assert arm(_root(tmp_path, rows=rows, raws=raws)) == []


def test_a_row_with_an_unparsable_configuration_is_skipped(arm, tmp_path):
    rows = [dict(S1, batch="many", dtype="bfloat16")]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_a_missing_archive_is_silent(arm, tmp_path):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "summary.csv").write_text("scenario,batch\nS1,8\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_table_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks" / "results" / "raw").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_results_row_identity_is_the_run_it_summarizes = "
        "_results_row_identity_is_the_run_it_summarizes_unbound(root)\n"
    ) in source
    assert "a results row carries an identity its own trace does not claim: " in source
