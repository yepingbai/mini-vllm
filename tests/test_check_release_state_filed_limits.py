"""Tests for the arm that a run's filed limits admit every trace it ran.

``env.json`` records the engine's ceilings; ``raw/*.jsonl`` records what was
served.  The arm under test reads the second back against the first.
"""

import importlib.util
import json
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
ARM = "_filed_limits_cover_every_trace_unbound"


def _module():
    spec = importlib.util.spec_from_file_location("check_release_state_filed_limits", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm(root) -> list[str]:
    return getattr(_module(), ARM)(Path(root))


def _env(root, **extra):
    entry = {"max_model_len": 2304, "max_num_seqs": 32}
    entry.update(extra)
    probe = Path(root) / "benchmarks" / "results" / "env.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text(json.dumps({"extra": entry}), encoding="utf-8")
    return probe


def _summary(**overrides):
    entry = {"type": "summary", "scenario": "S1", "prompt_len": 128, "output_len": 32, "batch": 1}
    entry.update(overrides)
    return entry


def _raw(root, name, summary):
    directory = Path(root) / "benchmarks" / "results" / "raw"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(json.dumps(summary) + "\n", encoding="utf-8")
    return directory


def test_an_archive_with_no_env_is_left_alone(tmp_path):
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary())
    assert arm(tmp_path) == []


def test_an_archive_with_no_raw_directory_is_left_alone(tmp_path):
    _env(tmp_path)
    assert arm(tmp_path) == []


def test_an_env_without_limits_is_left_alone(tmp_path):
    probe = Path(tmp_path) / "benchmarks" / "results" / "env.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text(json.dumps({"extra": {}}), encoding="utf-8")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary())
    assert arm(tmp_path) == []


def test_an_unparsable_env_does_not_raise(tmp_path):
    probe = Path(tmp_path) / "benchmarks" / "results" / "env.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text("{not json", encoding="utf-8")
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary())
    assert arm(tmp_path) == []


def test_a_trace_inside_the_limits_is_left_alone(tmp_path):
    _env(tmp_path)
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", _summary())
    assert arm(tmp_path) == []


def test_a_trace_exactly_on_the_context_limit_is_left_alone(tmp_path):
    _env(tmp_path, max_model_len=2080)
    _raw(tmp_path, "S3_B1_L2048_out32_T16_r0.jsonl", _summary(prompt_len=2048, output_len=32))
    assert arm(tmp_path) == []


def test_a_trace_past_the_context_limit_is_named(tmp_path):
    _env(tmp_path, max_model_len=1024)
    _raw(tmp_path, "S3_B1_L2048_out32_T16_r0.jsonl", _summary(prompt_len=2048, output_len=32))
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "max_model_len=1024" in messages[0]
    assert "S3_B1_L2048_out32_T16_r0.jsonl" in messages[0]
    assert "prompt plus output of 2080" in messages[0]


def test_a_trace_exactly_on_the_sequence_limit_is_left_alone(tmp_path):
    _env(tmp_path, max_num_seqs=32)
    _raw(tmp_path, "S8_B32_L512_out32_T16_r0.jsonl", _summary(prompt_len=512, batch=32))
    assert arm(tmp_path) == []


def test_a_trace_past_the_sequence_limit_is_named(tmp_path):
    _env(tmp_path, max_num_seqs=16)
    _raw(tmp_path, "S8_B32_L512_out32_T16_r0.jsonl", _summary(prompt_len=512, batch=32))
    messages = arm(tmp_path)
    assert len(messages) == 1
    assert "max_num_seqs=16" in messages[0]
    assert "batch of 32" in messages[0]


def test_both_limits_are_reported_for_one_trace(tmp_path):
    _env(tmp_path, max_model_len=256, max_num_seqs=1)
    _raw(tmp_path, "S8_B32_L512_out32_T16_r0.jsonl", _summary(prompt_len=512, batch=32))
    messages = arm(tmp_path)
    assert len(messages) == 2
    assert sum("max_model_len" in message for message in messages) == 1
    assert sum("max_num_seqs" in message for message in messages) == 1


def test_every_trace_past_a_limit_is_named(tmp_path):
    _env(tmp_path, max_num_seqs=4)
    _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(batch=8))
    _raw(tmp_path, "S2_B16_L128_out32_T16_r0.jsonl", _summary(batch=16))
    _raw(tmp_path, "S2_B2_L128_out32_T16_r0.jsonl", _summary(batch=2))
    assert len(arm(tmp_path)) == 2


def test_a_trace_without_a_summary_record_is_skipped(tmp_path):
    _env(tmp_path, max_num_seqs=1)
    directory = _raw(tmp_path, "S8_B32_L512_out32_T16_r0.jsonl", _summary(batch=2))
    (directory / "S8_B32_L512_out32_T16_r1.jsonl").write_text('{"type": "request"}\n', encoding="utf-8")
    assert len(arm(tmp_path)) == 1


def test_a_summary_without_a_prompt_length_is_skipped(tmp_path):
    _env(tmp_path, max_model_len=16)
    summary = _summary()
    del summary["prompt_len"]
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", summary)
    assert arm(tmp_path) == []


def test_a_summary_without_a_batch_is_skipped(tmp_path):
    _env(tmp_path, max_num_seqs=1)
    summary = _summary()
    del summary["batch"]
    _raw(tmp_path, "S1_B1_L128_out32_T16_r0.jsonl", summary)
    assert arm(tmp_path) == []


def test_a_boolean_limit_is_not_a_limit(tmp_path):
    _env(tmp_path, max_num_seqs=True, max_model_len=True)
    _raw(tmp_path, "S8_B32_L512_out32_T16_r0.jsonl", _summary(batch=32))
    assert arm(tmp_path) == []


def test_an_unparsable_line_does_not_stop_the_file(tmp_path):
    _env(tmp_path, max_num_seqs=4)
    directory = _raw(tmp_path, "S2_B8_L128_out32_T16_r0.jsonl", _summary(batch=8))
    (directory / "S2_B8_L128_out32_T16_r0.jsonl").write_text(
        "{not json\n" + json.dumps(_summary(batch=8)) + "\n", encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 1


def test_only_the_filed_limits_checked_are_the_ones_that_exist(tmp_path):
    _env(tmp_path, max_num_seqs=4)
    _raw(tmp_path, "S3_B1_L2048_out32_T16_r0.jsonl", _summary(prompt_len=2048, output_len=32, batch=2))
    assert arm(tmp_path) == []


def test_the_checked_in_archive_fits_its_limits(tmp_path):
    assert arm(MODULE_PATH.parents[1]) == []


def test_the_check_is_wired_into_the_problem_list(tmp_path):
    text = MODULE_PATH.read_text(encoding="utf-8")
    wiring = (
        "    bad_filed_limits_cover_every_trace = "
        "_filed_limits_cover_every_trace_unbound(root)"
    )
    assert text.count(wiring) == 1
    message = (
        "        (not bad_filed_limits_cover_every_trace,\n"
        '         "a run\'s filed limits do not cover the traces it ran: "\n'
        "         + \"; \".join(bad_filed_limits_cover_every_trace)),"
    )
    assert text.count(message) == 1
