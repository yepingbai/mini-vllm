"""A25: the static live page's inlined bundle must be a projection of the ledger.

``live-cycles-data.js`` bakes every cycle into ``window.__CYCLES__`` so the
per-cycle board renders offline.  ``make_live_cycles.py`` writes it from
``ledger/*.json`` on every publish, and no arm re-read it: a bundle left behind
by a failed publish, or edited by hand, still rendered a coherent history
because the page has no second opinion.

A25 parses the JSON after the assignment, requires one cycle per ledger row in
the writer's ``(created_at, run_id)`` order, and compares the identity fields,
``perf_index``, accuracy pair and each case's baseline/candidate.  The payload's
``gate`` and ``ledger_dir`` bind to the archived bar and the scanned directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _entry(run_id="900001", decision="accepted", perf_index=1.0969,
           b1=(15.10, 15.94), b8=(70.0, 78.76), prefill=(880.0, 901.63)):
    return {
        "run_id": run_id,
        "created_at": "2026-12-03T00:55:53+0800",
        "decision": decision,
        "proposal_id": "P-0001",
        "perf_index": perf_index,
        "accuracy": {"exact": 12, "total": 12},
        "metrics": {
            "decode_b1": {"baseline": {"primary_tok_s": b1[0]},
                          "candidate": {"primary_tok_s": b1[1]}},
            "decode_b8": {"baseline": {"primary_tok_s": b8[0]},
                          "candidate": {"primary_tok_s": b8[1]}},
            "prefill_512": {"baseline": {"ttft_p50_ms": prefill[0]},
                            "candidate": {"ttft_p50_ms": prefill[1]}},
        },
    }


def _cycle(entry, **over):
    metrics = entry["metrics"]
    cycle = {
        "n": 1,
        "run_id": entry["run_id"],
        "created_at": entry["created_at"],
        "decision": entry["decision"],
        "proposal_id": entry["proposal_id"],
        "perf_index": entry["perf_index"],
        "accuracy": dict(entry["accuracy"]),
        "cases": {
            case: {"baseline": metrics[case]["baseline"].get("primary_tok_s",
                                                             metrics[case]["baseline"].get("ttft_p50_ms")),
                   "candidate": metrics[case]["candidate"].get("primary_tok_s",
                                                               metrics[case]["candidate"].get("ttft_p50_ms"))}
            for case in ("decode_b1", "decode_b8", "prefill_512")
        },
    }
    cycle.update(over)
    return cycle


def _tree(tmp_path, entries=None, payload=None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    entries = entries if entries is not None else [_entry()]
    for entry in entries:
        (root / "ledger" / f"{entry['run_id']}.json").write_text(json.dumps(entry))
    if payload is None:
        payload = {"built_at": "2026-12-03T01:00:00+0800", "gate": 1.03,
                   "ledger_dir": "benchmarks/ledger",
                   "cycles": [_cycle(e) for e in entries]}
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "live-cycles-data.js").write_text(
        "/* generated */\nwindow.__CYCLES__ = " + json.dumps(payload) + ";\n")
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_live_cycles_data(rep, [str(tree)], counts)
    return rep, counts


def test_a_bundle_projected_from_the_ledger_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == counts[2] == 15
    assert counts[3] == 0


def test_a_stale_b8_candidate_is_a_drift(tmp_path):
    entry = _entry()
    cycle = _cycle(entry)
    cycle["cases"]["decode_b8"]["candidate"] = 74.5
    payload = {"gate": 1.03, "ledger_dir": "benchmarks/ledger", "cycles": [cycle]}

    rep, _ = _scan(_tree(tmp_path, payload=payload))

    assert len(rep) == 1
    assert rep[0]["check"] == "A25-live-cycles-drift"
    assert "decode_b8.candidate" in rep[0]["msg"]
    assert "74.5" in rep[0]["msg"] and "78.76" in rep[0]["msg"]


def test_a_missing_cycle_is_counted(tmp_path):
    payload = {"gate": 1.03, "ledger_dir": "benchmarks/ledger", "cycles": []}

    rep, _ = _scan(_tree(tmp_path, payload=payload))

    assert len(rep) == 1
    assert "inlines 0 cycle(s), the ledger has 1" in rep[0]["msg"]


def test_a_row_renamed_and_out_of_order_is_a_drift(tmp_path):
    first, second = _entry(), _entry("900002")
    payload = {"gate": 1.03, "ledger_dir": "benchmarks/ledger",
               "cycles": [_cycle(second), _cycle(first)]}

    rep, _ = _scan(_tree(tmp_path, entries=[first, second], payload=payload))

    assert len(rep) == 1
    assert "run_id" in rep[0]["msg"]


def test_the_payload_gate_and_ledger_dir_bind(tmp_path):
    payload = {"gate": 1.05, "ledger_dir": "somewhere/else",
               "cycles": [_cycle(_entry())]}

    rep, _ = _scan(_tree(tmp_path, payload=payload))

    assert len(rep) == 1
    assert "payload gate" in rep[0]["msg"] and "payload ledger_dir" in rep[0]["msg"]


def test_an_unparseable_bundle_is_unreadable(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "dashboard" / "live-cycles-data.js").write_text(
        "window.__CYCLES__ = {not json;")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 1]
