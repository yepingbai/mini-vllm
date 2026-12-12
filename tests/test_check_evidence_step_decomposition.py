"""A186: a trace's step record must be the sum of the phases it reports."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _step(schedule=100.0, forward=200.0, post=0.0, total=None, **kw):
    entry = {"schedule_ms": schedule, "forward_ms": forward, "postprocess_ms": post,
             "step_ms": schedule + forward + post if total is None else total,
             "is_prefill": kw.pop("is_prefill", True), "n_seqs": 1, "n_tokens": 128}
    entry.update(kw)
    return entry


def _summary(**kw):
    base = {"type": "summary", "scenario": "S1", "wall_s": 2.0, "n_requests": 1}
    base.update(kw)
    return base


def _trace(steps=None, summary="default"):
    records = [summary if summary != "default" else _summary()]
    if records[0] is not None:
        pass
    body = [r for r in records if r is not None]
    body.append({"type": "steps", "steps": _two_steps() if steps is None else steps})
    return body


def _two_steps():
    return [_step(), _step(schedule=10.0, forward=89.5, post=0.5, is_prefill=False)]


def _repo(tmp_path, traces=None, raw=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    if raw:
        d = repo / "benchmarks" / "results" / "raw"
        d.mkdir(parents=True)
        for name, records in (traces or {"T.jsonl": _trace()}).items():
            (d / name).write_text(
                "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_step_decomposition(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_faithful_timeline_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_step_whose_total_is_not_its_parts_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace([_step(total=999.0)])}))
    assert len(rep) == 1
    assert "A186-step-decomposition" in rep[0]["check"]
    assert "step_ms=999.0" in rep[0]["msg"]


def test_the_report_names_the_three_phases(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace([_step(total=999.0)])}))
    assert "schedule_ms=100.0" in rep[0]["msg"]
    assert "forward_ms=200.0" in rep[0]["msg"]
    assert "postprocess_ms=0.0" in rep[0]["msg"]


def test_a_step_missing_a_phase_is_skipped_not_accused(tmp_path):
    broken = {"schedule_ms": 1.0, "forward_ms": 2.0, "step_ms": 3.0}
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace([broken, _step()])}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_timeline_longer_than_the_run_is_reported(tmp_path):
    slow = [_step(total=5000.0, schedule=4000.0, forward=1000.0)]
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(slow)}))
    assert len(rep) == 1
    assert "wall_s=2.0" in rep[0]["msg"]


def test_a_trace_without_a_summary_still_checks_the_steps(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(summary=None)}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_trace_without_steps_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": [_summary()]}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_float_noise_inside_the_printed_digit_is_clean(tmp_path):
    steps = [_step(total=300.0004, schedule=100.0, forward=200.0, post=0.0)]
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(steps)}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_step_without_a_numeric_total_is_skipped(tmp_path):
    steps = [dict(_step(), step_ms="300")]
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(steps)}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_timeline_of_unreadable_steps_reports_nothing(tmp_path):
    steps = [{"step_ms": 1.0}, {"schedule_ms": 1.0}]
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(steps)}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_two_traces_accumulate(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.jsonl": _trace(), "B.jsonl": _trace()}))
    assert rep == []
    assert counts == [2, 6, 0]


def test_a_repo_without_raw_traces_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw=False))
    assert rep == []
    assert counts == [0, 0, 0]
