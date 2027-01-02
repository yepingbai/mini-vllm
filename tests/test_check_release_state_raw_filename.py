"""Tests for the arm that holds a raw record to the run its filename names."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_raw_record_is_the_run_its_filename_names_unbound"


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


def _raw(tmp_path: Path, name: str = "S1_B8_L128_out32_T16_r0.jsonl",
         first: dict | None = None) -> Path:
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    body = first if first is not None else {
        "type": "summary", "scenario": "S1", "batch": 8, "prompt_len": 128,
        "output_len": 32, "threads": 16,
    }
    lines = [json.dumps(body)]
    (raw / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path


def test_a_record_matching_its_name_is_silent(arm, tmp_path):
    assert arm(_raw(tmp_path)) == []


def test_a_record_naming_other_threads_breaks(arm, tmp_path):
    assert len(arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": 8, "prompt_len": 128,
        "output_len": 32, "threads": 8}))) == 1


def test_a_record_naming_another_batch_breaks(arm, tmp_path):
    assert len(arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": 1, "prompt_len": 128,
        "output_len": 32, "threads": 16}))) == 1


def test_a_record_naming_another_prompt_length_breaks(arm, tmp_path):
    assert len(arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": 8, "prompt_len": 512,
        "output_len": 32, "threads": 16}))) == 1


def test_a_record_naming_another_output_length_breaks(arm, tmp_path):
    assert len(arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": 8, "prompt_len": 128,
        "output_len": 64, "threads": 16}))) == 1


def test_a_record_naming_another_scenario_breaks(arm, tmp_path):
    assert len(arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S2", "batch": 8, "prompt_len": 128,
        "output_len": 32, "threads": 16}))) == 1


def test_the_break_names_the_file(arm, tmp_path):
    message = arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": 8, "prompt_len": 128,
        "output_len": 32, "threads": 8}))[0]
    assert "S1_B8_L128_out32_T16_r0.jsonl" in message


def test_the_break_names_the_field(arm, tmp_path):
    message = arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": 8, "prompt_len": 128,
        "output_len": 32, "threads": 8}))[0]
    assert "threads=8" in message


def test_a_file_without_the_name_pattern_is_skipped(arm, tmp_path):
    assert arm(_raw(tmp_path, name="S9_C1.jsonl", first={
        "type": "summary", "threads": 4})) == []


def test_a_first_line_that_is_not_a_summary_is_skipped(arm, tmp_path):
    assert arm(_raw(tmp_path, first={
        "type": "request", "threads": 8})) == []


def test_a_record_without_the_field_is_skipped(arm, tmp_path):
    assert arm(_raw(tmp_path, first={"type": "summary", "scenario": "S1"})) == []


def test_a_field_that_is_a_string_is_skipped(arm, tmp_path):
    assert arm(_raw(tmp_path, first={
        "type": "summary", "scenario": "S1", "batch": "8", "prompt_len": 128,
        "output_len": 32, "threads": 16})) == []


def test_the_repeat_index_is_not_read(arm, tmp_path):
    assert arm(_raw(tmp_path, name="S1_B8_L128_out32_T16_r7.jsonl")) == []


def test_an_empty_file_is_skipped(arm, tmp_path):
    root = _raw(tmp_path)
    raw = root / "benchmarks" / "results" / "raw"
    (raw / "S2_B1_L128_out32_T8_r0.jsonl").write_text("", encoding="utf-8")
    assert arm(root) == []


def test_another_results_directory_is_not_read(arm, tmp_path):
    other = tmp_path / "benchmarks" / "results" / "figs"
    other.mkdir(parents=True)
    body = {"type": "summary", "threads": 8}
    (other / "S1_B8_L128_out32_T16_r0.jsonl").write_text(json.dumps(body),
                                                         encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_archive_agrees_with_itself(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_raw_record_is_the_run_its_filename_names = "
        "_raw_record_is_the_run_its_filename_names_unbound(root)\n"
    ) in source
    assert "a raw record is not the run its filename names: " in source
    assert arm(_raw(tmp_path)) == []
