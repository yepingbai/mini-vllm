"""A headline perf_index must follow from the case ratios beside it.

Measured: 93 rows carry both a numeric perf_index and all three cases with both
sides, and all 93 agree with the recomputation to within 2.3e-4 relative.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _cases(b1=1.0, b8=1.0, pre=1.0):
    return {"decode_b1": {"baseline": {"primary_tok_s": 100.0},
                          "candidate": {"primary_tok_s": 100.0 * b1}},
            "decode_b8": {"baseline": {"primary_tok_s": 800.0},
                          "candidate": {"primary_tok_s": 800.0 * b8}},
            "prefill_512": {"baseline": {"primary_tok_s": 2000.0},
                            "candidate": {"primary_tok_s": 2000.0 * pre}}}


def _row(root, run, perf, metrics=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "perf_index": perf,
            "metrics": _cases() if metrics is None else metrics}
    (ledger / f"{run}.json").write_text(json.dumps(body))


def test_a_headline_that_follows_its_cases_is_green(tmp_path):
    _row(tmp_path, "210000", 1.03, _cases(1.02, 1.05, 1.02))
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_headline_above_its_cases_is_red(tmp_path):
    _row(tmp_path, "210001", 1.06, _cases(1.0, 1.0, 1.0))
    bad = crs._perf_index_ratios_unbound(tmp_path)
    assert len(bad) == 1 and "210001" in bad[0]


def test_a_headline_below_its_cases_is_red(tmp_path):
    _row(tmp_path, "210002", 0.90, _cases(1.02, 1.03, 1.01))
    bad = crs._perf_index_ratios_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_rounding_at_the_fourth_decimal_is_tolerated(tmp_path):
    _row(tmp_path, "210003", 1.02 * 1.0002, _cases(1.02, 1.02, 1.02))
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_gap_past_one_per_mille_is_red(tmp_path):
    _row(tmp_path, "210004", 1.02 * 1.002, _cases(1.02, 1.02, 1.02))
    bad = crs._perf_index_ratios_unbound(tmp_path)
    assert len(bad) == 1 and "210004" in bad[0]


def test_the_text_names_the_headline_word(tmp_path):
    _row(tmp_path, "210005", 1.10, _cases(1.0, 1.0, 1.0))
    bad = crs._perf_index_ratios_unbound(tmp_path)[0]
    assert "perf_index" in bad


def test_the_text_carries_both_numbers(tmp_path):
    _row(tmp_path, "210006", 1.10, _cases(1.0, 1.0, 1.0))
    bad = crs._perf_index_ratios_unbound(tmp_path)[0]
    assert "1.1" in bad and "1.0" in bad


def test_a_row_without_a_headline_is_not_judged(tmp_path):
    _row(tmp_path, "210007", None, _cases(1.0, 1.0, 1.0))
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_row_missing_a_case_is_not_judged(tmp_path):
    metrics = _cases(1.0, 1.0, 1.0)
    del metrics["prefill_512"]
    _row(tmp_path, "210008", 1.20, metrics)
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_row_missing_a_side_is_not_judged(tmp_path):
    metrics = _cases(1.0, 1.0, 1.0)
    del metrics["decode_b8"]["candidate"]
    _row(tmp_path, "210009", 1.20, metrics)
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_non_positive_throughput_is_not_judged(tmp_path):
    metrics = _cases(1.0, 1.0, 1.0)
    metrics["decode_b1"]["candidate"]["primary_tok_s"] = 0.0
    _row(tmp_path, "210010", 1.20, metrics)
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_boolean_headline_is_not_judged(tmp_path):
    _row(tmp_path, "210011", True, _cases(1.0, 1.0, 1.0))
    assert crs._perf_index_ratios_unbound(tmp_path) == []


def test_a_single_improved_case_cannot_carry_a_1_03_headline(tmp_path):
    _row(tmp_path, "210012", 1.03, _cases(1.0, 1.0, 1.06))
    bad = crs._perf_index_ratios_unbound(tmp_path)
    assert len(bad) == 1 and "210012" in bad[0]


def test_two_bad_rows_are_reported_separately(tmp_path):
    _row(tmp_path, "210013", 1.30, _cases(1.0, 1.0, 1.0))
    _row(tmp_path, "210014", 0.70, _cases(1.0, 1.0, 1.0))
    bad = crs._perf_index_ratios_unbound(tmp_path)
    assert len(bad) == 2


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._perf_index_ratios_unbound(tmp_path) == []
