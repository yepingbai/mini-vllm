"""A43: a bundle's metrics.csv must say what its own numbers are."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROWS = [
    # case,label,unit,baseline,candidate,ratio_vs_baseline,note
    ("decode_b1", "B1 decode", "tok/s", "12.34", "12.51", "1.0138"),
    ("decode_b8", "B8 decode", "tok/s", "78.90", "80.02", "1.0142"),
    ("prefill_512", "prefill 512 TTFT", "ms", "41.20", "40.55", "1.0160"),
]


def _scan(tmp_path, mutate=None):
    base = tmp_path / "repo" / "benchmarks"
    gates = base / "results" / "gates"
    ledger = base / "ledger"
    vdir = base / "results" / "versions" / "v001"
    for d in (gates, ledger, vdir):
        d.mkdir(parents=True)
    (ledger / "200001.json").write_text(json.dumps(
        {"run_id": "200001", "created_at": "2026-12-01T00:00:00+0800",
         "decision": "accepted", "perf_index": 1.0147}))
    lines = ["case,label,unit,baseline,candidate,ratio_vs_baseline,note"]
    for case, label, unit, b, c, ratio in ROWS:
        note = ("lower_is_better" if case == "prefill_512" else "higher_is_better")
        row = {"case": case, "label": label, "unit": unit, "baseline": b,
               "candidate": c, "ratio_vs_baseline": ratio, "note": note}
        if mutate:
            mutate(row)
        lines.append(",".join(row[k] for k in
                             ("case", "label", "unit", "baseline", "candidate",
                              "ratio_vs_baseline", "note")))
    (vdir / "metrics.csv").write_text("\n".join(lines) + "\n")
    rep, counts = [], []
    ce.check_version_metrics_identity(rep, [str(gates)], counts)
    return rep, counts


def test_a_bundle_that_names_its_cases_correctly_passes(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 9, 9, 0]


def test_a_latency_row_told_to_be_read_as_higher_is_caught(tmp_path):
    def flip(row):
        if row["case"] == "prefill_512":
            row["note"] = "higher_is_better"

    rep, counts = _scan(tmp_path, flip)
    assert counts == [1, 9, 8, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A43-metrics-identity-drift"
    assert "prefill_512.note" in rep[0]["msg"]


def test_a_throughput_column_relabelled_as_latency_is_caught(tmp_path):
    def relabel(row):
        if row["case"] == "decode_b8":
            row["unit"] = "ms"

    rep, counts = _scan(tmp_path, relabel)
    assert counts == [1, 9, 8, 0]
    assert "decode_b8.unit" in rep[0]["msg"]


def test_a_case_the_arm_does_not_know_is_unreadable_not_passing(tmp_path):
    def rename(row):
        if row["case"] == "decode_b8":
            row["case"] = "decode_b16"

    rep, counts = _scan(tmp_path, rename)
    assert rep == []
    assert counts == [0, 0, 0, 1]
