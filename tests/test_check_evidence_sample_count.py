"""A79: the pass count a row publishes must be the number of samples it keeps."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ["decode_b8", "decode_b1", "prefill_512"]


def _repo(tmp_path, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, row in (rows or {}).items():
        (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _arm(values, samples=None):
    return {"primary_tok_s_values": list(values),
            "samples": len(values) if samples is None else samples}


def _metrics(values=(100.0, 200.0, 300.0)):
    return {case: {"baseline": _arm(values), "candidate": _arm(values)}
            for case in CASES}


def _row(run_id, values=(100.0, 200.0, 300.0), metrics=None):
    return {"run_id": run_id,
            "metrics": _metrics(values) if metrics is None else metrics}


def _scan(ledger):
    rep, counts = [], []
    ce.check_sample_count(rep, [str(ledger)], counts)
    return rep, counts


def test_a_count_of_the_stored_samples_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000")}))
    assert rep == []
    assert counts == [1, 6, 0]


def test_an_eight_pass_draw_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", (1.0,) * 8)}))
    assert rep == []
    assert counts == [1, 6, 0]


def test_a_count_its_vector_does_not_support_is_flagged(tmp_path):
    metrics = _metrics()
    metrics["prefill_512"]["candidate"]["samples"] = 8
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", metrics=metrics)}))
    assert len(rep) == 1
    assert rep[0]["check"] == "A79-sample-count-drift"
    assert rep[0]["level"] == "WARN"
    assert "prefill_512" in rep[0]["msg"] and "samples=8" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_a_side_without_a_vector_is_skipped(tmp_path):
    metrics = _metrics()
    del metrics["decode_b8"]["baseline"]["primary_tok_s_values"]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", metrics=metrics)}))
    assert rep == []
    assert counts == [1, 5, 0]


def test_a_vector_without_a_count_is_skipped(tmp_path):
    metrics = _metrics()
    del metrics["decode_b1"]["candidate"]["samples"]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", metrics=metrics)}))
    assert rep == []
    assert counts == [1, 5, 0]


def test_an_empty_vector_is_flagged_not_skipped(tmp_path):
    # A count with no samples under it is the drift this arm exists for, so an
    # empty vector is counted (0 kept) rather than skipped: only a *missing*
    # vector is unjudgeable.
    metrics = _metrics()
    metrics["prefill_512"]["baseline"]["primary_tok_s_values"] = []
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", metrics=metrics)}))
    assert len(rep) == 1
    assert "keeps 0 primary_tok_s_values" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_a_short_vector_is_counted_not_guessed(tmp_path):
    metrics = _metrics()
    metrics["decode_b8"]["candidate"]["primary_tok_s_values"] = [100.0]
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", metrics=metrics)}))
    assert len(rep) == 1
    assert "keeps 1 primary_tok_s_values" in rep[0]["msg"]
    assert counts == [1, 6, 1]


def test_a_row_without_metrics_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": {"run_id": "120000"}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_rows_are_each_counted_once(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000"),
                                         "130000": _row("130000")}))
    assert rep == []
    assert counts == [2, 12, 0]
