"""rel-035026: a sentinel ``perf_index`` (1.0, ``metrics: null``) is not a sample.

``record_ledger`` writes that sentinel for governance-only cycles, so every
renderer that gated on ``entry["perf_index"]`` published 148 rows as measured
while only 39 carry a sample.  These pins use the real ledger on purpose: the
defect is a count, and only the real archive has the count.
"""

from __future__ import annotations

import re

from benchmarks import make_trend
from benchmarks.make_dashboard import has_measurement, load_cycles
from scripts.prelease_publish import summarise

MEASURED = 39  # benchmarks/ledger/*.json rows with a non-empty metrics block


def test_has_measurement_rejects_sentinel_rows():
    assert has_measurement({"perf_index": 1.0, "metrics": None}) is False
    assert has_measurement({"perf_index": 1.0, "metrics": {}}) is False
    assert has_measurement({"perf_index": 1.0}) is False
    assert has_measurement({"perf_index": 1.0, "metrics": {"decode_b1": {}}}) is True


def test_summary_measured_count_is_samples_not_perf_index():
    cycles = load_cycles()
    assert sum(1 for c in cycles if c["measured"]) == MEASURED
    assert sum(1 for c in cycles if c["perf_index"] is not None) == 148  # 198-row archive at 57deece
    assert f"measured {MEASURED} ·" in summarise(cycles, None)


def test_dashboard_json_exports_the_measured_flag(tmp_path):
    """A published ``dashboard.json`` row must say whether it is a sample.

    ``perf_index`` alone cannot: 109 of the 148 published values are the
    recorded 1.0 sentinel, so a consumer summing that column still reports
    148 measurements (rel-041759).
    """
    import json

    from benchmarks import make_dashboard

    make_dashboard.write_dashboard(out_dir=tmp_path, figs=False)
    rows = json.loads((tmp_path / "dashboard.json").read_text())["cycles"]
    assert len(rows) == 198
    assert all(isinstance(r.get("measured"), bool) for r in rows)
    assert sum(1 for r in rows if r["measured"]) == MEASURED
    assert sum(1 for r in rows if r["perf_index"] is not None) == 148
    # the flag must actually discriminate: sentinel rows stay, but labelled
    assert sum(1 for r in rows if r["perf_index"] is not None and not r["measured"]) == 109


def test_trend_publishes_no_sentinel_cell_or_dot(tmp_path):
    make_trend.main(tmp_path)
    text = (tmp_path / "PERF_TREND.md").read_text()
    cells = [l.split("|")[5].strip() for l in text.splitlines() if l.startswith("| ") and "`" in l]
    assert sum(1 for c in cells if re.fullmatch(r"-?\d+\.\d+", c)) == MEASURED
    assert (tmp_path / "figs" / "perf_trend.svg").read_text().count("<circle") == MEASURED
