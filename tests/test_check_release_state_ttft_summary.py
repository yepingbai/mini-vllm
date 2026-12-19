"""A case block's ttft summary must follow from the ttft values it lists.

Measured: 558 blocks list their ttft values, and all 558 state a median equal to
those values' middle and a CV equal to their spread, both to within 1e-9 relative.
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


def _median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _stat(values):
    return {"ttft_values": values, "ttft_p50_ms": _median(values),
            "ttft_cv": _cv(values)}


def _row(root, run, stat, case="decode_b1", side="baseline"):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "metrics": {case: {side: stat}}}
    (ledger / f"{run}.json").write_text(json.dumps(body))


def test_a_summary_that_follows_its_values_is_green(tmp_path):
    _row(tmp_path, "210000", _stat([12.0, 13.0, 11.0]))
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_an_even_count_uses_the_middle_pair(tmp_path):
    _row(tmp_path, "210001", _stat([10.0, 20.0, 30.0, 40.0]))
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_a_p50_above_the_middle_is_red(tmp_path):
    stat = _stat([12.0, 13.0, 11.0])
    stat["ttft_p50_ms"] = 30.0
    _row(tmp_path, "210002", stat)
    bad = crs._ttft_summary_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_a_p50_below_the_middle_is_red(tmp_path):
    stat = _stat([12.0, 13.0, 11.0])
    stat["ttft_p50_ms"] = 1.0
    _row(tmp_path, "210003", stat)
    bad = crs._ttft_summary_unbound(tmp_path)
    assert len(bad) == 1 and "210003" in bad[0]


def test_a_cv_that_understates_the_spread_is_red(tmp_path):
    stat = _stat([10.0, 40.0, 11.0, 41.0])
    stat["ttft_cv"] = 0.001
    _row(tmp_path, "210004", stat)
    bad = crs._ttft_summary_unbound(tmp_path)
    assert len(bad) == 1 and "ttft_cv" in bad[0]


def test_a_cv_that_overstates_the_spread_is_red(tmp_path):
    stat = _stat([12.0, 12.0, 12.0])
    stat["ttft_cv"] = 0.5
    _row(tmp_path, "210005", stat)
    bad = crs._ttft_summary_unbound(tmp_path)
    assert len(bad) == 1 and "210005" in bad[0]


def test_a_steady_list_states_a_zero_cv_and_is_green(tmp_path):
    _row(tmp_path, "210006", _stat([12.0, 12.0, 12.0]))
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_the_text_names_the_case_and_the_side(tmp_path):
    stat = _stat([12.0, 20.0, 30.0])
    stat["ttft_p50_ms"] = 1.0
    _row(tmp_path, "210007", stat, case="prefill_512", side="candidate")
    bad = crs._ttft_summary_unbound(tmp_path)[0]
    assert "prefill_512" in bad and "candidate" in bad


def test_the_text_names_the_word_p50(tmp_path):
    stat = _stat([12.0, 20.0, 30.0])
    stat["ttft_p50_ms"] = 1.0
    _row(tmp_path, "210008", stat)
    assert "p50" in crs._ttft_summary_unbound(tmp_path)[0]


def test_a_block_without_ttft_values_is_not_judged(tmp_path):
    _row(tmp_path, "210009", {"ttft_p50_ms": 99.0, "ttft_cv": 0.9})
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_a_non_numeric_summary_is_not_judged(tmp_path):
    _row(tmp_path, "210010", {"ttft_values": [12.0, 13.0], "ttft_p50_ms": "12",
                              "ttft_cv": None})
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_a_list_holding_a_string_is_not_judged(tmp_path):
    _row(tmp_path, "210011", {"ttft_values": [12.0, "13"], "ttft_p50_ms": 12.0,
                              "ttft_cv": 0.0})
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_a_zero_mean_is_not_judged_for_cv(tmp_path):
    _row(tmp_path, "210012", {"ttft_values": [0.0, 0.0], "ttft_p50_ms": 0.0,
                              "ttft_cv": 0.7})
    assert crs._ttft_summary_unbound(tmp_path) == []


def test_two_bad_blocks_are_reported_separately(tmp_path):
    first = _stat([12.0, 20.0])
    first["ttft_p50_ms"] = 1.0
    second = _stat([30.0, 40.0])
    second["ttft_p50_ms"] = 2.0
    _row(tmp_path, "210013", first)
    _row(tmp_path, "210014", second)
    assert len(crs._ttft_summary_unbound(tmp_path)) == 2


def test_a_tree_without_a_ledger_is_green(tmp_path):
    assert crs._ttft_summary_unbound(tmp_path) == []
