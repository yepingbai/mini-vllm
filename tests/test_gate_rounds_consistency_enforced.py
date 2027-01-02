"""Regression test: a gate must not claim a consistency rule it never applied.

``decide()`` only evaluates the consistency rule (the median of the per-round
``perf_index`` must exceed 1.0) when two or more rounds exist, yet
``comparison.json`` recorded ``config.consistency.enabled = not --no-consistency``
regardless of the round count.  So ``run_gate.py --rounds 1`` produced an
artifact that claimed an enforced consistency rule for a run in which no round
was ever compared, and the run could still pass: ``decide`` returned
``perf_index`` 1.10 with an *empty* reason list.  ``RELEASE_STANDARD.md:220``
requires the recorded acceptance function to be the one that actually judged the
measurement (that is why ``min_perf_index``/``max_cv``/``floors`` are copied into
``config`` at all), so a single-round run must either opt out explicitly or fail
closed.

The two CLI tests are the real path: ``--rounds 1`` must refuse *before* any
worktree, engine or artifact exists (the ``--out`` directory is never created),
while ``--rounds 4`` must still reach the measurement phase.  They are cheap
because they name a model directory that does not exist, so the round-4 run dies
at its provenance step instead of burning a timing gate; the assertion is on
*which* failure happened, not on the exit code alone.

These tests are synthetic: no model, no server, no real gate run.
"""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

from scripts import run_gate

ROOT = run_gate.ROOT


def _side(value: float) -> dict:
    return {
        "primary_tok_s": value,
        "primary_tok_s_cv": 0.01,
        "ttft_cv": 0.01,
        "samples": 4,
        "decode_tok_s": value,
        "decode_tok_s_values": [value] * 4,
    }


def _metrics(ratio: float = 1.10) -> dict:
    """A pooled comparison that clears every case floor and the bar on its own."""
    return {
        "decode_b1": {"baseline": _side(100.0), "candidate": _side(100.0 * ratio),
                      "ratio_tok_s": ratio},
        "decode_b8": {"baseline": _side(700.0), "candidate": _side(700.0 * ratio),
                      "ratio_tok_s": ratio},
        "prefill_512": {"baseline": _side(50.0), "candidate": _side(50.0),
                        "ratio_ttft_base_over_candidate": ratio},
    }


def _args(**overrides) -> SimpleNamespace:
    base = dict(max_cv=0.08, sentinel_max_cv=0.20, sentinel_min_ratio=0.90,
                min_perf_index=1.03, min_samples=2, no_consistency=False, rounds=4)
    base.update(overrides)
    return SimpleNamespace(**base)


def _cli(tmp_path, rounds: int, *extra: str) -> subprocess.CompletedProcess:
    """Invoke the real gate CLI on a model directory that does not exist."""
    out = tmp_path / f"gate-{rounds}"
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_gate.py"),
         "--candidate-repo", str(ROOT),
         "--baseline-ref", "HEAD",
         "--model", str(tmp_path / "no-such-model"),
         "--out", str(out),
         "--rounds", str(rounds), *extra],
        cwd=ROOT, capture_output=True, text=True, timeout=180,
    )


# --------------------------------------------------------------------------- #
# decide(): the verdict a single round may not produce
# --------------------------------------------------------------------------- #


def test_single_round_cannot_claim_the_consistency_rule() -> None:
    """--rounds 1 with the rule nominally on is a fail-closed verdict."""
    perf_index, reasons = run_gate.decide(
        _metrics(), [{"perf_index": 1.10}], _args(rounds=1), set()
    )
    assert perf_index is not None and perf_index > 1.03
    assert "consistency_not_enforced:rounds=1<2" in reasons
    assert not run_gate.verdict(reasons)


def test_single_round_stays_available_with_the_explicit_opt_out() -> None:
    """--no-consistency remains the documented way to run one round."""
    perf_index, reasons = run_gate.decide(
        _metrics(), [{"perf_index": 1.10}], _args(rounds=1, no_consistency=True), set()
    )
    assert perf_index is not None
    assert reasons == []
    assert run_gate.verdict(reasons)


def test_two_rounds_are_enough_to_enforce() -> None:
    """The guard is about enforceability, not about the default round count."""
    rounds = [{"perf_index": 1.10}, {"perf_index": 1.08}]
    _, reasons = run_gate.decide(_metrics(), rounds, _args(rounds=2), set())
    assert not any(r.startswith("consistency_not_enforced") for r in reasons)
    assert reasons == []


def test_config_flag_tracks_enforceability_not_the_request() -> None:
    """``enforced`` is false exactly where the rule cannot be judged."""
    assert run_gate.consistency_enforced(_args(rounds=1)) is False
    assert run_gate.consistency_enforced(_args(rounds=1, no_consistency=True)) is False
    assert run_gate.consistency_enforced(_args(rounds=2)) is True
    assert run_gate.consistency_enforced(_args(rounds=4)) is True


def test_acceptance_thresholds_are_unchanged(monkeypatch) -> None:
    """Pinned defaults: this patch must not move the bar it fails closed on."""
    monkeypatch.setattr(sys, "argv", ["run_gate.py", "--out", "/tmp/gate-pin", "--model", "m"])
    args = run_gate.parse_args()
    assert args.rounds == 4          # the default round count is untouched
    assert args.reps == 1
    assert args.min_perf_index == 1.03
    assert args.max_cv == 0.08
    assert args.no_consistency is False
    assert run_gate.CASE_FLOORS == {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
    assert run_gate.CONSISTENCY_RULE == "median"
    assert run_gate.CONSISTENCY_THRESHOLD == 1.0
    assert run_gate.MIN_ROUNDS_FOR_CONSISTENCY == 2


# --------------------------------------------------------------------------- #
# main(): the real CLI path
# --------------------------------------------------------------------------- #


def test_cli_refuses_a_single_round_before_any_work(tmp_path) -> None:
    """`--rounds 1` exits non-zero with the machine-readable reason."""
    proc = _cli(tmp_path, 1)
    assert proc.returncode != 0
    blob = proc.stdout + proc.stderr
    assert "consistency_not_enforced:rounds=1<2" in blob
    # Refusal happens before anything is materialised: no --out directory, no
    # worktree, no comparison artifact that could be mistaken for a verdict.
    assert not (tmp_path / "gate-1").exists()


def test_cli_still_lets_four_rounds_reach_the_measurement_phase(tmp_path) -> None:
    """The default round count is untouched: it fails later, for its own reason."""
    proc = _cli(tmp_path, 4)
    assert proc.returncode != 0  # the model directory does not exist
    blob = proc.stdout + proc.stderr
    assert "consistency_not_enforced" not in blob
    # ... and it got far enough to build the artifact directory, i.e. past the guard.
    assert (tmp_path / "gate-4").exists()


def test_cli_single_round_with_the_opt_out_also_proceeds(tmp_path) -> None:
    """--no-consistency --rounds 1 must keep working (the documented escape hatch)."""
    proc = _cli(tmp_path, 1, "--no-consistency")
    assert proc.returncode != 0  # still the missing model, not the round count
    blob = proc.stdout + proc.stderr
    assert "consistency_not_enforced" not in blob
    assert (tmp_path / "gate-1").exists()
