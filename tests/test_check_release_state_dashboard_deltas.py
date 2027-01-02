"""The dashboard's headline deltas must be the pair they sit between."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _page(b1=15.936, b8=78.764, prefill=901.6, first=(5.501, 38.209, 1387.738),
          deltas=None, drop=()):
    def pct(now, before):
        if now is None or before is None:
            return ""
        return f"{(now / before - 1) * 100:+.1f}% vs #1"

    deltas = deltas if deltas is not None else {
        "b1_delta": pct(b1, first[0]),
        "b8_delta": pct(b8, first[1]),
        "prefill_delta": pct(prefill, first[2]),
    }
    summary = {"b1": b1, "b8": b8, "prefill_ms": prefill, "accepted": 11, "cycles": 2}
    summary.update(deltas)
    for key in drop:
        summary.pop(key, None)
    return {"summary": summary,
            "cycles": [{"n": 1, "run_id": "20261130-004831", "decision": "accepted",
                        "b1": first[0], "b8": first[1], "prefill_ms": first[2]},
                       {"n": 2, "run_id": "033005", "decision": "rejected",
                        "b1": None, "b8": None, "prefill_ms": None}]}


def _tree(root, page=None):
    path = Path(root) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(page if page is not None else _page()))


def test_the_real_page_prints_its_own_pair():
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(ROOT) == []


def test_an_agreeing_page_passes(tmp_path):
    _tree(tmp_path)
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []


def test_a_missing_page_is_silent(tmp_path):
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []


def test_a_page_that_does_not_parse_is_a_contradiction(tmp_path):
    path = Path(tmp_path) / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    bad = crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path)
    assert bad and "does not parse" in bad[0]


def test_a_page_without_cycles_is_silent(tmp_path):
    _tree(tmp_path, {"summary": {"b1_delta": "+1.0% vs #1"}, "cycles": []})
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []


def test_a_page_without_a_summary_is_silent(tmp_path):
    _tree(tmp_path, {"cycles": [{"b1": 1.0}]})
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []


def test_a_b1_delta_that_is_not_its_pair_is_a_contradiction(tmp_path):
    _tree(tmp_path, _page(deltas={"b1_delta": "+12.0% vs #1",
                                  "b8_delta": "+106.1% vs #1",
                                  "prefill_delta": "-35.0% vs #1"}))
    bad = crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path)
    assert bad and "b1_delta" in bad[0] and "+12.0% vs #1" in bad[0]


def test_a_b8_delta_that_is_not_its_pair_is_a_contradiction(tmp_path):
    _tree(tmp_path, _page(deltas={"b1_delta": "+189.7% vs #1",
                                  "b8_delta": "+0.0% vs #1",
                                  "prefill_delta": "-35.0% vs #1"}))
    bad = crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path)
    assert bad and "b8_delta" in bad[0]


def test_a_prefill_delta_with_the_wrong_sign_is_a_contradiction(tmp_path):
    _tree(tmp_path, _page(deltas={"b1_delta": "+189.7% vs #1",
                                  "b8_delta": "+106.1% vs #1",
                                  "prefill_delta": "+35.0% vs #1"}))
    bad = crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path)
    assert bad and "prefill_delta" in bad[0]


def test_a_delta_without_its_reading_is_a_contradiction(tmp_path):
    page = _page(deltas={"b1_delta": "+12.0% vs #1", "b8_delta": "", "prefill_delta": ""})
    page["summary"]["b1"] = None
    _tree(tmp_path, page)
    bad = crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path)
    assert bad and "over a reading that is missing" in bad[0]


def test_a_missing_first_reading_requires_an_empty_delta(tmp_path):
    page = _page(deltas={"b1_delta": "+189.7% vs #1", "b8_delta": "", "prefill_delta": ""})
    page["cycles"][0]["b1"] = None
    _tree(tmp_path, page)
    bad = crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path)
    assert bad and "b1_delta" in bad[0]


def test_an_absent_delta_key_is_not_a_claim(tmp_path):
    _tree(tmp_path, _page(drop=("b1_delta", "b8_delta", "prefill_delta")))
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []


def test_a_non_string_delta_is_not_a_claim(tmp_path):
    _tree(tmp_path, _page(deltas={"b1_delta": 189.7, "b8_delta": None,
                                  "prefill_delta": "-35.0% vs #1"}))
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []


def test_a_rounded_percentage_is_read_the_way_the_page_writes_it(tmp_path):
    _tree(tmp_path, _page(b1=8.0, first=(5.50109, 38.209, 1387.738)))
    assert crs._dashboard_delta_strings_are_their_own_pair_unbound(tmp_path) == []
