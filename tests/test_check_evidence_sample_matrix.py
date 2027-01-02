"""A76: a row's sample matrix must hold the draws its own design describes."""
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


def _metrics(cases=CASES, n=8, sides=("baseline", "candidate")):
    out = {}
    for case in cases:
        out[case] = {}
        for side in sides:
            out[case][side] = {"primary_tok_s_values": [80.0] * n}
    return out


def _row(run_id, cases=CASES, n=8, reps=1, rounds=4, metrics=None):
    return {
        "run_id": run_id,
        "config": {"cases": list(cases), "reps": reps},
        "rounds": [{"round": i + 1} for i in range(rounds)],
        "metrics": _metrics(cases, n) if metrics is None else metrics,
    }


def _scan(ledger):
    rep, counts = [], []
    ce.check_sample_matrix(rep, [str(ledger)], counts)
    return rep, counts


def test_a_matrix_that_matches_the_design_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000")}))
    assert rep == []
    assert counts == [1, 7, 0]


def test_a_case_measured_but_not_declared_is_flagged(tmp_path):
    row = _row("120000")
    row["metrics"]["decode_b4"] = {"baseline": {"primary_tok_s_values": [1.0] * 8},
                                  "candidate": {"primary_tok_s_values": [1.0] * 8}}
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert len(rep) == 1
    assert rep[0]["check"] == "A76-sample-matrix-drift"
    assert "decode_b4" in rep[0]["msg"]
    assert counts == [1, 9, 1]


def test_a_declared_case_never_measured_is_flagged(tmp_path):
    row = _row("120000", cases=CASES + ["decode_b16"],
               metrics=_metrics())
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert len(rep) == 1
    assert "decode_b16" in rep[0]["msg"]
    assert counts == [1, 7, 1]


def test_a_vector_that_lost_passes_is_flagged(tmp_path):
    row = _row("120000")
    row["metrics"]["decode_b8"]["candidate"]["primary_tok_s_values"] = [80.0] * 5
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert len(rep) == 1
    assert "5 sample(s)" in rep[0]["msg"] and "8" in rep[0]["msg"]
    assert counts == [1, 7, 1]


def test_a_vector_with_an_extra_pass_is_flagged(tmp_path):
    row = _row("120000")
    row["metrics"]["prefill_512"]["baseline"]["primary_tok_s_values"] = [80.0] * 9
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert len(rep) == 1
    assert "9 sample(s)" in rep[0]["msg"]
    assert counts == [1, 7, 1]


def test_the_round_rows_decide_the_expected_count(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", n=6, rounds=3)}))
    assert rep == []
    assert counts == [1, 7, 0]


def test_reps_multiply_the_expected_count(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"120000": _row("120000", n=16, reps=2)}))
    assert rep == []
    assert counts == [1, 7, 0]


def test_a_row_recording_only_the_cases_compares_only_those(tmp_path):
    row = _row("120000")
    row["config"].pop("reps")
    row["rounds"] = []
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_row_recording_only_the_design_compares_only_the_vectors(tmp_path):
    row = _row("120000")
    row["config"].pop("cases")
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert rep == []
    assert counts == [1, 6, 0]


def test_a_legacy_row_without_a_design_is_skipped(tmp_path):
    row = {"run_id": "120000", "metrics": _metrics()}
    rep, counts = _scan(_repo(tmp_path, {"120000": row}))
    assert rep == []
    assert counts == [0, 0, 0]
