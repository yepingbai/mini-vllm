"""A189: a trace file's name must be the configuration it reports."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _summary(**kw):
    base = {"type": "summary", "scenario": "S1", "batch": 1, "prompt_len": 128,
            "output_len": 32, "threads": 16, "wall_s": 2.0}
    base.update(kw)
    return base


def _trace(summary=None):
    return [summary if summary is not None else _summary(),
            {"type": "request", "req_id": 1, "out_tokens": 32, "e2e_ms": 1.0}]


def _repo(tmp_path, traces=None, raw=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    if raw:
        d = repo / "benchmarks" / "results" / "raw"
        d.mkdir(parents=True)
        for name, records in (traces or {"S1_B1_L128_out32_T16_r0.jsonl": _trace()}).items():
            (d / name).write_text(
                "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_trace_filename(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_name_that_matches_its_summary_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_wrong_batch_in_the_name_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"S1_B8_L128_out32_T16_r0.jsonl": _trace()}))
    assert len(rep) == 1
    assert "A189-trace-filename" in rep[0]["check"]
    assert "batch=8" in rep[0]["msg"]


def test_a_wrong_prompt_length_in_the_name_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"S1_B1_L512_out32_T16_r0.jsonl": _trace()}))
    assert len(rep) == 1
    assert "prompt_len=512" in rep[0]["msg"]


def test_a_wrong_output_length_in_the_name_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"S1_B1_L128_out16_T16_r0.jsonl": _trace()}))
    assert len(rep) == 1
    assert "output_len=16" in rep[0]["msg"]


def test_a_wrong_thread_count_in_the_name_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"S1_B1_L128_out32_T8_r0.jsonl": _trace()}))
    assert len(rep) == 1
    assert "threads=8" in rep[0]["msg"]


def test_a_wrong_scenario_in_the_name_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"S2_B1_L128_out32_T16_r0.jsonl": _trace()}))
    assert len(rep) == 1
    assert "scenario='S2'" in rep[0]["msg"]


def test_a_variant_scenario_name_is_read(tmp_path):
    name = "S6off_B4_L512_out32_T16_r0.jsonl"
    rep, counts = _scan(_repo(tmp_path, {name: _trace(_summary(
        scenario="S6off", batch=4, prompt_len=512))}))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_variant_scenario_mismatch_is_reported(tmp_path):
    name = "S6off_B4_L512_out32_T16_r0.jsonl"
    rep, _ = _scan(_repo(tmp_path, {name: _trace(_summary(
        scenario="S6on", batch=4, prompt_len=512))}))
    assert len(rep) == 1
    assert "scenario='S6off'" in rep[0]["msg"]


def test_a_concurrency_name_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"S9_C8.jsonl": _trace(_summary(
        scenario="S9", batch=8))}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_concurrency_name_that_misses_the_batch_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"S9_C8.jsonl": _trace(_summary(
        scenario="S9", batch=1))}))
    assert len(rep) == 1
    assert "batch=8" in rep[0]["msg"]


def test_a_name_outside_the_convention_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"whatever.jsonl": _trace()}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_repo_without_raw_traces_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw=False))
    assert rep == []
    assert counts == [0, 0, 0]
