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
