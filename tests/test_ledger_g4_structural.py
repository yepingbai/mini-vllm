"""G4 must be a structural reproducibility check, not a scan for "cv" in prose.

The old rule (``record_ledger.py:48``: ``not any("cv" in r ...)``) recorded
``G4_reproducibility: true`` for cycles whose only evidence is ``no_gate.json``
with ``metrics: null`` (110009, 113036, 114011, 115006, 125347, 130009), and it
forced authors to launder wording instead of showing a clean CV record — a
regression test even pinned the laundering.  Because the scan is textual, a
reason such as ``recovered_from_cv_noise`` silently zeroed the gate as well.

These tests pin ``scripts.record_ledger.reproducibility``:

* ``None``  - not assessed: a ``no_gate`` cycle, or a legacy entry with no
              ``kind`` and no ``metrics`` at all;
* ``False`` - measured and not reproducible: an anchored CV-breach reason, a
              dropped (NaN/Inf/non-positive) sample, a ``gate_comparison``
              that never emitted metrics, or a case/side without a finite
              ``primary_tok_s_cv``/``ttft_cv``;
* ``True``  - only for a complete, clean measurement.

The replay cases read the archived gate evidence in place (read-only); no model,
no server, no git.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from scripts import record_ledger

GATES = Path(__file__).resolve().parent.parent / "benchmarks" / "results" / "gates"

#: Archived index gates that really ran: their G4 must stay True.
REAL_COMPARISONS = (
    "054005",
    "063006",
    "104009",
    "105009",
    "111014",
    "112001",
    "120804",
    "122800",
    "123839",
)

#: Cycles that burned no gate: the evidence is no_gate.json with metrics=null.
NO_GATE = ("110009", "113036", "114011", "115006", "125347", "130009")

#: One archived comparison used as the clean base for the synthetic cases.
CLEAN = "104009"


def _gate(rel: str) -> dict:
    return json.loads((GATES / rel).read_text())


def _clean() -> dict:
    return _gate(f"{CLEAN}/comparison.json")


@pytest.mark.parametrize("run_id", REAL_COMPARISONS)
def test_replay_real_comparison_stays_true(run_id: str) -> None:
    comparison = _gate(f"{run_id}/comparison.json")
    assert comparison["metrics"]
    assert record_ledger.reproducibility(comparison) is True


@pytest.mark.parametrize("run_id", NO_GATE)
def test_replay_no_gate_is_not_measured(run_id: str) -> None:
    evidence = _gate(f"{run_id}/no_gate.json")
    assert evidence["kind"] == "no_gate"
    assert evidence["metrics"] is None
    assert record_ledger.reproducibility(evidence) is None


def test_no_metrics_is_not_measured_but_an_invalid_gate_is_false() -> None:
    # Legacy no-proposal entries carry no kind: genuinely unmeasured.
    for metrics in (None, {}):
        assert record_ledger.reproducibility(
            {"metrics": metrics, "failure_reasons": []}
        ) is None
    # A gate that ran but crashed before emitting metrics is invalid, not green.
    for metrics in (None, {}):
        assert record_ledger.reproducibility(
            {"kind": "gate_comparison", "metrics": metrics, "failure_reasons": []}
        ) is False


@pytest.mark.parametrize(
    "reason",
    [
        "decode_b8.candidate.primary_tok_s_cv=0.115>0.08",
        "decode_b8.baseline.primary_tok_s_cv=0.100>0.08",
        "decode_b1.candidate.ttft_cv=0.091>0.08",
        "prefill_512.baseline.ttft_cv=0.200>0.200",
    ],
)
def test_anchored_cv_breach_is_false(reason: str) -> None:
    comparison = _clean()
    comparison["failure_reasons"].append(reason)
    assert record_ledger.reproducibility(comparison) is False


def test_unusable_sample_is_false() -> None:
    """A NaN/Inf/non-positive sample cannot certify reproducibility."""
    comparison = _clean()
    comparison["failure_reasons"].extend(
        [
            "unusable_sample:decode_b8.candidate.ttft_p50_ms_0=0.0",
            "unusable_sample:decode_b8.baseline.out_tok_s_1=nan",
        ]
    )
    assert record_ledger.reproducibility(comparison) is False


def test_in_word_cv_is_not_a_breach() -> None:
    """The old substring scan failed these; the structural check must not."""
    comparison = _clean()
    comparison["failure_reasons"].extend(
        [
            "recovered_from_cv_noise",
            "no cv issue observed in this cycle",
            "unusable_cv_history",
            "decode_b8.candidate.primary_tok_s_cvx=0.5",
        ]
    )
    assert all("cv" in r for r in comparison["failure_reasons"][-4:])
    assert record_ledger.reproducibility(comparison) is True


def test_a_declared_sentinel_cv_stays_true() -> None:
    """RELEASE_STANDARD section 4.3 allows sentinel CV up to 0.20.

    Thresholding the raw CV at 0.08 here would wrongly fail accepted 011820,
    whose decode_b8 is a declared sentinel (CV 12.8%/11.5%).  Only the reason
    ``run_gate.decide`` already emitted may fail the gate.
    """
    comparison = _clean()
    comparison["failure_reasons"] = []
    for side, cv in (("baseline", 0.12799394050549656), ("candidate", 0.11455531290111544)):
        metrics = comparison["metrics"]["decode_b8"][side]
        assert cv > 0.08
        for key in ("primary_tok_s_cv", "ttft_cv"):
            if key in metrics:
                metrics[key] = cv
    assert record_ledger.reproducibility(comparison) is True


def test_missing_or_non_finite_cv_is_false() -> None:
    """A present key is not a measurement: null/NaN/Inf means unmeasured."""
    base = _clean()
    for key in ("primary_tok_s_cv", "ttft_cv"):
        for broken_value in (None, float("nan"), float("inf"), "0.01"):
            for case, side in (
                ("decode_b8", "candidate"),
                ("decode_b1", "baseline"),
                ("prefill_512", "candidate"),
            ):
                broken = copy.deepcopy(base)
                del broken["metrics"][case][side][key]
                assert record_ledger.reproducibility(broken) is False, (case, side, key)
                broken = copy.deepcopy(base)
                broken["metrics"][case][side][key] = broken_value
                assert record_ledger.reproducibility(broken) is False, (
                    case,
                    side,
                    key,
                    broken_value,
                )


def test_missing_side_block_is_false() -> None:
    broken = _clean()
    del broken["metrics"]["decode_b1"]["baseline"]
    assert record_ledger.reproducibility(broken) is False
    broken = _clean()
    broken["metrics"]["prefill_512"] = None
    assert record_ledger.reproducibility(broken) is False


def test_real_archived_sentinel_entry_stays_true() -> None:
    """011820 is the accepted entry a threshold-based rule would have broken."""
    ledger = json.loads(
        (
            Path(__file__).resolve().parent.parent
            / "benchmarks"
            / "ledger"
            / "011820.json"
        ).read_text()
    )
    assert ledger["decision"] == "accepted"
    assert ledger["gates"]["G4_reproducibility"] is True
    # The ledger keeps metrics and the reasons but not `kind`; that is the
    # legacy shape the function must read as "assessed and clean" here.
    assert record_ledger.reproducibility(ledger) is True


#: The exact strings ``run_gate.decide`` emits for the two round rules.
ROUNDS_INCOMPLETE = ("rounds_incomplete:3/4", "rounds_incomplete:0/4")


@pytest.mark.parametrize("reason", ROUNDS_INCOMPLETE)
def test_an_incomplete_round_set_cannot_earn_a_green_g4(reason: str) -> None:
    """A gate that never finished its rounds has no stability evidence.

    ``run_gate.decide`` fails such a run (cycle 220003), but G4 only counted
    CV breaches and unusable samples, so the ledger still stamped
    ``G4_reproducibility: true`` and ``gate_registry`` reported the cycle as
    ``measured_clean`` -- the one status quotable as "G4 assessed and clean".
    """
    comparison = _clean()
    comparison["failure_reasons"].append(reason)
    assert record_ledger.reproducibility(comparison) is False


@pytest.mark.parametrize("reason", ["rounds_not_consistent:0.990,1.000,1.010"])
def test_rounds_not_consistent_stays_reproducible(reason: str) -> None:
    """Inconsistent-but-complete rounds are reproducible, just slower.

    The median rule exists so one noisy round cannot veto a real win; archived
    entries such as 054005/063006 carry this reason and must stay green.  Only
    a *missing* round is an absence of evidence.
    """
    comparison = _clean()
    comparison["failure_reasons"].append(reason)
    assert record_ledger.reproducibility(comparison) is True


def test_rounds_reasons_do_not_disturb_the_archived_replays() -> None:
    """Adding the clause must not move a single archived verdict."""
    for run_id in REAL_COMPARISONS:
        comparison = _gate(f"{run_id}/comparison.json")
        reasons = comparison.get("failure_reasons") or []
        assert not any(
            isinstance(r, str) and r.startswith("rounds_incomplete:") for r in reasons
        ), run_id
        assert record_ledger.reproducibility(comparison) is True
