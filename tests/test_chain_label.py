"""The cumulative figure must never be presented as an end-to-end measurement.

``benchmarks/results/PERF_TREND.md``, ``dashboard/index.html`` and every new
version README render ``CHAIN_NOTE`` next to the cumulative number.  The note
quotes a real measurement, so it is pinned here: if someone re-runs the
endpoint A/B and the number moves, these tests fail until the note is updated,
instead of the docs silently advertising a stale claim.
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "benchmarks" / "results" / "gates" / "204001" / "no_gate.json"
TREND = ROOT / "benchmarks" / "results" / "PERF_TREND.md"
INDEX = ROOT / "benchmarks" / "results" / "dashboard" / "index.html"


def _note():
    from benchmarks.make_dashboard import CHAIN_NOTE

    return CHAIN_NOTE


def test_note_quotes_the_measured_endpoint_not_the_chain_product():
    note = _note()
    assert "非端到端" in note
    assert "2.112" not in note, "the note must not restate the disputed figure"
    quoted = re.findall(r"(\d\.\d{2})×", note)
    assert quoted and quoted[0] == "2.01"


def test_note_matches_the_endpoint_gate_it_cites():
    payload = json.loads(GATE.read_text())["endpoint_ab"]
    measured = round(payload["chain_ratio"], 2)
    quoted = float(re.findall(r"(\d\.\d{2})×", _note())[0])
    assert quoted == measured, f"note says {quoted}, gate 204001 measured {measured}"
    assert payload["ci95"][0] < payload["chain_ratio"] < payload["ci95"][1]


def test_note_states_the_interval_and_the_gate_it_comes_from():
    note = _note()
    assert "95% CI" in note
    assert "1.90" in note and "2.11" in note
    assert "204001" in note, "a claim without its evidence path cannot be audited"


def test_trend_carries_the_note_beside_the_cumulative_line():
    if not TREND.exists():
        pytest.skip("PERF_TREND.md not generated yet")
    line = next(l for l in TREND.read_text().splitlines() if "几何链乘" in l)
    assert "非端到端" in line and "204001" in line
    # The number must survive the relabelling, but it is the archive's own
    # cumulative chain and moves on every accepted cycle: compare it with the
    # cumulative the dashboard re-derives from the ledger instead of re-pinning
    # a literal that goes stale on the next accept.
    from benchmarks import make_dashboard as dash

    cumulative = dash.load_cycles()[-1]["cumulative"]
    assert f"{cumulative:.3f}×" in line, "correcting the label must not drop the number"


def test_dashboard_kpi_is_labelled_as_a_chain_not_a_speedup():
    if not INDEX.exists():
        pytest.skip("dashboard/index.html not generated yet")
    text = INDEX.read_text()
    assert "累计链乘（非端到端）" in text
    assert "2.112" in text, "the number itself must survive the relabelling"
