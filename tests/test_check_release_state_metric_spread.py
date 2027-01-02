"""A metrics block's sample count and CV must follow from the samples it lists.

Measured: 558 blocks list their per-run values and all 558 state their own length
and their own CV to within 1e-9 relative.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _cv(values):
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) / mean


def _row(root, run, stat):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "metrics": {"decode_b8": {"baseline": stat}}}
    (ledger / f"{run}.json").write_text(json.dumps(body))


def _good(values):
    return {"primary_tok_s_values": values, "samples": len(values),
            "primary_tok_s": values[0], "primary_tok_s_cv": _cv(values)}


def test_a_block_that_counts_and_spreads_its_values_is_green(tmp_path):
    _row(tmp_path, "210000", _good([80.0, 81.0, 79.0, 82.0]))
    assert crs._metric_spread_unbound(tmp_path) == []


def test_a_block_that_counts_too_few_samples_is_red(tmp_path):
    stat = _good([80.0, 81.0, 79.0])
    stat["samples"] = 2
    _row(tmp_path, "210001", stat)
    bad = crs._metric_spread_unbound(tmp_path)
    assert len(bad) == 1 and "210001" in bad[0]


def test_a_block_that_understates_its_spread_is_red(tmp_path):
    stat = _good([70.0, 90.0, 71.0, 89.0])
    stat["primary_tok_s_cv"] = 0.001
    _row(tmp_path, "210002", stat)
    bad = crs._metric_spread_unbound(tmp_path)
    assert len(bad) == 1 and "cv" in bad[0]


def test_the_text_names_the_case_and_the_side(tmp_path):
    stat = _good([70.0, 90.0])
    stat["primary_tok_s_cv"] = 0.0
    _row(tmp_path, "210003", stat)
    bad = crs._metric_spread_unbound(tmp_path)[0]
    assert "decode_b8" in bad and "baseline" in bad


def test_an_identical_value_set_has_zero_spread_and_is_green(tmp_path):
    _row(tmp_path, "210004", _good([80.0, 80.0, 80.0]))
    assert crs._metric_spread_unbound(tmp_path) == []


def test_a_block_without_a_value_list_is_not_judged(tmp_path):
    _row(tmp_path, "210005", {"samples": 8, "primary_tok_s_cv": 0.5})
    assert crs._metric_spread_unbound(tmp_path) == []


def test_a_block_without_a_cv_is_judged_only_on_its_count(tmp_path):
    stat = {"primary_tok_s_values": [1.0, 2.0], "samples": 5}
    _row(tmp_path, "210006", stat)
    assert len(crs._metric_spread_unbound(tmp_path)) == 1


def test_a_block_without_a_count_is_judged_only_on_its_cv(tmp_path):
    stat = {"primary_tok_s_values": [1.0, 2.0], "primary_tok_s_cv": 0.9}
    _row(tmp_path, "210007", stat)
    assert len(crs._metric_spread_unbound(tmp_path)) == 1


def test_a_value_list_holding_a_string_is_not_judged(tmp_path):
    _row(tmp_path, "210008", {"primary_tok_s_values": ["80", None], "samples": 9})
    assert crs._metric_spread_unbound(tmp_path) == []


def test_a_row_with_no_metrics_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210009.json").write_text(json.dumps({"run_id": "210009"}))
    assert crs._metric_spread_unbound(tmp_path) == []


def test_a_broken_row_is_skipped_not_raised(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "210010.json").write_text("{not json")
    assert crs._metric_spread_unbound(tmp_path) == []


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._metric_spread_unbound(tmp_path) == []


def test_the_candidate_side_is_read_too(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    stat = _good([80.0, 90.0])
    stat["primary_tok_s_cv"] = 0.0
    body = {"run_id": "210011", "metrics": {"decode_b1": {"candidate": stat}}}
    (ledger / "210011.json").write_text(json.dumps(body))
    bad = crs._metric_spread_unbound(tmp_path)
    assert len(bad) == 1 and "candidate" in bad[0]


def test_a_tiny_rounding_difference_is_tolerated(tmp_path):
    stat = _good([80.0, 81.0, 79.0, 82.0])
    stat["primary_tok_s_cv"] = stat["primary_tok_s_cv"] * (1 + 1e-12)
    _row(tmp_path, "210012", stat)
    assert crs._metric_spread_unbound(tmp_path) == []


def test_every_case_of_every_row_is_read(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    body = {"run_id": "210013", "metrics": {
        "decode_b1": {"baseline": _good([1.0, 2.0]), "candidate": _good([2.0, 4.0])},
        "decode_b8": {"baseline": _good([8.0, 9.0]), "candidate": _good([9.0, 10.0])},
    }}
    (ledger / "210013.json").write_text(json.dumps(body))
    assert crs._metric_spread_unbound(tmp_path) == []
