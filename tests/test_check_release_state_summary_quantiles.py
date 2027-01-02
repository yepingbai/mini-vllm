"""Tests for the arm that a trace's percentiles are its own requests' percentiles.

Each ``benchmarks/results/raw/*.jsonl`` files one summary line quoting a median
and a tail of time-to-first-token and of end-to-end latency, beside the
per-request records it summarizes.  The arm under test recomputes those four
percentiles (nearest rank) from the requests and refuses a summary that states
a different value.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_summary_quantiles_are_the_sample_they_summarize_unbound"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_summary_quantiles", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _request(req_id, first, end):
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
    entry = {
        "type": "summary",
        "scenario": "S1",
        "batch": 2,
        "n_requests": 2,
        "ttft_p50_ms": 10.0,
        "ttft_p99_ms": 20.0,
        "e2e_p50_ms": 100.0,
        "e2e_p99_ms": 200.0,
    }
    entry.update(overrides)
    return entry


def _raw(root, requests, summary=None, name="S1_B2_L128_out32_T16_r0.jsonl"):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(summary if summary is not None else _summary())]
    lines.extend(json.dumps(entry) for entry in requests)
    (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory


PAIR = [_request(0, 10.0, 100.0), _request(1, 20.0, 200.0)]


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_an_empty_raw_directory_is_left_alone(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "raw").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_summary_that_matches_its_two_requests_passes(tmp_path):
    _raw(tmp_path, PAIR)
    assert arm(tmp_path) == []


def test_a_median_past_the_sample_is_named(tmp_path):
    _raw(tmp_path, PAIR, _summary(ttft_p50_ms=11.0))
    assert arm(tmp_path) == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl states ttft_p50_ms=11.0 ms, "
        "but the 2 requests it summarizes put that percentile at 10.0 ms"
    ]


def test_a_tail_short_of_the_sample_is_named(tmp_path):
    _raw(tmp_path, PAIR, _summary(e2e_p99_ms=150.0))
    assert arm(tmp_path) == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl states e2e_p99_ms=150.0 ms, "
        "but the 2 requests it summarizes put that percentile at 200.0 ms"
    ]


def test_rounding_to_two_decimals_is_tolerated(tmp_path):
    _raw(
        tmp_path,
        [_request(0, 10.0, 100.0), _request(1, 20.004, 200.004)],
        _summary(ttft_p99_ms=20.0, e2e_p99_ms=200.0),
    )
    assert arm(tmp_path) == []


def test_a_difference_past_recording_precision_is_named(tmp_path):
    _raw(
        tmp_path,
        [_request(0, 10.0, 100.0), _request(1, 20.05, 200.05)],
        _summary(ttft_p99_ms=20.0, e2e_p99_ms=200.0),
    )
    messages = arm(tmp_path)
    assert len(messages) == 2


def test_one_stated_percentile_per_message(tmp_path):
    _raw(tmp_path, PAIR, _summary(ttft_p50_ms=1.0, e2e_p50_ms=2.0))
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert messages[0].split(", but")[0].endswith("states ttft_p50_ms=1.0 ms")
    assert messages[1].split(", but")[0].endswith("states e2e_p50_ms=2.0 ms")


def test_a_single_request_is_its_own_median_and_tail(tmp_path):
    _raw(
        tmp_path,
        [_request(0, 7.5, 70.5)],
        _summary(ttft_p50_ms=7.5, ttft_p99_ms=7.5, e2e_p50_ms=70.5, e2e_p99_ms=70.5),
    )
    assert arm(tmp_path) == []


def test_the_median_of_four_requests_is_the_second_rank_not_the_mean(tmp_path):
    requests = [
        _request(0, 10.0, 100.0),
        _request(1, 20.0, 200.0),
        _request(2, 30.0, 300.0),
        _request(3, 40.0, 400.0),
    ]
    _raw(
        tmp_path,
        requests,
        _summary(ttft_p50_ms=25.0, ttft_p99_ms=40.0, e2e_p50_ms=200.0, e2e_p99_ms=400.0),
    )
    messages = arm(tmp_path)
    assert messages == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl states ttft_p50_ms=25.0 ms, "
        "but the 4 requests it summarizes put that percentile at 20.0 ms"
    ]


def test_the_tail_of_four_requests_is_the_fourth_rank(tmp_path):
    requests = [
        _request(0, 10.0, 100.0),
        _request(1, 20.0, 200.0),
        _request(2, 30.0, 300.0),
        _request(3, 40.0, 400.0),
    ]
    _raw(
        tmp_path,
        requests,
        _summary(ttft_p50_ms=20.0, ttft_p99_ms=39.5, e2e_p50_ms=200.0, e2e_p99_ms=400.0),
    )
    assert arm(tmp_path) == [
        "a raw trace S1_B2_L128_out32_T16_r0.jsonl states ttft_p99_ms=39.5 ms, "
        "but the 4 requests it summarizes put that percentile at 40.0 ms"
    ]


def test_requests_without_the_column_are_leaves_out_of_the_sample(tmp_path):
    # S9 streams without timing a first token, so ttft has no sample at all.
    requests = [
        _request(0, None, 100.0),
        _request(1, None, 200.0),
    ]
    _raw(tmp_path, requests, _summary(ttft_p50_ms=10.0, e2e_p50_ms=100.0, e2e_p99_ms=200.0))
    assert arm(tmp_path) == []


def test_a_summary_without_a_stated_percentile_is_left_alone(tmp_path):
    summary = _summary()
    summary.pop("ttft_p50_ms")
    summary.pop("e2e_p99_ms")
    _raw(tmp_path, PAIR, summary)
    assert arm(tmp_path) == []


def test_a_trace_with_no_request_records_is_left_alone(tmp_path):
    _raw(tmp_path, [], _summary(ttft_p50_ms=999.0))
    assert arm(tmp_path) == []


def test_a_trace_with_no_summary_is_left_alone(tmp_path):
    directory = Path(tmp_path) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True)
    body = "\n".join(json.dumps(entry) for entry in PAIR)
    (directory / "S1_B2_L128_out32_T16_r0.jsonl").write_text(body + "\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_numeric_stated_percentile_is_left_alone(tmp_path):
    _raw(tmp_path, PAIR, _summary(ttft_p50_ms=None, e2e_p50_ms="100"))
    assert arm(tmp_path) == []


def test_every_bad_trace_in_the_archive_is_named(tmp_path):
    _raw(tmp_path, PAIR, _summary(ttft_p50_ms=11.0))
    _raw(tmp_path, PAIR, _summary(e2e_p99_ms=150.0), name="S2_B2_L128_out32_T16_r0.jsonl")
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert sum(message.startswith("a raw trace S1_") for message in messages) == 1
    assert sum(message.startswith("a raw trace S2_") for message in messages) == 1


def test_the_checked_in_archive_states_the_sample_it_holds(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_summary_quantiles_match_sample = "
        "_summary_quantiles_are_the_sample_they_summarize_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        '        (not bad_summary_quantiles_match_sample,\n'
        '         "a summary percentile is not that percentile of its own requests: "\n'
        "         + \"; \".join(bad_summary_quantiles_match_sample)),"
    )
    assert text.count(message) == 1
