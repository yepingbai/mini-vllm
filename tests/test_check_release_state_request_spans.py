"""Tests for the arm that a request's timings add up to the span it files.

``benchmarks/results/raw/*.jsonl`` files, per request, the wait for the first
token, the gaps between the tokens after it, and the end-to-end time.  The arm
under test refuses a record whose gaps do not match its token count, and one
whose first token plus gaps do not reach its stated end.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_request_spans_add_up_to_their_total_unbound"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_request_spans", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _record(req_id=0, first=10.0, gaps=(1.0, 1.0), total=12.0, emitted=3, **extra):
    entry = {
        "type": "request",
        "req_id": req_id,
        "prompt_len": 128,
        "out_tokens": emitted,
        "ttft_ms": first,
        "e2e_ms": total,
        "prefill_ms": 8.0,
        "finish_reason": "stop",
        "itl_ms": list(gaps),
    }
    entry.update(extra)
    return entry


def _raw(root, name="S1_B1_L128_out32_T16_r0.jsonl", requests=(), summary=None):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    lines = []
    if summary is not None:
        lines.append(json.dumps({"type": "summary", **summary}))
    else:
        lines.append(json.dumps({"type": "summary", "scenario": "S1", "batch": 1}))
    for entry in requests:
        lines.append(json.dumps(entry))
    (directory / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_an_empty_raw_directory_is_left_alone(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "raw").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_request_whose_pieces_add_up_passes(tmp_path):
    _raw(tmp_path, requests=[_record()])
    assert arm(tmp_path) == []


def test_a_summary_record_is_not_a_request(tmp_path):
    directory = Path(tmp_path) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True)
    summary = {"type": "summary", "ttft_p50_ms": 9.0, "e2e_p50_ms": 900.0, "itl_p50_ms": 30.0}
    (directory / "S1_B1_L128_out32_T16_r0.jsonl").write_text(json.dumps(summary) + "\n", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_total_short_of_its_pieces_is_named(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0, 1.0), total=11.0)])
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert messages[0] == (
        "a raw trace S1_B1_L128_out32_T16_r0.jsonl ends a request at 11.000 ms, "
        "but its first token and its gaps come to 12.000 ms"
    )


def test_a_total_past_its_pieces_is_named(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0, 1.0), total=13.5)])
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert messages[0].startswith(
        "a raw trace S1_B1_L128_out32_T16_r0.jsonl ends a request at 13.500 ms"
    )


def test_a_rounding_difference_is_tolerated(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0, 1.0), total=12.0000005)])
    assert arm(tmp_path) == []


def test_a_difference_at_the_tolerance_edge_is_not_named(tmp_path):
    # 1e-4 of 12 ms is 1.2e-3 ms; half of that is inside the tolerance.
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0, 1.0), total=12.0006)])
    assert arm(tmp_path) == []


def test_a_difference_past_the_tolerance_edge_is_named(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0, 1.0), total=12.002)])
    assert len(arm(tmp_path)) == 1


def test_a_gap_count_short_of_the_tokens_is_named(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0,), total=11.0, emitted=3)])
    assert arm(tmp_path) == [
        "a raw trace S1_B1_L128_out32_T16_r0.jsonl files 1 inter-token gaps "
        "for a request of 3 tokens"
    ]


def test_a_gap_count_past_the_tokens_is_named(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(1.0, 1.0, 1.0, 1.0), total=14.0, emitted=3)])
    assert arm(tmp_path) == [
        "a raw trace S1_B1_L128_out32_T16_r0.jsonl files 4 inter-token gaps "
        "for a request of 3 tokens"
    ]


def test_a_single_token_request_files_no_gaps(tmp_path):
    _raw(tmp_path, requests=[_record(first=10.0, gaps=(), total=10.0, emitted=1)])
    assert arm(tmp_path) == []


def test_an_untimed_first_token_files_no_gaps_to_check(tmp_path):
    # S9 streams without timing a first token, so it records no gaps at all.
    _raw(
        tmp_path,
        name="S9_C1.jsonl",
        requests=[_record(first=None, gaps=(), total=2592.561, emitted=32)],
    )
    assert arm(tmp_path) == []


def test_an_unparsable_line_does_not_stop_the_file(tmp_path):
    directory = _raw(tmp_path, requests=[_record(total=11.0)])
    with (directory / "S1_B1_L128_out32_T16_r0.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")
    assert len(arm(tmp_path)) == 1


def test_every_bad_request_in_the_archive_is_named(tmp_path):
    _raw(
        tmp_path,
        requests=[
            _record(req_id=0, total=12.0),
            _record(req_id=1, total=11.0),
            _record(req_id=2, first=10.0, gaps=(1.0,), total=11.0, emitted=3),
        ],
    )
    _raw(
        tmp_path,
        name="S2_B8_L128_out32_T16_r0.jsonl",
        requests=[_record(total=12.5)],
    )
    messages = arm(tmp_path)
    assert len(messages) == 3
    assert sum(message.startswith("a raw trace S1_") for message in messages) == 2
    assert sum(message.startswith("a raw trace S2_") for message in messages) == 1


def test_the_checked_in_archive_adds_up(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = "    bad_request_spans_add_up = _request_spans_add_up_to_their_total_unbound(root)"
    assert text.count(wiring) == 1
    message = (
        '        (not bad_request_spans_add_up,\n'
        '         "a request\'s timings do not add up to the span it files: "\n'
        "         + \"; \".join(bad_request_spans_add_up)),"
    )
    assert text.count(message) == 1
