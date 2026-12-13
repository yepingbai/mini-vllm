"""Pin that a ``top_p == 1.0`` row stays a **no-op inside a mixed batch**.

MARKER: top-p-mixed-batch-noop-pin-131

``_apply_top_p`` starts with ``if bool((top_p >= 1.0).all()): return logits``.
That guard is whole-batch: the moment one row asks for ``top_p < 1`` the batch
takes the sort/softmax/scatter path, and every other row is filtered with *its
own* threshold.  A row whose own threshold is 1.0 must therefore come out
bit-identical to its input -- every token, at its own index, value unchanged --
even though it is now sharing the filtering path.

This is the shape production builds.  ``model_runner.prepare_sample`` writes
``top_p = 1.0`` for every greedy request and the real value for sampling ones,
so any batch that mixes greedy and sampling -- or two API requests with
different ``top_p`` -- contains such a row next to restrictive rows.

The hole: turning the guard into ``.any()`` (an ``all``/``any`` slip) makes the
whole batch return early as soon as *one* row has ``top_p == 1.0``, so the
restrictive rows' nuclei are silently ignored and they sample from the full
vocabulary.  Every call still returns an in-range token; nothing raises.
``test_top_p_one_is_noop`` only covers a homogeneous ``[1.0]`` batch, where
``.all()`` happens to return early and where ``.any()`` is also true, and
``test_top_p_is_applied_per_row`` uses ``[0.5, 0.9]``, where ``.any()`` is
false.  Both therefore keep passing under the mutation.

The oracle below is a float64 python loop over the cumulative mass and shares no
tensor op with the implementation.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers.sampler import Sampler, _apply_top_p  # noqa: E402

MARKER = "top-p-mixed-batch-noop-pin-131"
SEED = 131

#: The row that must survive the mixed batch untouched: no token dominates.
NOOP_ROW = [1.0, 0.8, 0.6, 0.4, 0.2]
#: At top_p=0.5 only token 2 survives (its own p ~ 0.68).
RESTRICTIVE_ROW = [1.0, 0.5, 2.5, -1.0, 0.0]
RESTRICTIVE_TOP_P = 0.5
RESTRICTIVE_ARGMAX = 2
#: At top_p=0.9 tokens {2, 1, 3, 0} survive (mass before the last one is 0.896).
MID_ROW = [0.0, 1.0, 2.0, 0.5, -1.0]
MID_TOP_P = 0.9

#: (row, its own top_p) for the two restrictive rows of the mixed batch.
RESTRICTIVE = [(RESTRICTIVE_ROW, RESTRICTIVE_TOP_P), (MID_ROW, MID_TOP_P)]


def _probabilities(row):
    """float64 softmax of one python row (max-shifted, no torch)."""
    peak = max(row)
    weights = [math.exp(value - peak) for value in row]
    total = sum(weights)
    return [weight / total for weight in weights]


def _reference_kept_indices(row, top_p):
    """Token indices the nucleus rule keeps, in float64 and without tensors."""
    probs = _probabilities(row)
    order = sorted(range(len(row)), key=lambda i: -row[i])
    kept, cumulative = set(), 0.0
    for token_index in order:
        # A token survives when the mass *before* it is still inside the
        # nucleus, so the boundary token is kept too.
        if cumulative <= top_p:
            kept.add(token_index)
        cumulative += probs[token_index]
    return kept


def _mixed_batch(noop_position):
    """Three rows, the 1.0 row inserted at ``noop_position`` (0..2)."""
    rows, top_ps = [], []
    restrictive = list(RESTRICTIVE)
    for position in range(3):
        if position == noop_position:
            rows.append(NOOP_ROW)
            top_ps.append(1.0)
        else:
            row, top_p = restrictive.pop(0)
            rows.append(row)
            top_ps.append(top_p)
    return rows, top_ps


@pytest.mark.parametrize("noop_position", [0, 1, 2])
def test_mixed_batch_leaves_the_top_p_one_row_bit_identical(noop_position):
    rows, top_ps = _mixed_batch(noop_position)
    logits = torch.tensor(rows, dtype=torch.float32)
    filtered = _apply_top_p(logits.clone(), torch.tensor(top_ps))

    # The 1.0 row: every token kept, at its own index, with its own value.
    assert torch.isfinite(filtered[noop_position]).all(), filtered[noop_position].tolist()
    assert torch.equal(filtered[noop_position], logits[noop_position]), (
        "a top_p=1.0 row changed while sharing the batch",
        filtered[noop_position].tolist(),
    )

    # Every restrictive row: exactly its own nucleus, from its own threshold.
    for row_index, (row, top_p) in enumerate(zip(rows, top_ps)):
        if row_index == noop_position:
            continue
        kept = _reference_kept_indices(row, top_p)
        finite = {i for i in range(logits.size(1)) if torch.isfinite(filtered[row_index, i])}
        assert finite == kept, (top_p, sorted(finite), sorted(kept))
        assert len(kept) < len(row), "the restrictive row must really lose tokens"
        for index in finite:
            assert filtered[row_index, index].item() == logits[row_index, index].item()


def test_sampler_mixed_batch_filters_only_the_restrictive_row():
    """Behavioural form: the restrictive row can only draw its nucleus token,
    while the top_p=1.0 row still reaches every vocabulary position."""
    torch.manual_seed(SEED)
    logits = torch.tensor([NOOP_ROW, RESTRICTIVE_ROW], dtype=torch.float32)
    temperatures = torch.tensor([1.0, 1.0])
    top_ks = torch.tensor([-1, -1])
    top_ps = torch.tensor([1.0, RESTRICTIVE_TOP_P])

    seen_noop, seen_restrictive = set(), set()
    for _ in range(200):
        out = Sampler()(logits, temperatures, top_ks, top_ps)
        seen_noop.add(int(out[0]))
        seen_restrictive.add(int(out[1]))

    # top_p=1.0 means "no nucleus": all five positions are reachable.
    assert seen_noop == set(range(len(NOOP_ROW))), sorted(seen_noop)
    # top_p=0.5 on that row keeps only the argmax.
    assert seen_restrictive == {RESTRICTIVE_ARGMAX}, sorted(seen_restrictive)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


#: Production vocabulary size (Qwen3-0.6B).  The two small sizes below it are
#: there to show *why* the pin above is green: the defect is invisible until the
#: row's fp32 exclusive prefix sum has enough terms to round above 1.0.
PRODUCTION_VOCAB = 151936
VOCAB_SIZES = [5, 4096, PRODUCTION_VOCAB]
#: Seed of the row below.  Fixed so the lost-position count is a constant, not a
#: draw: this file must not be flaky in either direction.
ROW_SEED = 7


def _production_shaped_batch(vocab):
    """A ``top_p == 1.0`` row beside a restrictive one, at production width.

    Row 0 is the no-op row: an untempered random row, no token dominating, so
    its nucleus at ``top_p == 1.0`` is the whole vocabulary.  Row 1 is peaked
    over the first half so its own ``top_p == 0.9`` nucleus is a real, small
    kept set -- the mixing partner the defect needs.
    """
    generator = torch.Generator().manual_seed(ROW_SEED)
    logits = torch.randn(2, vocab, generator=generator) * 2.0
    logits[1, : vocab // 2] += 4.0
    top_ps = torch.tensor([1.0, 0.9])
    return logits, top_ps


@pytest.mark.parametrize("vocab", VOCAB_SIZES)
def test_top_p_one_row_is_a_noop_at_every_vocabulary_size(vocab):
    """The 1.0 row is bit-identical to its input, at every width.

    This is the same invariant as
    ``test_mixed_batch_leaves_the_top_p_one_row_bit_identical``, but with a row
    wide enough to expose the fp32 accumulation: ``probs.cumsum(-1) - probs`` is
    an exclusive prefix sum, so it evaluates ``1 - p_last`` and rounds *above*
    1.0 once the vocabulary is long enough.  Comparing that value against a
    ``top_p`` of exactly 1.0 then drops the tail of a row that asked for no
    nucleus at all.  Measured on this tree before the ``top_p < 1.0`` conjunct:
    V=5 loses 0 ids, V=4096 loses 3, V=151936 loses 548 (first at position 52,
    mass 1.39e-6).
    """
    logits, top_ps = _production_shaped_batch(vocab)
    filtered = _apply_top_p(logits.clone(), top_ps)

    assert torch.isfinite(filtered[0]).all(), (
        "a top_p=1.0 row lost positions at vocab %d: %d of %d"
        % (vocab, int((~torch.isfinite(filtered[0])).sum()), vocab)
    )
    assert torch.equal(filtered[0], logits[0]), (
        "a top_p=1.0 row changed while sharing the batch at vocab %d" % vocab
    )

    # The identity that makes the assertion above non-flaky: the dropped mass is
    # the fp32 normalisation overshoot, so it is bounded by float32 epsilon and
    # is *not* zero at large V -- which is exactly the bug.
    total = torch.softmax(logits[0], dim=-1).sum().item()
    assert math.isclose(total, 1.0, abs_tol=2e-7), total


@pytest.mark.parametrize("vocab", [4096, PRODUCTION_VOCAB])
def test_restrictive_row_keeps_exactly_its_nucleus_at_production_width(vocab):
    """The conjunct must not widen a restrictive row's support.

    ``(top_p < 1.0)`` is true for every restrictive row, so its mask has to be
    bit-identical to the un-conjuncted one.  The oracle is the same float64
    python loop the rest of the file uses and shares no tensor op with the
    implementation.
    """
    logits, top_ps = _production_shaped_batch(vocab)
    filtered = _apply_top_p(logits.clone(), top_ps)

    row = logits[1].tolist()
    kept = _reference_kept_indices(row, float(top_ps[1]))
    finite = {i for i in range(vocab) if torch.isfinite(filtered[1, i])}
    assert len(kept) < vocab // 2, "the restrictive row must really lose tokens"

    # The float64 oracle and the fp32 implementation may disagree on the
    # *boundary* token, whose exclusive prefix sum sits inside float32
    # rounding of ``top_p``.  That is a property of the nucleus rule itself and
    # predates the conjunct, so it is pinned rather than asserted away: any
    # symmetric difference has to sit on the boundary band and stay tiny
    # (measured: 0 tokens at V=4096, 2 at V=151936, both at mass_before ~= 0.9).
    # The band is 1e-4, not an epsilon: the two sums accumulate over ~20k terms,
    # so float32's own error on ``mass_before`` is already ~1.2e-5 there.
    probs = _probabilities(row)
    order = sorted(range(vocab), key=lambda i: -row[i])
    mass_before, cumulative = {}, 0.0
    for index in order:
        mass_before[index] = cumulative
        cumulative += probs[index]
    mismatch = finite ^ kept
    assert len(mismatch) <= 4, (
        "restrictive row's kept set moved at vocab %d: %d vs %d, %d disagree"
        % (vocab, len(finite), len(kept), len(mismatch))
    )
    for index in mismatch:
        assert abs(mass_before[index] - float(top_ps[1])) <= 1e-4, (
            "a non-boundary token moved at vocab %d: index %d, mass_before %r, top_p %r"
            % (vocab, index, mass_before[index], float(top_ps[1]))
        )
