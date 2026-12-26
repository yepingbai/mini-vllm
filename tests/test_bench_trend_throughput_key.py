"""Pin the throughput *key* used by the absolute-trend figure in ``make_trend``.

Every gate artifact (``benchmarks/ledger/<run_id>.json``, written by
``scripts/run_gate.py::collect``) records **two** throughput numbers per case and
side:

* ``out_tok_s``    = ``n_out / wall`` -- the prefill / first-token window is
  *inside* the denominator, so it is TTFT-inclusive end-to-end throughput;
* ``decode_tok_s`` = ``(n_out - batch) / decode_window`` -- the window runs from
  the first emitted token of the batch to the last, so prefill/TTFT is excluded.

They differ by exactly the first-token window: for a batch of ``B`` requests of
``max_tokens`` tokens, ``n_out / out_tok_s - (n_out - B) / decode_tok_s`` is the
batch TTFT.  Real example, ``benchmarks/ledger/010008.json``, ``decode_b8``
baseline: ``128 / 21.629 = 5.918 s`` and ``120 / 38.700 = 3.101 s``; the 2.817 s
difference is that artifact's own ``ttft_p50_ms = 2856``.

``make_trend.py`` plots both sides of the same case on one y-axis.  It used to
read the **baseline** point from ``out_tok_s`` (lines ``b1_base``/``b8_base``)
and the **candidate** point from ``decode_tok_s`` (lines ``b1_cand``/``b8_cand``),
so the figure titled "Absolute decode throughput (B=1 / B=8)" drew two different
metrics on one axis and the *gap between the two lines* silently contained the
baseline TTFT that the candidate line excluded.  Both sides now go through
``make_trend.throughput``, which prefers ``decode_tok_s`` and only falls back to
``out_tok_s`` for records that carry no decode window at all.

Measured by running this generator on the committed ledger (``010008``): the
figure it writes draws B8 baseline at
21.629 tok/s although that same artifact's ``decode_b8.baseline.decode_tok_s``
is 38.700 (a 79% error), turning the artifact's own recorded B8 *regression*
(ratio 0.968, quoted in its ``reason``) into an apparent +73% win
(37.465 / 21.629 = 1.732).  The markdown table underneath was already correct
(decode -> decode), so the artifact contradicted itself; nothing failed.

Ownership note: ``benchmarks/make_trend.py`` and ``benchmarks/make_dashboard.py``
write the *same* two figure paths, and the publish chain runs the dashboard
second, so in the default order the committed SVG is the dashboard's
candidate-only chart and this mixed one is transient.  It is still the file that
``make_trend`` alone (documented entry point, ``--no-dashboard``, or a failed
dashboard run) leaves on disk, and it makes the meaning of the committed file
depend on which generator ran last.  After the fix both generators plot the same
definition, so the order no longer changes what the figure means.

The existing ``tests/test_gate_tooling.py`` trend fixture only carries
``out_tok_s``, so both sides would fall back to the same key and the defect is
invisible there.  These tests use a fixture shaped like a real ledger entry
(both keys present, as ``run_gate.collect`` writes them).

Landed in cycle 050312 (proposal runtime-threads-050312).
"""

from __future__ import annotations

import json

import pytest

from benchmarks import make_trend

#: Verbatim ``metrics`` block of ``benchmarks/ledger/010008.json`` (a real
#: inconclusive round, ``decode_b8`` ratio 0.968 per its own ``reason``).
LEDGER_METRICS = {
    "decode_b1": {
        "baseline": {
            "out_tok_s": 5.029712187134926,
            "decode_tok_s": 5.472330913942459,
            "ttft_p50_ms": 433.38174931705,
        },
        "candidate": {
            "out_tok_s": 6.502483839356289,
            "decode_tok_s": 7.476552941366709,
            "ttft_p50_ms": 454.8226073384285,
        },
    },
    "decode_b8": {
        "baseline": {
            "out_tok_s": 21.629129368691345,
            "decode_tok_s": 38.700000000000000,
            "ttft_p50_ms": 2856.0,
        },
        "candidate": {
            "out_tok_s": 20.977000000000000,
            "decode_tok_s": 37.46538178282313,
            "ttft_p50_ms": 2906.6,
        },
    },
    "prefill_512": {
        "baseline": {"ttft_p50_ms": 1368.0},
        "candidate": {"ttft_p50_ms": 1392.0},
    },
}


def _entry(metrics: dict | None = None) -> dict:
    return {
        "run_id": "010008",
        "created_at": "2026-11-30T01:17:36+0800",
        "decision": "inconclusive",
        "perf_index": 1.0913108129196412,
        "reason": "decode_b8 ratio 0.968<0.98",
        "accuracy": {"exact": 12, "total": 12},
        "metrics": LEDGER_METRICS if metrics is None else metrics,
    }


def _run_trend(tmp_path, monkeypatch, metrics: dict | None = None):
    """Run ``make_trend.main`` against a one-entry ledger, capturing chart series."""
    ledger = tmp_path / "ledger"
    results = tmp_path / "results"
    results.mkdir()
    ledger.mkdir()
    (ledger / "010008.json").write_text(json.dumps(_entry(metrics)))

    captured: list[tuple[str, str, list[dict]]] = []

    def fake_line_chart(series, **kwargs):
        # The title selects the chart; the ylabel is part of the same contract:
        # it is the only place the reader is told which throughput definition
        # the drawn numbers are, so capture it alongside the series.
        captured.append((kwargs.get("title", ""), kwargs.get("ylabel", ""), series))
        return "<svg/>"

    monkeypatch.setattr(make_trend, "LEDGER", ledger)
    monkeypatch.setattr(make_trend, "RESULTS", results)
    monkeypatch.setattr(make_trend, "FIGS", results / "figs")
    monkeypatch.setattr(make_trend, "line_chart", fake_line_chart)
    make_trend.main()
    return captured, (results / "PERF_TREND.md").read_text()


def _find_chart(captured, *, title_has: tuple[str, ...]) -> tuple[str, list[dict]]:
    for title, ylabel, series in captured:
        if all(word in title.lower() for word in title_has):
            return ylabel, series
    raise AssertionError(
        f"no chart with {title_has} in its title emitted, titles={[t for t, _, _ in captured]}"
    )


def _absolute_series(captured) -> dict[str, list[tuple[int, float]]]:
    _ylabel, series = _find_chart(captured, title_has=("decode", "throughput"))
    return {item["name"]: list(item["points"]) for item in series}


def _y(series: dict[str, list[tuple[int, float]]], name: str) -> float:
    points = series[name]
    assert len(points) == 1, f"{name}: expected one point, got {points}"
    return points[0][1]


def test_fixture_has_two_distinct_throughput_keys():
    """Guard: the pinning test must not be able to pass by falling back to one key."""
    for case in ("decode_b1", "decode_b8"):
        for side in ("baseline", "candidate"):
            row = LEDGER_METRICS[case][side]
            assert row["out_tok_s"] != pytest.approx(row["decode_tok_s"], rel=1e-3)
    # TTFT-inclusive throughput is the smaller of the two by exactly the first
    # token window; this is the arithmetic the two keys differ by.
    b8 = LEDGER_METRICS["decode_b8"]["baseline"]
    assert 128 / b8["out_tok_s"] - 120 / b8["decode_tok_s"] == pytest.approx(
        b8["ttft_p50_ms"] / 1000.0, rel=0.02
    )


def test_trend_table_uses_decode_throughput_on_both_sides(tmp_path, monkeypatch):
    """The markdown table already compares like with like (this is the convention)."""
    _, text = _run_trend(tmp_path, monkeypatch)
    b8 = LEDGER_METRICS["decode_b8"]
    row = f"{b8['baseline']['decode_tok_s']:.2f} → {b8['candidate']['decode_tok_s']:.2f}"
    assert row in text, f"expected decode→decode cell {row!r} in the round table"


def test_absolute_chart_uses_the_same_throughput_key_on_both_sides(tmp_path, monkeypatch):
    """One case, one y-axis, one throughput definition.

    The chart is titled "decode throughput" and the convention recorded in the
    round table (and enforced by ``run_gate.decide`` via ``decode_tok_s`` as the
    decode primary) is the TTFT-excluded window, so both sides must be
    ``decode_tok_s``.  The baseline side used to be read from ``out_tok_s``,
    which drew every baseline point below the candidate's definition and turned
    recorded regressions into apparent wins.
    """
    captured, _ = _run_trend(tmp_path, monkeypatch)
    series = _absolute_series(captured)

    for case, label in (("decode_b1", "B1"), ("decode_b8", "B8")):
        expected_cand = LEDGER_METRICS[case]["candidate"]["decode_tok_s"]
        expected_base = LEDGER_METRICS[case]["baseline"]["decode_tok_s"]
        assert _y(series, f"{label} candidate") == pytest.approx(expected_cand, rel=1e-9)
        assert _y(series, f"{label} baseline") == pytest.approx(expected_base, rel=1e-9), (
            f"{label} baseline point is {_y(series, f'{label} baseline'):.3f} tok/s but the "
            f"artifact's decode_tok_s is {expected_base:.3f}; the chart compares the "
            f"candidate's TTFT-excluded window against the baseline's TTFT-inclusive one"
        )


def test_absolute_chart_ylabel_names_the_definition_it_plots(tmp_path, monkeypatch):
    """The y-axis must name the metric ``throughput()`` actually reads.

    ``make_trend.throughput`` plots ``decode_tok_s`` -- the TTFT-excluded window
    -- and its own docstring says ``out_tok_s`` is only a fallback for records
    that carry no decode window.  The figure used to label that axis
    "output tok/s", i.e. the very key the writer rejects, so the shipped artifact
    invited the reader to divide by the wrong denominator: on ``010008`` the drawn
    B8 baseline is 38.700 (decode) while ``out_tok_s`` is 21.629, 78.9% apart,
    which turns that artifact's recorded 0.968 regression into an apparent
    +73.2% win.  The title already said "Absolute decode throughput", so the two
    labels on the same chart disagreed.
    """
    captured, _ = _run_trend(tmp_path, monkeypatch)
    ylabel, _series = _find_chart(captured, title_has=("decode", "throughput"))
    lowered = ylabel.lower()
    assert "decode" in lowered, (
        f"absolute chart y-axis is {ylabel!r}; the plotted series is decode_tok_s "
        f"(TTFT excluded), not out_tok_s"
    )
    assert "output tok/s" not in lowered, (
        f"absolute chart y-axis is {ylabel!r}, which names out_tok_s -- the key "
        f"throughput() uses only as a fallback"
    )
    assert "ttft" in lowered or "excluded" in lowered, (
        f"absolute chart y-axis is {ylabel!r}; it must say the first-token window "
        f"is outside the denominator, because that is what distinguishes the "
        f"plotted number from out_tok_s"
    )
    # Guard against the two figures in one file converging on one name: the
    # perf_index chart must keep naming the index it plots.
    trend_ylabel, _ = _find_chart(captured, title_has=("perf_index",))
    assert "perf_index" in trend_ylabel.lower(), trend_ylabel


def test_historic_record_without_decode_window_still_plots(tmp_path, monkeypatch):
    """Fallback: an old record that carries only ``out_tok_s`` must keep its point.

    ``run_gate.collect`` has not always written ``decode_tok_s``.  Falling back
    to the TTFT-inclusive number is lossy but it is the same lossy number on
    both sides of that case, so the point stays plottable and comparable; using
    ``decode_tok_s`` alone would drop the entry from the figure entirely.
    """
    legacy = {
        "decode_b1": {
            "baseline": {"out_tok_s": 5.0},
            "candidate": {"out_tok_s": 6.0},
        },
        "decode_b8": {
            "baseline": {"out_tok_s": 21.0},
            "candidate": {"out_tok_s": 22.0},
        },
    }
    captured, _ = _run_trend(tmp_path, monkeypatch, metrics=legacy)
    series = _absolute_series(captured)

    assert _y(series, "B1 baseline") == pytest.approx(5.0)
    assert _y(series, "B1 candidate") == pytest.approx(6.0)
    assert _y(series, "B8 baseline") == pytest.approx(21.0)
    assert _y(series, "B8 candidate") == pytest.approx(22.0)
