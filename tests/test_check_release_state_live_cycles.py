"""The dashboard's live data must plot the ledger row it came from.

Measured: 1448 plotted cycles against 1448 ledger rows, 0 created_at, decision,
accepted, perf_index and proposal_id mismatches, 0 commit-prefix mismatches, 0
accuracy mismatches, and the cumulative a row plots equal to the product of the
accepted rows up to it on every one of the 1448 rows.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

ROWS = (
    {"run_id": "010008", "created_at": "2026-11-30T01:17:36+0800",
     "decision": "accepted", "perf_index": 1.0969167441521719,
     "proposal_id": "P-0001", "candidate": {"sha": "d99e440578d31e3e"},
     "accuracy": {"exact": 12, "total": 12, "passed": True}},
    {"run_id": "011820", "created_at": "2026-11-30T01:41:24+0800",
     "decision": "rejected", "perf_index": 1.130756377762904,
     "proposal_id": "P-0002", "candidate": {"sha": "324e09d64f1b6e1e"},
     "accuracy": {"exact": 12, "total": 12, "passed": True}},
    {"run_id": "015004", "created_at": "2026-11-30T02:09:02+0800",
     "decision": "accepted", "perf_index": 1.130756377762904,
     "proposal_id": "P-0003", "candidate": {"sha": "738679e5aabbccdd"},
     "accuracy": {"exact": 11, "total": 12, "passed": False}},
)


def _cycle(n, run_id="010008", created="2026-11-30T01:17:36+0800",
           decision="accepted", accepted=True, perf_index=1.0969167441521719,
           cumulative=1.0969167441521719, proposal="P-0001", sha="d99e4405",
           accuracy=(12, 12, True)):
    return {"n": n, "run_id": run_id, "created_at": created, "stamp": created[5:16],
            "decision": decision, "accepted": accepted, "perf_index": perf_index,
            "cumulative": cumulative, "cv_max": None, "proposal_id": proposal,
            "sha": sha, "reason": "",
            "accuracy": {"exact": accuracy[0], "total": accuracy[1],
                         "passed": accuracy[2]},
            "cases": {}}


def _cycles():
    return [_cycle(1),
            _cycle(2, run_id="011820", created="2026-11-30T01:41:24+0800",
                   decision="rejected", accepted=False, perf_index=1.130756377762904,
                   cumulative=1.0969167441521719, proposal="P-0002",
                   sha="324e09d6"),
            _cycle(3, run_id="015004", created="2026-11-30T02:09:02+0800",
                   perf_index=1.130756377762904,
                   cumulative=1.0969167441521719 * 1.130756377762904,
                   proposal="P-0003", sha="738679e5", accuracy=(11, 12, False))]


def _tree(root, cycles=None, rows=ROWS, drop_file=False, text=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    if drop_file:
        return
    target = Path(root) / "benchmarks" / "results" / "dashboard" / "live-cycles-data.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    if text is not None:
        target.write_text(text)
    else:
        payload = {"built_at": "2026-12-20T06:46:01+0800", "gate": 1.03,
                   "ledger_dir": "benchmarks/ledger",
                   "cycles": _cycles() if cycles is None else cycles}
        target.write_text("/* generated */\nwindow.__CYCLES__ = "
                          + json.dumps(payload) + ";\n")


def test_the_intact_page_carries_no_contradiction(tmp_path):
    _tree(tmp_path)
    assert crs._live_cycles_entry_unbound(tmp_path) == []


def test_a_tree_without_the_page_is_not_judged(tmp_path):
    _tree(tmp_path, drop_file=True)
    assert crs._live_cycles_entry_unbound(tmp_path) == []


def test_a_page_that_does_not_parse_is_red(tmp_path):
    _tree(tmp_path, text='window.__CYCLES__ = {"cycles": [oops]};')
    assert any("does not parse" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_page_without_cycles_is_red(tmp_path):
    _tree(tmp_path, text='window.__CYCLES__ = {"gate": 1.03};')
    assert any("no cycles list" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_shorter_plot_list_is_red(tmp_path):
    _tree(tmp_path, cycles=_cycles()[:2])
    assert any("plots 2 cycles over the archive's 3 rows" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_row_the_page_drops_is_red(tmp_path):
    _tree(tmp_path, cycles=[_cycle(1), _cycle(2, run_id="011820",
                                             created="2026-11-30T01:41:24+0800",
                                             decision="rejected", accepted=False,
                                             perf_index=1.130756377762904,
                                             cumulative=1.0969167441521719,
                                             proposal="P-0002", sha="324e09d6")])
    assert any("015004: a ledger row the page does not plot" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_run_the_archive_does_not_hold_is_red(tmp_path):
    extra = _cycle(4, run_id="020001")
    _tree(tmp_path, cycles=_cycles() + [extra])
    assert any("020001: the page plots a run the archive does not hold" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_round_plotted_twice_is_red(tmp_path):
    twice = _cycles()
    twice[2]["run_id"] = "011820"
    _tree(tmp_path, cycles=twice)
    assert any("the page plots the round twice" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_position_number_that_drifts_is_red(tmp_path):
    cycles = _cycles()
    cycles[1]["n"] = 7
    _tree(tmp_path, cycles=cycles)
    assert any("numbers the round 7 at position 2" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_date_that_differs_is_red(tmp_path):
    cycles = _cycles()
    cycles[2]["created_at"] = "2026-11-30T02:11:02+0800"
    _tree(tmp_path, cycles=cycles)
    assert any("015004: the page dates the round" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_decision_that_differs_is_red(tmp_path):
    cycles = _cycles()
    cycles[1]["decision"] = "accepted"
    cycles[1]["accepted"] = True
    _tree(tmp_path, cycles=cycles)
    assert any("011820: the page calls the round 'accepted'" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_an_accepted_flag_that_differs_is_red(tmp_path):
    cycles = _cycles()
    cycles[0]["accepted"] = False
    _tree(tmp_path, cycles=cycles)
    assert any("010008: the page marks accepted=False" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_perf_index_that_differs_is_red(tmp_path):
    cycles = _cycles()
    cycles[0]["perf_index"] = 1.0
    _tree(tmp_path, cycles=cycles)
    assert any("010008: the page plots perf_index 1.0" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_commit_that_is_not_the_row_s_is_red(tmp_path):
    cycles = _cycles()
    cycles[2]["sha"] = "deadbeef"
    _tree(tmp_path, cycles=cycles)
    assert any("015004: the page prints commit 'deadbeef'" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_chain_that_does_not_multiply_is_red(tmp_path):
    cycles = _cycles()
    cycles[2]["cumulative"] = 1.0969167441521719
    _tree(tmp_path, cycles=cycles)
    assert any("015004: the page plots the chain" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


ROW_WITH_CASES = {
    "run_id": "010008", "created_at": "2026-11-30T01:17:36+0800",
    "decision": "accepted", "perf_index": 1.0969167441521719,
    "proposal_id": "P-0001", "candidate": {"sha": "d99e440578d31e3e"},
    "accuracy": {"exact": 12, "total": 12, "passed": True},
    "metrics": {
        "decode_b1": {"baseline": {"primary_tok_s": 15.094359687622745},
                      "candidate": {"primary_tok_s": 15.93615381587703},
                      "ratio_tok_s": 1.055768786863119},
        "decode_b8": {"baseline": {"primary_tok_s": 80.30323841966828},
                      "candidate": {"primary_tok_s": 78.7643590802359},
                      "ratio_tok_s": 0.9808366465697171},
        "prefill_512": {"baseline": {"ttft_p50_ms": 1157.4533022940159},
                        "candidate": {"ttft_p50_ms": 901.6266828402877},
                        "ratio_ttft_base_over_candidate": 1.2837389623916495},
    },
}


def _cell_cycle(**overrides):
    cycle = _cycle(1)
    cycle["cases"] = {
        "decode_b1": {"label": "B1 decode", "kind": "tok_s",
                      "baseline": 15.094359687622745,
                      "candidate": 15.93615381587703, "ratio": 1.055768786863119},
        "decode_b8": {"label": "B8 decode", "kind": "tok_s", "baseline": 80.30323841966828,
                      "candidate": 78.7643590802359, "ratio": 0.9808366465697171},
        "prefill_512": {"label": "prefill 512 TTFT", "kind": "ttft",
                        "baseline": 1157.4533022940159,
                        "candidate": 901.6266828402877, "ratio": 1.2837389623916495},
    }
    cycle.update(overrides)
    return cycle


def _cell_tree(root, cycle):
    _tree(root, cycles=[cycle], rows=[ROW_WITH_CASES])


def test_a_decode_cell_that_differs_is_red(tmp_path):
    cycle = _cell_cycle()
    cycle["cases"]["decode_b8"]["candidate"] = 99.0
    _cell_tree(tmp_path, cycle)
    assert any("decode_b8: the page plots" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_prefill_cell_that_differs_is_red(tmp_path):
    cycle = _cell_cycle()
    cycle["cases"]["prefill_512"]["baseline"] = 1409.4
    _cell_tree(tmp_path, cycle)
    assert any("prefill_512: the page plots" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))


def test_a_case_ratio_that_differs_is_red(tmp_path):
    cycle = _cell_cycle()
    cycle["cases"]["decode_b1"]["ratio"] = 1.0
    _cell_tree(tmp_path, cycle)
    assert any("decode_b1: the page plots the ratio 1.0" in one
               for one in crs._live_cycles_entry_unbound(tmp_path))
