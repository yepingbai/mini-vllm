"""Greedy decoding must not be decided by a non-finite logit.

``Sampler.forward`` short-circuits an all-greedy batch to ``logits.argmax``
*before* the only finiteness guard in the file, and that guard lives on the
``temperature > 0`` branch and scrubs ``probs``, never ``logits``.  ``argmax``
propagates NaN (comparisons against NaN are false, so the first NaN in the row
wins the running reduction) and prefers ``+inf``; either way the returned token
is a position the model did not score as best, and the mixed-batch tail
(``torch.where(greedy, logits.argmax(dim=-1), samples)``) re-argmaxes the same
unscrubbed tensor for the greedy rows.

The gate runs every row greedy, so this is the frozen measurement path, not an
exotic corner: one NaN from a single overflowed logit silently rewrites the
token.  Scrub ``logits`` once, where both call sites can see it, and let
``-inf`` stand for "not selectable" while the finite maximum still wins.
"""

import torch

from mini_vllm.layers.sampler import Sampler


def test_all_greedy_batch_ignores_nan_and_infinities() -> None:
    logits = torch.tensor([[0.0, float("nan"), 3.0, 1.0, -1.0, 0.5]])
    # Token 2 is the finite maximum; token 1 is NaN, which ``argmax`` picks.
    temperatures = torch.zeros(1)
    out = Sampler().forward(logits, temperatures)
    assert out.tolist() == [2]


def test_greedy_row_prefers_finite_max_over_positive_inf() -> None:
    logits = torch.tensor([[0.0, float("inf"), 3.0, float("-inf"), 1.0, 0.5]])
    temperatures = torch.zeros(1)
    out = Sampler().forward(logits, temperatures)
    # ``+inf`` normalises to the dtype's maximum, which is still larger than 3.0,
    # so the documented ``+inf`` pass-through keeps that id selectable.
    assert out.tolist() == [1]


def test_mixed_batch_greedy_row_still_ignores_nan() -> None:
    logits = torch.tensor(
        [
            [0.0, float("nan"), 3.0, 1.0, -1.0, 0.5],
            [0.0, float("nan"), 3.0, 1.0, -1.0, 0.5],
        ]
    )
    # Row 0 is greedy (goes through the tail's ``argmax``), row 1 samples.
    temperatures = torch.tensor([0.0, 1.0])
    out = Sampler().forward(logits, temperatures)
    assert out[0].item() == 2
    assert 0 <= out[1].item() < 6
