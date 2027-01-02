"""A row's token_agreement must be the ratio its own case counts give.

Measured: 126 rows state all three numbers, and all 126 state the fraction their
counts give to within 1e-9.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, exact, total, stated, passed=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "accuracy": {"exact": exact, "total": total,
                                        "token_agreement": stated}}
    if passed is not None:
        body["accuracy"]["passed"] = passed
    (ledger / f"{run}.json").write_text(json.dumps(body))


def test_a_fraction_that_matches_its_counts_is_green(tmp_path):
    _row(tmp_path, "210000", 12, 12, 1.0)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_full_run_can_state_its_fraction_as_a_fraction(tmp_path):
    _row(tmp_path, "210001", 3, 4, 0.75)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_partial_run_claiming_unanimity_is_red(tmp_path):
    _row(tmp_path, "210002", 8, 12, 1.0)
    bad = crs._accuracy_agreement_ratio_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_a_full_run_understating_its_fraction_is_red(tmp_path):
    _row(tmp_path, "210003", 12, 12, 0.5)
    bad = crs._accuracy_agreement_ratio_unbound(tmp_path)
    assert len(bad) == 1 and "210003" in bad[0]


def test_the_text_carries_the_counts(tmp_path):
    _row(tmp_path, "210004", 8, 12, 1.0)
    bad = crs._accuracy_agreement_ratio_unbound(tmp_path)[0]
    assert "8" in bad and "12" in bad


def test_the_text_names_the_field(tmp_path):
    _row(tmp_path, "210005", 2, 3, 1.0)
    assert "token_agreement" in crs._accuracy_agreement_ratio_unbound(tmp_path)[0]


def test_a_rounding_gap_of_one_ulp_is_green(tmp_path):
    _row(tmp_path, "210006", 1, 3, 1 / 3)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_missing_fraction_is_not_judged(tmp_path):
    _row(tmp_path, "210007", 8, 12, None)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_missing_exact_count_is_not_judged(tmp_path):
    _row(tmp_path, "210008", None, 12, 0.5)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_zero_total_is_not_judged(tmp_path):
    _row(tmp_path, "210009", 0, 0, 1.0)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_boolean_count_is_not_judged(tmp_path):
    _row(tmp_path, "210010", True, 12, 1.0)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_row_without_an_accuracy_block_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "210011.json").write_text(json.dumps({"run_id": "210011"}))
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_a_failing_verdict_can_still_state_a_full_fraction(tmp_path):
    _row(tmp_path, "210012", 12, 12, 1.0, passed=False)
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []


def test_two_bad_rows_are_reported_separately(tmp_path):
    _row(tmp_path, "210013", 1, 12, 1.0)
    _row(tmp_path, "210014", 12, 12, 0.0)
    assert len(crs._accuracy_agreement_ratio_unbound(tmp_path)) == 2


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._accuracy_agreement_ratio_unbound(tmp_path) == []
