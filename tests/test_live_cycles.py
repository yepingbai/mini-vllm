"""Tests for the runtime-loading per-cycle board (``dashboard/live-cycles.html``).

The page fetches the append-only ledger when it opens, so there are three things
worth pinning:

* the **seed** matches the committed ledger (otherwise ``file://`` readers see a
  stale or invented history);
* the **loader** mirrors ``make_dashboard.load_cycles`` — the mapping from a raw
  ledger entry to a chart point is the one place where a silent unit or
  direction mistake would show up as a wrong curve;
* the page stays dependency-free and never hard-codes a run id.

Runs against the real ledger, same as ``test_dashboard.py``.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_dashboard as dash  # noqa: E402
from benchmarks import make_live_cycles as live  # noqa: E402

_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[+-]\d{2}:?\d{2}|Z)?")


def _mask(text: str) -> str:
    return _TS.sub("T", text)


# --------------------------------------------------------------------------- #
# seed
# --------------------------------------------------------------------------- #


def test_seed_covers_the_whole_ledger():
    seed = live.collect_seed()
    cycles = dash.load_cycles()
    assert len(seed["cycles"]) == len(cycles)
    assert [c["run_id"] for c in seed["cycles"]] == [c["run_id"] for c in cycles]


def test_seed_keeps_rejected_and_unmeasured_cycles():
    cycles = live.collect_seed()["cycles"]
    assert any(c["decision"] == "rejected" for c in cycles)
    assert any(c["perf_index"] is None for c in cycles), "the board must show the gaps"


def test_seed_records_carry_what_the_page_draws():
    cycle = next(c for c in live.collect_seed()["cycles"] if c["perf_index"] is not None)
    for key in ("n", "run_id", "stamp", "decision", "accepted", "perf_index", "cumulative"):
        assert key in cycle, key
    assert set(cycle["cases"]) == set(dash.CASES)
    b8 = cycle["cases"]["decode_b8"]
    assert b8["candidate"] and b8["baseline"] and b8["ratio"] > 0


def test_seed_is_compact():
    """Six sample vectors per case would triple the file for nothing."""
    cycle = live.collect_seed()["cycles"][0]
    assert "metrics" not in cycle
    assert set(cycle["cases"]["decode_b8"]) == {"label", "kind", "baseline", "candidate", "ratio", "cv"}
    assert len(cycle["reason"]) <= 220


def test_cumulative_matches_the_static_board():
    seed = {c["run_id"]: c for c in live.collect_seed()["cycles"]}
    for cycle in dash.load_cycles():
        assert seed[cycle["run_id"]]["cumulative"] == pytest.approx(cycle["cumulative"])
        assert seed[cycle["run_id"]]["accepted"] == cycle["accepted"]


def test_ledger_index_lists_every_run_in_order():
    seed = live.collect_seed()
    index = live.build_index(seed)
    assert index["count"] == len(seed["cycles"])
    assert index["runs"] == [c["run_id"] for c in seed["cycles"] if c["run_id"]]
    assert len(set(index["runs"])) == len(index["runs"])


# --------------------------------------------------------------------------- #
# page
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def html() -> str:
    return live.build_html(live.collect_seed())


def test_no_build_placeholders_survive(html):
    assert "@@" not in html
    assert "__GATE__" not in html
    assert "__REFRESH_MS__" not in html
    assert "1.03" in html  # the gate really is substituted


def test_page_is_self_contained(html):
    assert not re.search(r'(?:src|href)="(?:https?:)?//', html), "no external assets"
    assert "cdn" not in html.lower()
    assert "@import" not in html


def test_loader_tries_the_documented_sources(html):
    # index → directory listing → dashboard.json, in that order
    assert "ledger-index.json" in html
    assert "href=\\\"([^\\\"?#]+\\\\.json)\\\"" in html or "matchAll" in html
    assert "'../dashboard.json'" in html
    assert "location.protocol === 'file:'" in html


def test_loader_does_not_hard_code_a_run_id(html):
    seed = live.collect_seed()
    for run in [c["run_id"] for c in seed["cycles"]][:5]:
        assert run not in live._JS
    assert "SEED.cycles" in html


def test_normaliser_mirrors_load_cycles(html):
    """The JS copies load_cycles' field mapping; the docstring must say where from."""
    assert "mirrors load_cycles" in html
    for token in ("primary_tok_s", "ttft_p50_ms", "ratio_ttft_base_over_candidate"):
        assert token in html


def test_prefill_direction_is_documented(html):
    assert "越低越好" in html


# --------------------------------------------------------------------------- #
# writer
# --------------------------------------------------------------------------- #


def test_write_creates_page_and_index(tmp_path):
    page, index = live.write(tmp_path)
    assert page.name == "live-cycles.html"
    assert index.name == "ledger-index.json"
    assert page.stat().st_size > 20000
    assert page.read_text().startswith("<!doctype html>")
    payload = json.loads(index.read_text())
    assert payload["count"] == len(live.collect_seed()["cycles"])
    assert payload["gate"] == dash.GATE


def test_write_is_deterministic_apart_from_the_build_stamp(tmp_path):
    live.write(tmp_path / "a")
    live.write(tmp_path / "b")
    for name in ("live-cycles.html", "ledger-index.json"):
        assert _mask((tmp_path / "a" / name).read_text()) == _mask((tmp_path / "b" / name).read_text())


def test_committed_page_is_up_to_date():
    page = live.DASHBOARD / live.PAGE
    index = live.DASHBOARD / live.INDEX
    if not page.exists():
        pytest.skip("live-cycles.html not generated yet")
    seed = live.collect_seed()
    assert _mask(page.read_text()) == _mask(live.build_html(seed)), (
        "live-cycles.html is stale: run python benchmarks/make_live_cycles.py"
    )
    assert _mask(index.read_text()) == _mask(
        json.dumps(live.build_index(seed), ensure_ascii=False, indent=1) + "\n"
    ), "ledger-index.json is stale"
