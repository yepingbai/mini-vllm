"""Tests for the arm that a trace's wall clock is its slowest request's span.

Each ``benchmarks/results/raw/*.jsonl`` files one summary line with the run's
`wall_s` beside the per-request records it timed.  The requests are one closed
batch, so the arm under test requires the wall clock to be the largest of their
end-to-end times within a small tolerance.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_trace_wall_is_the_slowest_request_it_ran_unbound"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_trace_wall", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _request(req_id, end, first=10.0):
    return {
        "type": "request",
        "req_id": req_id,
        "prompt_len": 128,
        "out_tokens": 3,
        "ttft_ms": first,
        "e2e_ms": end,
        "prefill_ms": 8.0,
        "finish_reason": "stop",
        "itl_ms": [1.0, 1.0],
    }


def _summary(**overrides):
    entry = {"type": "summary", "scenario": "S1", "batch": 2, "n_requests": 2, "wall_s": 2.0}
    entry.update(overrides)
    return entry


def _raw(root, requests, summary=None, name="S1_B2_L128_out32_T16_r0.jsonl"):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(summary if summary is not None else _summary())]
    lines.extend(json.dumps(entry) for entry in requests)
    (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_an_empty_raw_directory_is_left_alone(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "raw").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_wall_clock_over_its_slowest_request_passes(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0), _request(1, 2000.0)], _summary(wall_s=2.0))
    assert arm(tmp_path) == []


def test_a_wall_clock_under_its_slowest_request_is_named(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0), _request(1, 2000.0)], _summary(wall_s=1.5))
    assert arm(tmp_path) == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl reports a wall clock of 1500.0 ms, "
        "but its slowest request ended at 2000.000 ms"
    ]


def test_a_wall_clock_past_its_slowest_request_is_named(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0), _request(1, 2000.0)], _summary(wall_s=3.0))
    assert arm(tmp_path) == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl reports a wall clock of 3000.0 ms, "
        "but its slowest request ended at 2000.000 ms"
    ]


def test_the_slowest_request_is_the_one_that_counts(tmp_path):
    # A faster request overshooting the wall clock alone would not be the span.
    _raw(tmp_path, [_request(0, 1999.0), _request(1, 2000.0)], _summary(wall_s=2.0))
    assert arm(tmp_path) == []


def test_teardown_of_two_milliseconds_is_tolerated(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0), _request(1, 2001.2)], _summary(wall_s=2.0))
    assert arm(tmp_path) == []


def test_a_short_trace_tolerates_two_milliseconds_not_proportionally_more(tmp_path):
    _raw(tmp_path, [_request(0, 20.0), _request(1, 20.0)], _summary(wall_s=0.025))
    assert arm(tmp_path) == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl reports a wall clock of 25.0 ms, "
        "but its slowest request ended at 20.000 ms"
    ]


def test_a_long_trace_tolerates_a_tenth_of_a_percent(tmp_path):
    # 200 000 ms slowest: the 2 ms floor no longer applies, 0.1% is 200 ms.
    _raw(tmp_path, [_request(0, 200000.0), _request(1, 199999.0)], _summary(wall_s=200.1))
    assert arm(tmp_path) == []


def test_a_long_trace_past_a_tenth_of_a_percent_is_named(tmp_path):
    _raw(tmp_path, [_request(0, 200000.0), _request(1, 199999.0)], _summary(wall_s=200.5))
    assert len(arm(tmp_path)) == 1


def test_requests_without_an_end_time_do_not_set_the_span(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0), dict(_request(1, 5000.0), e2e_ms=None)], _summary(wall_s=1.0))
    assert arm(tmp_path) == []


def test_a_trace_with_no_request_records_is_left_alone(tmp_path):
    _raw(tmp_path, [], _summary(wall_s=999.0))
    assert arm(tmp_path) == []


def test_a_trace_with_no_summary_is_left_alone(tmp_path):
    directory = Path(tmp_path) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True)
    body = json.dumps(_request(0, 1000.0))
    (directory / "S1_B2_L128_out32_T16_r0.jsonl").write_text(body + "\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_summary_without_a_wall_clock_is_left_alone(tmp_path):
    summary = _summary()
    summary.pop("wall_s")
    _raw(tmp_path, [_request(0, 1000.0)], summary)
    assert arm(tmp_path) == []


def test_a_non_positive_wall_clock_is_left_alone(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0)], _summary(wall_s=0.0))
    assert arm(tmp_path) == []


def test_a_non_numeric_wall_clock_is_left_alone(tmp_path):
    _raw(tmp_path, [_request(0, 1000.0)], _summary(wall_s="2.0"))
    assert arm(tmp_path) == []


def test_a_single_request_sets_the_span(tmp_path):
    _raw(tmp_path, [_request(0, 2145.395)], _summary(wall_s=2.145))
    assert arm(tmp_path) == []


def test_every_bad_trace_in_the_archive_is_named(tmp_path):
    _raw(tmp_path, [_request(0, 2000.0)], _summary(wall_s=1.0))
    _raw(tmp_path, [_request(0, 2000.0)], _summary(wall_s=3.0), name="S2_B1_L128_out32_T16_r0.jsonl")
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert sum(message.startswith("a raw trace S1_") for message in messages) == 1
    assert sum(message.startswith("a raw trace S2_") for message in messages) == 1


def test_the_checked_in_archive_walls_its_slowest_request(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_trace_wall_is_its_slowest_request = "
        "_trace_wall_is_the_slowest_request_it_ran_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        '        (not bad_trace_wall_is_its_slowest_request,\n'
        '         "a trace\'s wall clock is not the span of its slowest request: "\n'
        "         + \"; \".join(bad_trace_wall_is_its_slowest_request)),"
    )
    assert text.count(message) == 1
