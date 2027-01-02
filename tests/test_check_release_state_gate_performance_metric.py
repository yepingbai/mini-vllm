"""A row that claims it cleared the performance gate must clear the bar.

1303 rows state a boolean ``G3_performance`` and a numeric ``perf_index``; 11 set
the flag true and every one is above 1.03 (closest 081008 at 1.0352).  The pins
hold an honest claim green and a ``true`` under the bar red, and leave ``false``,
absence and non-boolean spellings unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, flag, index, *, gates=True):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"perf_index": index}
    if gates:
        body["gates"] = {"G3_performance": flag}
    (ledger / f"{run}.json").write_text(json.dumps(body))


def test_a_claim_above_the_bar_is_green(tmp_path):
    _row(tmp_path, "120000", True, 1.0352)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_claim_exactly_on_the_bar_is_green(tmp_path):
    _row(tmp_path, "120001", True, 1.03)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_claim_under_the_bar_is_red(tmp_path):
    _row(tmp_path, "120002", True, 1.0299)
    bad = crs._gate_performance_metric_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("120002:")


def test_the_text_names_the_index_and_the_bar(tmp_path):
    _row(tmp_path, "120003", True, 1.004)
    text = crs._gate_performance_metric_unbound(tmp_path)[0]
    assert "1.004000" in text and "1.03" in text


def test_a_false_flag_below_the_bar_is_not_judged(tmp_path):
    _row(tmp_path, "120004", False, 0.98)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_false_flag_above_the_bar_is_not_judged(tmp_path):
    _row(tmp_path, "120005", False, 1.10)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_missing_flag_is_not_judged(tmp_path):
    _row(tmp_path, "120006", None, 0.98)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_string_flag_is_not_judged(tmp_path):
    _row(tmp_path, "120007", "true", 0.98)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_row_without_gates_is_not_judged(tmp_path):
    _row(tmp_path, "120008", True, 0.98, gates=False)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_row_without_an_index_is_not_judged(tmp_path):
    _row(tmp_path, "120009", True, None)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_non_numeric_index_is_not_judged(tmp_path):
    _row(tmp_path, "120010", True, "1.03")
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_a_boolean_index_is_not_judged(tmp_path):
    _row(tmp_path, "120011", True, True)
    assert crs._gate_performance_metric_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._gate_performance_metric_unbound(ROOT) == []


def test_the_archive_claim_population_is_the_measured_one():
    claims = 0
    for path in (ROOT / "benchmarks/ledger").glob("*.json"):
        row = json.loads(path.read_text())
        if not isinstance(row, dict) or not isinstance(row.get("gates"), dict):
            continue
        if row["gates"].get("G3_performance") is True:
            claims += 1
    assert claims == 11


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_gate_perf_metric" in source
