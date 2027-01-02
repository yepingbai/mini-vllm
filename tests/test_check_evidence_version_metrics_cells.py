"""A211 -- a snapshot bundle's metrics.csv must print its own ledger numbers."""

import csv
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

CASES = [("decode_b1", "primary_tok_s", 15.0944, 15.9362),
         ("decode_b8", "decode_tok_s", 80.3032, 78.7644),
         ("prefill_512", "ttft_p50_ms", 1157.4533, 901.6267)]
HEAD = ["case", "label", "unit", "baseline", "candidate", "ratio_vs_baseline", "note"]


def _row(case, base, cand, note="higher_is_better"):
    field = [c for c in CASES if c[0] == case]
    label = {"decode_b1": "B1 decode", "decode_b8": "B8 decode",
             "prefill_512": "prefill 512 TTFT"}.get(case, case)
    unit = "ms" if case == "prefill_512" else "tok/s"
    ratio = float(cand) / float(base) if note == "higher_is_better" else float(base) / float(cand)
    return [case, label, unit, base, cand, "%.4f" % ratio, note]


def _rows(overrides=None):
    overrides = overrides or {}
    out = []
    for case, _field, base, cand in CASES:
        b, c = overrides.get(case, (base, cand))
        out.append(_row(case, b, c))
    return out


def _bundle(tmp_path, rows=None, metrics=None, name="v001", csvfile=True, ledger=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else _rows()
    if csvfile:
        with open(vdir / "metrics.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(HEAD)
            w.writerows(rows)
    if metrics is None:
        metrics = {case: {"baseline": {field: base}, "candidate": {field: cand}}
                   for case, field, base, cand in CASES}
    if ledger:
        (vdir / "ledger.jsonl").write_text(json.dumps({"metrics": metrics}), encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_metrics_cells(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_csv_that_is_its_row_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_drifted_baseline_fires(tmp_path):
    _bundle(tmp_path, rows=_rows({"decode_b1": ("15.0945", "15.9362")}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert rep[0]["check"] == "A211-metrics-cells"
    assert rep[0]["level"] == "WARN"
    assert "decode_b1 baseline prints '15.0945' but the row holds '15.0944'" in rep[0]["msg"]


def test_a_drifted_candidate_fires(tmp_path):
    _bundle(tmp_path, rows=_rows({"decode_b1": ("15.0944", "15.9363")}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "decode_b1 candidate prints '15.9363' but the row holds '15.9362'" in rep[0]["msg"]


def test_rounding_at_the_fourth_decimal_is_not_drift(tmp_path):
    metrics = {case: {"baseline": {field: base + 0.00004}, "candidate": {field: cand - 0.00004}}
               for case, field, base, cand in CASES}
    _bundle(tmp_path, metrics=metrics)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_fifth_decimal_is_drift(tmp_path):
    _bundle(tmp_path, rows=_rows({"decode_b1": ("15.09440", "15.9362")}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 1]
    assert "decode_b1 baseline prints '15.09440' but the row holds '15.0944'" in rep[0]["msg"]


def test_a_case_the_row_does_not_carry_is_skipped(tmp_path):
    _bundle(tmp_path, rows=[_row("decode_zzz", "1.0000", "2.0000")])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_case_with_no_metric_block_is_skipped(tmp_path):
    metrics = {case: {"baseline": {field: base}, "candidate": {field: cand}}
               for case, field, base, cand in CASES[:2]}
    _bundle(tmp_path, metrics=metrics)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 4, 0]


def test_a_bundle_without_a_csv_is_skipped(tmp_path):
    _bundle(tmp_path, csvfile=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_ledger_copy_is_skipped(tmp_path):
    _bundle(tmp_path, ledger=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_boolean_in_the_row_is_not_a_number(tmp_path):
    metrics = {case: {"baseline": {field: True}, "candidate": {field: cand}}
               for case, field, base, cand in CASES}
    _bundle(tmp_path, metrics=metrics)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 3, 0]


def test_every_drifting_cell_is_counted_and_five_are_named(tmp_path):
    _bundle(tmp_path, rows=[_row(case, "1.0000", "9.0000") for case, _f, _b, _c in CASES])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 6, 6]
    assert len(rep) == 1
    assert rep[0]["msg"].count("the row holds") == 5


def test_two_bundles_accumulate(tmp_path):
    _bundle(tmp_path, name="v001")
    _bundle(tmp_path, name="v002")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 12, 12, 0]
