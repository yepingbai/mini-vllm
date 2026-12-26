"""Seventeen cases for the finish-reason-versus-count arm.

A request record states how many tokens it emitted and why generation ended.
Running into the output length cap is a length stop, ending before it is the
model's own end token, so the label has to be the count it describes.
"""

import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_release_state.py"

ARM = "finish_reasons_are_the_counts_they_describe"

NAME = "S1_B1_L128_out32_T16_r0.jsonl"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _arm(root):
    return getattr(_module(), "_" + ARM + "_unbound")(root)


def _trace(tmp_path, requests, output_len=32, name=NAME, extra_lines=()):
    root = tmp_path / "repo"
    directory = root / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    lines = []
    if output_len is not None:
        lines.append(json.dumps({"type": "summary", "scenario": "S1", "output_len": output_len}))
    lines.extend(list(extra_lines))
    for emitted, reason in requests:
        entry = {"type": "request", "req_id": 1}
        if emitted is not None:
            entry["out_tokens"] = emitted
        if reason is not None:
            entry["finish_reason"] = reason
        lines.append(json.dumps(entry))
    (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []


def test_the_arm_is_wired_into_the_problem_list():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert ("    bad_finish_reasons_are_the_counts = _" + ARM + "_unbound(root)\n") in source
    assert (
        '         "a finish reason is not the count it describes: "\n'
        "         + \"; \".join(bad_finish_reasons_are_the_counts)),\n"
    ) in source


def test_a_missing_raw_directory_is_left_alone(tmp_path):
    root = tmp_path / "repo"
    (root / "benchmarks" / "results").mkdir(parents=True)
    assert _arm(root) == []


def test_a_full_length_stop_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(32, "length")])) == []


def test_a_natural_stop_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(12, "stop")])) == []


def test_a_full_length_run_labelled_a_natural_stop_is_named(tmp_path):
    assert _arm(_trace(tmp_path, [(32, "stop")])) == [
        "a raw trace %s records 32 tokens against an output_len of 32 (a length stop) "
        "but files finish_reason 'stop'" % NAME
    ]


def test_an_early_stop_labelled_a_length_stop_is_named(tmp_path):
    assert _arm(_trace(tmp_path, [(12, "length")])) == [
        "a raw trace %s records 12 tokens against an output_len of 32 (a stop stop) "
        "but files finish_reason 'length'" % NAME
    ]


def test_more_tokens_than_the_cap_is_named(tmp_path):
    assert _arm(_trace(tmp_path, [(40, "length")])) == [
        "a raw trace %s emitted 40 tokens against an output_len of 32" % NAME
    ]


def test_a_record_without_a_reason_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(32, None)])) == []


def test_an_unknown_reason_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(32, "abort")])) == []


def test_a_record_without_a_count_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(None, "stop")])) == []


def test_a_trace_without_a_summary_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(32, "stop")], output_len=None)) == []


def test_a_summary_without_a_usable_output_length_is_left_alone(tmp_path):
    assert _arm(_trace(tmp_path, [(32, "stop")], output_len=0)) == []


def test_two_records_are_read_independently(tmp_path):
    assert _arm(_trace(tmp_path, [(32, "length"), (12, "stop")])) == []


def test_every_mislabelled_record_is_named(tmp_path):
    problems = _arm(_trace(tmp_path, [(32, "stop"), (12, "length")]))
    assert len(problems) == 2, problems


def test_a_second_trace_is_named_by_its_own_file(tmp_path):
    root = _trace(tmp_path, [(32, "length")])
    directory = root / "benchmarks" / "results" / "raw"
    (directory / "S2_B4_L128_out16_T8_r0.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"type": "summary", "scenario": "S2", "output_len": 16}),
                json.dumps({"type": "request", "out_tokens": 16, "finish_reason": "stop"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    problems = _arm(root)
    assert problems == [
        "a raw trace S2_B4_L128_out16_T8_r0.jsonl records 16 tokens against an output_len of 16 "
        "(a length stop) but files finish_reason 'stop'"
    ]


def test_a_half_written_line_and_a_list_of_tokens_are_left_alone(tmp_path):
    root = _trace(
        tmp_path,
        [(32, "length")],
        extra_lines=("not json at all",),
    )
    directory = root / "benchmarks" / "results" / "raw"
    (directory / "S3_B1_L128_out32_T16_r0.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"type": "summary", "output_len": 32}),
                json.dumps({"type": "request", "out_tokens": [1, 2, 3], "finish_reason": "stop"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    assert _arm(root) == []
