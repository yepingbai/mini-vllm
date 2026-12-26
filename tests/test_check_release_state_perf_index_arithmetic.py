"""A row's ``perf_index`` must be the geometric mean of its own three ratios.

93 rows state the index and the three token-rate pairs it was computed from; all
93 agree within 2.2e-4, and the tolerance is 1e-3.  The pins hold an honest row
green and an index that no combination of its own measurements produces red.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

CASES = ("decode_b1", "decode_b8", "prefill_512")


def _row(root, run, index, pairs):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"perf_index": index, "metrics": pairs}))


def _metrics(*rates):
    """rates: (baseline, candidate) per case, in CASES order."""
    return {
        case: {
            "baseline": {"primary_tok_s": low},
            "candidate": {"primary_tok_s": high},
        }
        for case, (low, high) in zip(CASES, rates)
    }


def _mean(rates):
    product = 1.0
    for low, high in rates:
        product *= high / low
    return product ** (1.0 / 3.0)


def test_an_honest_row_is_green(tmp_path):
    rates = ((16.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    _row(tmp_path, "120000", _mean(rates), _metrics(*rates))
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_an_index_its_components_do_not_produce_is_red(tmp_path):
    rates = ((16.0, 16.0), (80.0, 80.0), (900.0, 900.0))
    _row(tmp_path, "120001", 1.03, _metrics(*rates))
    bad = crs._perf_index_arithmetic_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("120001:")


def test_the_text_names_both_values(tmp_path):
    rates = ((16.0, 16.0), (80.0, 80.0), (900.0, 900.0))
    _row(tmp_path, "120002", 1.03, _metrics(*rates))
    text = crs._perf_index_arithmetic_unbound(tmp_path)[0]
    assert "1.030000" in text and "1.000000" in text


def test_a_null_metrics_block_is_not_judged(tmp_path):
    _row(tmp_path, "120003", 1.03, None)
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_an_empty_metrics_block_is_not_judged(tmp_path):
    _row(tmp_path, "120004", 1.03, {})
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_row_without_an_index_is_not_judged(tmp_path):
    rates = ((16.0, 16.0), (80.0, 80.0), (900.0, 900.0))
    _row(tmp_path, "120005", None, _metrics(*rates))
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_missing_case_is_not_judged(tmp_path):
    pairs = _metrics((16.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    del pairs["prefill_512"]
    _row(tmp_path, "120006", 1.03, pairs)
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_non_numeric_rate_is_not_judged(tmp_path):
    pairs = _metrics((16.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    pairs["decode_b8"]["candidate"]["primary_tok_s"] = "n/a"
    _row(tmp_path, "120007", 1.03, pairs)
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_boolean_rate_is_not_judged(tmp_path):
    pairs = _metrics((16.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    pairs["decode_b1"]["baseline"]["primary_tok_s"] = True
    _row(tmp_path, "120008", 1.03, pairs)
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_zero_baseline_is_not_judged(tmp_path):
    rates = ((0.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    _row(tmp_path, "120009", 1.03, _metrics(*rates))
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_rounding_gap_inside_the_tolerance_is_green(tmp_path):
    rates = ((16.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    _row(tmp_path, "120010", _mean(rates) + 5e-4, _metrics(*rates))
    assert crs._perf_index_arithmetic_unbound(tmp_path) == []


def test_a_gap_past_the_tolerance_is_red(tmp_path):
    rates = ((16.0, 17.0), (80.0, 82.0), (900.0, 910.0))
    _row(tmp_path, "120011", _mean(rates) + 2e-3, _metrics(*rates))
    assert len(crs._perf_index_arithmetic_unbound(tmp_path)) == 1


def test_the_real_archive_is_green():
    assert crs._perf_index_arithmetic_unbound(ROOT) == []


def test_the_archive_population_is_the_measured_one():
    judged = 0
    for path in (ROOT / "benchmarks/ledger").glob("*.json"):
        row = json.loads(path.read_text())
        if not isinstance(row, dict) or not isinstance(row.get("metrics"), dict):
            continue
        if not isinstance(row.get("perf_index"), (int, float)):
            continue
        if all(case in row["metrics"] for case in CASES):
            judged += 1
    assert judged >= 93


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_perf_arithmetic" in source
