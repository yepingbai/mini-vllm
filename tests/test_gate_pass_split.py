"""Pin the gate's opposite-order pass split.

``run_gate.py`` cuts the round range in two passes that start the two servers in
opposite order, because A/A calibration showed the server started *second* is
~2% faster even with identical code.  Pooling the two passes only cancels that
bias when the passes are the same length; an unequal split leaves the leftover
on whichever side is the second server more often.

In the baseline-first pass the candidate is the second server.  The old
``(rounds + 1) // 2`` gave that pass the extra round of an odd ``--rounds``, so
the leftover landed on the candidate -- the direction that can turn a failing
gate into a passing one.
"""

from __future__ import annotations

import inspect

import scripts.run_gate as run_gate

ODD_ROUNDS = (1, 3, 5, 7, 9)
EVEN_ROUNDS = (2, 4, 6, 8)


def _pass_windows(rounds: int) -> list[tuple[str, int, int, tuple[str, str]]]:
    # Imported per call so a tree without the plan function fails these tests
    # one by one (and the source-level test below still runs) instead of
    # aborting collection for the whole file.
    from scripts.run_gate import pass_windows

    return pass_windows(rounds)


def _windows(rounds: int) -> list[tuple[int, int]]:
    return [(lo, hi) for _, lo, hi, _ in _pass_windows(rounds)]


def test_the_gate_no_longer_splits_rounds_with_the_ceiling_formula() -> None:
    """The gate must use the shared plan, not an inline ``(rounds + 1) // 2``.

    This is the assertion that fails on the old tree: ``main`` computed the
    split itself, and the formula gave the baseline-first pass the extra round
    of an odd count.
    """
    source = inspect.getsource(run_gate.main)
    assert "pass_windows(args.rounds)" in source, (
        "run_gate.main must build its passes from pass_windows() so the split "
        "arithmetic is pinned by a test instead of being duplicated inline"
    )
    assert "(args.rounds + 1) // 2" not in source, (
        "run_gate.main still carries the ceiling split: on an odd --rounds it "
        "gives baseline-first the extra round, where the candidate is the "
        "second server and inherits the ~2% bias"
    )


def test_odd_rounds_put_the_leftover_round_against_the_candidate() -> None:
    """The extra round of an odd count must go to candidate-first, not baseline-first.

    ``baseline-first`` starts baseline then candidate, so the candidate is the
    second server and inherits the ~2% advantage: the longer that pass is, the
    more the candidate is favoured.  For an odd count the two lengths can differ
    by at most one, and this pins which side gets it.
    """
    for rounds in ODD_ROUNDS:
        (base_lo, base_hi), (cand_lo, cand_hi) = _windows(rounds)
        base_len = base_hi - base_lo
        cand_len = cand_hi - cand_lo
        assert cand_len - base_len == 1, (
            f"rounds={rounds}: candidate-first runs {cand_len} round(s) and "
            f"baseline-first {base_len}; the leftover must sit on the pass where "
            f"the baseline is the second server, not on the one where the "
            f"candidate is"
        )
        assert base_len == rounds // 2


def test_the_previous_formula_is_what_favoured_the_candidate() -> None:
    """Document the defect numerically, independent of the module under test."""
    for rounds in ODD_ROUNDS:
        old_first = (rounds + 1) // 2
        new_first = rounds // 2
        assert old_first == new_first + 1
        # Old: baseline-first (candidate is second server) is the long pass.
        assert old_first > rounds - old_first
        # New: baseline-first is the short pass, so the leftover lands on the
        # baseline, i.e. against the candidate.
        assert new_first < rounds - new_first


def test_even_rounds_keep_the_documented_equal_split() -> None:
    """``--rounds 4`` (the release-standard geometry) must stay 2 + 2, unchanged."""
    for rounds in EVEN_ROUNDS:
        windows = _windows(rounds)
        assert windows == [(0, rounds // 2), (rounds // 2, rounds)]
        assert windows[0][1] - windows[0][0] == windows[1][1] - windows[1][0]
    assert _windows(4) == [(0, 2), (2, 4)]


def test_the_two_windows_tile_the_round_range_with_opposite_start_orders() -> None:
    """No round may be dropped, none may be measured twice, orders must mirror."""
    for rounds in range(1, 10):
        passes = _pass_windows(rounds)
        assert [label for label, *_ in passes] == ["baseline-first", "candidate-first"]
        assert passes[0][1] == 0 and passes[1][2] == rounds
        assert passes[0][2] == passes[1][1], f"rounds={rounds}: gap or overlap"
        assert passes[0][3] == tuple(reversed(passes[1][3]))
        assert passes[0][3] == ("baseline", "candidate")
        assert passes[1][3] == ("candidate", "baseline")


def test_a_non_positive_round_count_is_refused() -> None:
    for bad in (0, -1):
        try:
            _pass_windows(bad)
        except ValueError:
            continue
        raise AssertionError(
            f"pass_windows({bad}) should refuse; a zero-round pass plan measures nothing"
        )
