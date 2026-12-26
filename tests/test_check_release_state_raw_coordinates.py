"""Seventeen cases for the raw-trace-coordinates arm.

Each raw trace is named by the point it measured, and every table downstream
joins on those coordinates; the record inside must be the point the name
promises, or one point's numbers get filed under another point's name.
"""

import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "raw_files_hold_the_coordinates_they_are_named_by"

SUMMARY = {
    "type": "summary",
    "scenario": "S1",
    "batch": 1,
    "prompt_len": 128,
    "output_len": 32,
    "threads": 16,
    "wall_s": 2.145,
}


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _raw(tmp_path, name="S1_B1_L128_out32_T16_r0.jsonl", record=None, text=None):
    root = tmp_path / "repo"
    directory = root / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    if text is None:
        row = SUMMARY if record is None else record
        text = json.dumps(row) + "\n" + json.dumps({"type": "request", "req_id": 1}) + "\n"
    (directory / name).write_text(text, encoding="utf-8")
    return root


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_raw_files_hold_their_coordinates = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "a raw trace does not hold the coordinates it is named by: "\n'
        "         + \"; \".join(bad_raw_files_hold_their_coordinates)),\n"
    ) in source


def test_a_missing_raw_directory_is_left_alone(tmp_path):
    root = tmp_path / "repo"
    (root / "benchmarks" / "results").mkdir(parents=True)
    assert _arm(root) == []


def test_a_matching_trace_is_left_alone(tmp_path):
    assert _arm(_raw(tmp_path)) == []


def test_a_trace_named_for_another_prompt_is_named(tmp_path):
    record = dict(SUMMARY, prompt_len=512)
    assert _arm(_raw(tmp_path, record=record)) == [
        "a raw trace named S1_B1_L128_out32_T16_r0.jsonl is filed as prompt length 128 "
        "but its record measures 512"
    ]


def test_a_trace_named_for_another_batch_is_named(tmp_path):
    record = dict(SUMMARY, batch=8)
    assert _arm(_raw(tmp_path, record=record)) == [
        "a raw trace named S1_B1_L128_out32_T16_r0.jsonl is filed as batch 1 "
        "but its record measures 8"
    ]


def test_a_trace_named_for_another_thread_count_is_named(tmp_path):
    record = dict(SUMMARY, threads=32)
    assert _arm(_raw(tmp_path, record=record)) == [
        "a raw trace named S1_B1_L128_out32_T16_r0.jsonl is filed as thread count 16 "
        "but its record measures 32"
    ]


def test_a_trace_named_for_another_output_length_is_named(tmp_path):
    record = dict(SUMMARY, output_len=64)
    assert _arm(_raw(tmp_path, record=record)) == [
        "a raw trace named S1_B1_L128_out32_T16_r0.jsonl is filed as output length 32 "
        "but its record measures 64"
    ]


def test_a_trace_named_for_another_scenario_is_named(tmp_path):
    record = dict(SUMMARY, scenario="S2")
    assert _arm(_raw(tmp_path, record=record)) == [
        "a raw trace named S1_B1_L128_out32_T16_r0.jsonl is filed as scenario S1 "
        "but its record measures S2"
    ]


def test_every_disagreeing_coordinate_is_reported(tmp_path):
    record = dict(SUMMARY, prompt_len=2048, threads=8)
    problems = _arm(_raw(tmp_path, record=record))
    assert len(problems) == 2, problems


def test_a_trace_without_coordinates_in_its_name_is_left_alone(tmp_path):
    assert _arm(_raw(tmp_path, name="S9_C1.jsonl")) == []


def test_a_trace_without_a_summary_record_is_left_alone(tmp_path):
    text = json.dumps({"type": "request", "req_id": 1}) + "\n"
    assert _arm(_raw(tmp_path, text=text)) == []


def test_a_record_that_omits_a_coordinate_is_left_alone(tmp_path):
    record = dict(SUMMARY)
    record.pop("threads")
    assert _arm(_raw(tmp_path, record=record)) == []


def test_a_trace_with_a_half_written_line_still_reads_its_summary(tmp_path):
    text = json.dumps({"type": "request", "req_id": 1}) + "\nnot json at all\n" + json.dumps(SUMMARY) + "\n"
    assert _arm(_raw(tmp_path, text=text)) == []


def test_two_traces_are_read_independently(tmp_path):
    root = _raw(tmp_path)
    directory = root / "benchmarks" / "results" / "raw"
    (directory / "S1_B1_L128_out32_T8_r0.jsonl").write_text(
        json.dumps(dict(SUMMARY, threads=8)) + "\n", encoding="utf-8"
    )
    assert _arm(root) == []


def test_a_second_trace_that_disagrees_is_named_by_its_own_name(tmp_path):
    root = _raw(tmp_path)
    directory = root / "benchmarks" / "results" / "raw"
    (directory / "S1_B1_L512_out32_T16_r0.jsonl").write_text(
        json.dumps(SUMMARY) + "\n", encoding="utf-8"
    )
    problems = _arm(root)
    assert problems == [
        "a raw trace named S1_B1_L512_out32_T16_r0.jsonl is filed as prompt length 512 "
        "but its record measures 128"
    ]


def test_a_trace_named_without_a_rep_index_is_left_alone(tmp_path):
    assert _arm(_raw(tmp_path, name="S6on_B1_L128_out32_T16.jsonl")) == []
