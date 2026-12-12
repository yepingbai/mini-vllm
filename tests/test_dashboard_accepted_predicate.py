"""A row is a claim: the cumulative chain and version bundles re-derive it.

``load_cycles`` used to accept a row on the literal string ``decision ==
"accepted"`` plus any parseable ``perf_index``.  That one predicate feeds two
permanent things -- the cumulative chain (each accepted row multiplies every
headline number forever) and the immutable version bundles under
``results/versions/vNNN`` -- so a hand-written, copy-pasted or foreign row could
mint a version and move the headline with no evidence behind it.

These tests pin the re-derivation: the row must say accepted *and* its own
fields must not contradict that (own gates, own accuracy verdict, no failure
reasons, all three gate cases present with finite values).

The archive-compatibility test is the important one: the predicate may only
read fields every legacy row has, because seven of the eight accepted rows
predate ``config``/``rounds``/floors.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_dashboard as dash  # noqa: E402
from scripts import version_snapshot as snap  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"


def _ledger_accepted() -> list[dict]:
    """The archive's accepted rows, straight from the append-only ledger.

    The counts live here rather than in a pinned literal: every accepted cycle
    moves them, and a fixture that has to be edited on each accept is a fixture
    that gets edited without being read.
    """
    rows = [json.loads(path.read_text()) for path in sorted(LEDGER.glob("*.json"))]
    return [row for row in rows if row.get("decision") == "accepted"]


def _side(tok_s: float, ttft_ms: float) -> dict:
    return {
        "primary_tok_s": tok_s,
        "out_tok_s": tok_s,
        "primary_tok_s_cv": 0.01,
        "ttft_p50_ms": ttft_ms,
        "ttft_cv": 0.01,
    }


def _row(run_id: str = "900001", **over) -> dict:
    entry = {
        "run_id": run_id,
        "created_at": "2026-11-30T23:00:00+0800",
        "decision": "accepted",
        "perf_index": 1.05,
        "branch": "bench-dev-improved-225001-agent1",
        "proposal_id": "p225",
        "reason": "synthetic row for the predicate tests",
        "metrics": {
            case: {
                "baseline": _side(10.0, 100.0),
                "candidate": _side(10.5, 99.0),
                "ratio_tok_s": 1.05,
                "ratio_ttft_base_over_candidate": 100.0 / 99.0,
            }
            for case in dash.CASES
        },
        "accuracy": {"exact": 12, "total": 12, "passed": True},
        # A real accepted row names the code it measured; version_snapshot now
        # refuses to freeze a bundle whose candidate/base sha is absent or the
        # em-dash sentinel load_cycles substitutes for one.
        "candidate": {"sha": "a" * 40, "branch": "bench-dev-improved-225001-agent1", "dirty": False},
        "baseline": {"sha": "b" * 40, "branch": "prerelease", "dirty": False},
        "gates": {
            "G0_scope": True,
            "G1_tests": None,
            "G2_accuracy": True,
            "G3_performance": True,
            "G4_reproducibility": True,
            "G5_review": True,
            "G6_merge": False,
        },
        "failure_reasons": [],
    }
    entry.update(over)
    return entry


def _ledger(tmp_path: Path, *rows: dict) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    return ledger


def _only(ledger: Path) -> dict:
    cycles = dash.load_cycles(ledger)
    assert len(cycles) == 1
    return cycles[0]


# --------------------------------------------------------------------------- #
# the false-green the fix closes
# --------------------------------------------------------------------------- #


def test_forged_row_mints_nothing_and_moves_nothing(tmp_path):
    """The exact row that used to add a version and +50% to the headline."""
    good = _row("900001")
    forged = {
        "run_id": "999999",
        # says accepted, contradicts itself in its own evidence
        "created_at": "2026-11-30T23:01:00+0800",
        "decision": "accepted",
        "perf_index": 1.5,
        "metrics": {},
        "gates": {},
        "failure_reasons": ["decode_b8_regressed:0.500", "perf_index_not_finite:nan"],
    }
    ledger = _ledger(tmp_path, good, forged)
    cycles = dash.load_cycles(ledger)
    by_id = {c["run_id"]: c for c in cycles}
    assert by_id["900001"]["accepted"] is True
    assert by_id["999999"]["accepted"] is False
    assert by_id["900001"]["cumulative"] == pytest.approx(1.05)
    assert by_id["999999"]["cumulative"] == pytest.approx(1.05)


def test_forged_row_creates_no_version_bundle(tmp_path):
    """``version_snapshot`` mints bundles from ``cycle["accepted"]``."""
    ledger = _ledger(
        tmp_path,
        _row("900001"),
        {
            "run_id": "999999",
            "decision": "accepted",
            "perf_index": 1.5,
            "metrics": {},
            "gates": {},
            "failure_reasons": ["perf_index_not_finite:nan"],
        },
    )
    versions = tmp_path / "versions"
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)
    assert [item["run_id"] for item in result["created"]] == ["900001"]
    assert [item["version"] for item in result["created"]] == ["v001"]
    manifests = [json.loads(p.read_text()) for p in versions.glob("*/manifest.json")]
    assert [m["run_id"] for m in manifests] == ["900001"]


# --------------------------------------------------------------------------- #
# each contradiction on its own
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "override",
    [
        pytest.param({"gates.G2_accuracy": False}, id="g2-false"),
        pytest.param({"gates.G3_performance": False}, id="g3-false"),
        pytest.param({"gates.G4_reproducibility": False}, id="g4-false"),
        pytest.param({"gates.G1_tests": False}, id="g1-false"),
        pytest.param({"accuracy.passed": False}, id="accuracy-failed"),
        pytest.param({"failure_reasons": ["decode_b8_regressed:0.500"]}, id="failure-reasons"),
        pytest.param({"perf_index": None}, id="no-perf-index"),
        pytest.param({"perf_index": "NaN"}, id="nan-perf-index"),
        pytest.param({"metrics": {}}, id="no-cases"),
    ],
)
def test_any_self_contradiction_refuses_acceptance(tmp_path, override):
    row = _row("900001")
    for dotted, value in override.items():
        head, _, leaf = dotted.partition(".")
        if leaf:
            row[head] = dict(row[head])
            row[head][leaf] = value
        else:
            row[head] = value
    assert _only(_ledger(tmp_path, row))["accepted"] is False


def test_missing_single_case_refuses_acceptance(tmp_path):
    row = _row("900001")
    del row["metrics"]["decode_b8"]
    cycle = _only(_ledger(tmp_path, row))
    assert cycle["cases"]["decode_b8"]["baseline"] is None
    assert cycle["accepted"] is False


def test_case_block_without_finite_values_refuses_acceptance(tmp_path):
    row = _row("900001")
    row["metrics"]["prefill_512"] = {"baseline": {}, "candidate": {}}
    assert _only(_ledger(tmp_path, row))["accepted"] is False


# --------------------------------------------------------------------------- #
# what must NOT change
# --------------------------------------------------------------------------- #


def test_g6_merge_false_is_still_accept_worthy(tmp_path):
    """Legacy accepted rows carry G6_merge false -- it is a later, not a gate."""
    row = _row("900001")
    assert row["gates"]["G6_merge"] is False
    assert _only(_ledger(tmp_path, row))["accepted"] is True


def test_null_g1_and_g4_are_not_contradictions(tmp_path):
    row = _row("900001")
    row["gates"]["G1_tests"] = None
    row["gates"]["G4_reproducibility"] = None
    assert _only(_ledger(tmp_path, row))["accepted"] is True


def test_failure_reasons_are_surfaced_on_the_record(tmp_path):
    row = _row("900001", failure_reasons=["decode_b8_regressed:0.500"])
    assert _only(_ledger(tmp_path, row))["failure_reasons"] == ["decode_b8_regressed:0.500"]


# --------------------------------------------------------------------------- #
# the archive must not churn
# --------------------------------------------------------------------------- #


def test_the_real_archive_keeps_eight_accepted_rows_and_its_chain():
    """Name kept: an archived gate record cites this test id (the count is now
    derived, because the archive keeps growing)."""
    cycles = dash.load_cycles()
    accepted = [c for c in cycles if c["accepted"]]
    rows = _ledger_accepted()
    assert len(cycles) >= 105
    # The predicate may drop a row that contradicts its own evidence, so this is
    # the strongest form of the old count assertion: every accepted ledger row
    # is still accepted, and nothing else is.
    assert sorted(c["run_id"] for c in accepted) == sorted(row["run_id"] for row in rows)
    assert accepted[-1]["cumulative"] == pytest.approx(
        math.prod(row["perf_index"] for row in rows), rel=1e-12
    )
    assert all(not c["failure_reasons"] for c in accepted)
