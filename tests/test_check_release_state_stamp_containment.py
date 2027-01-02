"""A stamp that is not in the archive is not evidence.

``_accepted_test_evidence_unbound`` replays ``pytest.json`` beside the cited
``gate_artifact`` and certifies a ``G1_tests: True`` square when it is green.
Until now the only containment test on that path was a *label*: ``is_relative_to``
is a lexical prefix comparison, so a traversing or absolute citation, or a
symlinked stamp, read a file outside the repository and certified the row with
it.  These tests pin the resolved-containment judgement that closes all three.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import load_cycles  # noqa: E402
from scripts.check_release_state import (  # noqa: E402
    _accepted_test_evidence_unbound,
    load,
)


def _cycle(run_id, decision="accepted", g1=True):
    return {
        "run_id": run_id,
        "created_at": "2026-12-04T10:00:00+0800",
        "decision": decision,
        "gates": {"G1_tests": g1, "G2_accuracy": True, "G3_performance": True},
    }


def _repo_with_gate_dir(tmp_path, run_id="1"):
    root = tmp_path / "repo"
    (root / "benchmarks/results/gates" / run_id).mkdir(parents=True)
    return root


def _green_stamp(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir(exist_ok=True)
    (outside / "pytest.json").write_text('{"passed": true}', encoding="utf-8")
    return outside


def test_a_traversing_gate_artifact_is_not_evidence(tmp_path):
    # Five ".." climb out of ``repo``; textually the citation still looks
    # repo-relative, which is exactly what ``is_relative_to`` used to bless.
    root = _repo_with_gate_dir(tmp_path)
    _green_stamp(tmp_path)
    artifact = "benchmarks/results/gates/1/../../../../../outside/comparison.json"
    bad = _accepted_test_evidence_unbound(
        [_cycle("999101")], {"999101": {"gate_artifact": artifact}}, root
    )
    assert len(bad) == 1, bad
    assert "999101" in bad[0]


def test_an_absolute_artifact_outside_the_repo_is_not_evidence(tmp_path):
    root = _repo_with_gate_dir(tmp_path)
    outside = _green_stamp(tmp_path)
    artifact = str(outside / "comparison.json")
    bad = _accepted_test_evidence_unbound(
        [_cycle("999102")], {"999102": {"gate_artifact": artifact}}, root
    )
    assert len(bad) == 1, bad
    assert "999102" in bad[0]


def test_a_symlinked_stamp_is_not_evidence(tmp_path):
    # The citation is genuinely repo-relative; only the file it names is a link
    # to a green stamp outside the tree.  ``read_text`` follows it.
    root = _repo_with_gate_dir(tmp_path)
    outside = _green_stamp(tmp_path)
    os.symlink(outside / "pytest.json", root / "benchmarks/results/gates/1/pytest.json")
    artifact = "benchmarks/results/gates/1/comparison.json"
    bad = _accepted_test_evidence_unbound(
        [_cycle("999103")], {"999103": {"gate_artifact": artifact}}, root
    )
    assert len(bad) == 1, bad
    assert "999103" in bad[0]


def test_a_symlink_loop_is_not_evidence(tmp_path):
    # ``resolve()`` on a cycle raises RuntimeError (3.11/3.12) or OSError (3.13);
    # either way the report must survive: a crash here loses the go/no-go signal
    # for the whole release check.
    root = _repo_with_gate_dir(tmp_path, run_id="2")
    os.symlink("pytest.json", root / "benchmarks/results/gates/2/pytest.json")
    artifact = "benchmarks/results/gates/2/comparison.json"
    bad = _accepted_test_evidence_unbound(
        [_cycle("999104")], {"999104": {"gate_artifact": artifact}}, root
    )
    assert len(bad) == 1, bad


def test_the_four_real_g1_rows_stay_green():
    entries = {p.stem: load(p) for p in sorted((ROOT / "benchmarks/ledger").glob("*.json"))}
    cycles = load_cycles(ROOT / "benchmarks/ledger")
    examined = [c["run_id"] for c in cycles
                if c["decision"] == "accepted"
                and (c["gates"] if isinstance(c["gates"], dict) else {}).get("G1_tests") is True]
    # 172002 / 091641 / 033005 / 082254 today; the archive is append-only, so
    # only the non-emptiness is pinned -- the verdict is pinned to stay empty.
    assert len(examined) >= 4, examined
    assert _accepted_test_evidence_unbound(cycles, entries, ROOT) == []


def test_a_rejected_row_citing_tmp_is_not_judged():
    # 124848 and 130141 really do cite /tmp (130141 with G1_tests: true).  They
    # are rejected, so the anchor skips them before it ever resolves a path;
    # the new containment rule must not resurrect them as problems.
    entries = {
        "124848": {"gate_artifact": "/tmp/gate124848/comparison.json"},
        "130141": {"gate_artifact": "/tmp/gate130141/comparison.json"},
    }
    cycles = [_cycle("124848", decision="rejected", g1=None),
              _cycle("130141", decision="rejected", g1=True)]
    assert _accepted_test_evidence_unbound(cycles, entries, ROOT) == []
    for run_id in ("124848", "130141"):
        row = load(ROOT / "benchmarks/ledger" / f"{run_id}.json")
        assert row.get("decision") == "rejected", row.get("decision")
        assert str(row.get("gate_artifact") or "").startswith("/tmp/"), row.get("gate_artifact")
