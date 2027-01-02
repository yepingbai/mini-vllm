"""Tests for the arm that cache occupancy is per request under one shape.

Raw traces file the peak fraction of the key-value cache they held.  Under one
scenario and prompt/output shape every request occupies the same pages, so the
peak divided by the request count is one number.  The arm under test compares
that share across traces of the same shape.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_cache_occupancy_is_per_request_under_one_shape_unbound"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_cache_share", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _summary(**overrides):
    entry = {
        "type": "summary",
        "scenario": "S2",
        "prompt_len": 128,
        "output_len": 32,
        "n_requests": 1,
        "kv_usage_peak": 0.039,
    }
    entry.update(overrides)
    return entry


def _raw(root, name, summary):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(json.dumps(summary) + "\n", encoding="utf-8")
    return directory


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    assert arm(tmp_path) == []


def test_an_empty_raw_directory_is_left_alone(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "raw").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_one_trace_has_nothing_to_disagree_with(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    assert arm(tmp_path) == []


def test_a_batch_of_eight_holding_eight_times_the_share_passes(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    _raw(
        tmp_path,
        "S2_B8_L128_out32_T16_r0.jsonl",
        _summary(n_requests=8, kv_usage_peak=0.312),
    )
    assert arm(tmp_path) == []


def test_a_share_scaled_with_the_batch_is_named(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    _raw(
        tmp_path,
        "S2_B8_L128_out32_T16_r0.jsonl",
        _summary(n_requests=8, kv_usage_peak=0.5),
    )
    assert arm(tmp_path) == [
        "a raw trace S2_B8_L128_out32_T16_r0.jsonl holds 0.0625 of the cache per "
        "request under S2/128/32, but S2_B1_L128_out32_T16_r0.jsonl under the same "
        "shape holds 0.0390"
    ]


def test_a_different_shape_is_its_own_scale(tmp_path):
    _raw(tmp_path, "S3_B1_L128_out32_T16_r0.jsonl", _summary(scenario="S3"))
    _raw(
        tmp_path,
        "S3_B1_L512_out32_T16_r0.jsonl",
        _summary(scenario="S3", prompt_len=512, kv_usage_peak=0.133),
    )
    assert arm(tmp_path) == []


def test_a_different_scenario_is_its_own_scale(tmp_path):
    _raw(tmp_path, "S2_B4_L512_out32_T16_r0.jsonl", _summary(n_requests=4, kv_usage_peak=0.531))
    _raw(
        tmp_path,
        "S6on_B4_L512_out32_T16_r0.jsonl",
        _summary(scenario="S6on", prompt_len=512, n_requests=4, kv_usage_peak=0.18),
    )
    assert arm(tmp_path) == []


def test_a_full_cache_is_a_ceiling_not_a_share(tmp_path):
    # S8 saturates at 1.0 at every batch, so it carries no per-request reading.
    _raw(tmp_path, "S8_B8_L512_out32_T16_r0.jsonl", _summary(scenario="S8", prompt_len=512, n_requests=8, kv_usage_peak=1.0))
    _raw(tmp_path, "S8_B32_L512_out32_T16_r0.jsonl", _summary(scenario="S8", prompt_len=512, n_requests=32, kv_usage_peak=1.0))
    assert arm(tmp_path) == []


def test_an_uncached_trace_is_left_alone(tmp_path):
    _raw(tmp_path, "S9_C1.jsonl", _summary(scenario="S9", n_requests=1, kv_usage_peak=0.0))
    _raw(tmp_path, "S9_C8.jsonl", _summary(scenario="S9", n_requests=8, kv_usage_peak=0.0))
    assert arm(tmp_path) == []


def test_a_missing_peak_is_left_alone(tmp_path):
    summary = _summary()
    summary.pop("kv_usage_peak")
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", summary)
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(n_requests=8, kv_usage_peak=0.5))
    assert arm(tmp_path) == []


def test_a_non_positive_request_count_is_left_alone(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary(n_requests=0))
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(n_requests=8, kv_usage_peak=0.5))
    assert arm(tmp_path) == []


def test_a_non_numeric_peak_is_left_alone(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary(kv_usage_peak="0.039"))
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(n_requests=8, kv_usage_peak=0.5))
    assert arm(tmp_path) == []


def test_two_percent_of_slack_is_tolerated(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    _raw(
        tmp_path,
        "S2_B8_L128_out32_T16_r0.jsonl",
        _summary(n_requests=8, kv_usage_peak=0.312 * 1.015),
    )
    assert arm(tmp_path) == []


def test_a_difference_past_two_percent_is_named(tmp_path):
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    _raw(
        tmp_path,
        "S2_B8_L128_out32_T16_r0.jsonl",
        _summary(n_requests=8, kv_usage_peak=0.312 * 1.03),
    )
    assert len(arm(tmp_path)) == 1


def test_the_first_trace_of_a_shape_is_the_reference(tmp_path):
    _raw(tmp_path, "S2_B2_L128_out32_T16_r0.jsonl", _summary(n_requests=2, kv_usage_peak=0.078))
    _raw(
        tmp_path,
        "S2_B8_L128_out32_T16_r0.jsonl",
        _summary(n_requests=8, kv_usage_peak=0.5),
    )
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert messages[0].startswith("a raw trace S2_B8_L128_out32_T16_r0.jsonl holds 0.0625")
    assert "but S2_B2_L128_out32_T16_r0.jsonl under the same shape holds 0.0390" in messages[0]


def test_the_first_summary_of_a_file_is_the_one_read(tmp_path):
    directory = Path(tmp_path) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True)
    lines = [json.dumps(_summary()), json.dumps(_summary(n_requests=8, kv_usage_peak=0.5))]
    (directory / "S2_B1_L128_out32_T16_r0.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(n_requests=8, kv_usage_peak=0.312))
    assert arm(tmp_path) == []


def test_an_unparsable_line_does_not_stop_the_file(tmp_path):
    directory = _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    with (directory / "S2_B1_L128_out32_T16_r0.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(n_requests=8, kv_usage_peak=0.5))
    assert len(arm(tmp_path)) == 1


def test_every_bad_trace_in_the_archive_is_named(tmp_path):
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary(scenario="S1"))
    _raw(tmp_path, "S1_B8_L128_out32_T16_r0.jsonl", _summary(scenario="S1", n_requests=8, kv_usage_peak=0.5))
    _raw(tmp_path, "S2_B1_L128_out32_T16_r0.jsonl", _summary())
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(n_requests=8, kv_usage_peak=0.4))
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert sum(message.startswith("a raw trace S1_") for message in messages) == 1
    assert sum(message.startswith("a raw trace S2_") for message in messages) == 1


def test_the_checked_in_archive_holds_one_share_per_shape(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_cache_occupancy_is_per_request = "
        "_cache_occupancy_is_per_request_under_one_shape_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        '        (not bad_cache_occupancy_is_per_request,\n'
        '         "a trace\'s cache share is not its siblings\' share under one shape: "\n'
        "         + \"; \".join(bad_cache_occupancy_is_per_request)),"
    )
    assert text.count(message) == 1
