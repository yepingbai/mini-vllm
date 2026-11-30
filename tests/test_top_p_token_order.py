"""Pin that ``_apply_top_p`` keeps logits at their **original token indices**.

MARKER: top-p-token-index-order-pin-130

``_apply_top_p`` sorts the row to find the nucleus, then has to undo that sort:
``out.scatter_(1, indices, sorted_logits)``.  Dropping that restore is an
*invisible* corruption, not a crash -- the surviving logits still form a valid
nucleus, the softmax still normalises, and the multinomial still returns an
index.  Only the index now means a *rank* instead of a token id, so every
request with ``top_p < 1`` samples the wrong vocabulary position while every
call still returns an in-range token.

Measured on the 289-test suite: replacing the scatter restore with
``return sorted_logits`` passes all 289 tests (~5.7 s), because the only
``top_p < 1`` test (``tests/test_sampling.py::test_top_p_keeps_nucleus``) uses
a *descending* logits row ``[[10.0, 9.0, -10.0, -10.0]]``, where sorted order
is the identity permutation and the restore is a no-op.  ``top_p`` is a public
parameter (``server/protocol.py:17,59`` -> ``server/api_server.py:120`` and
``examples/offline_generate.py:52``) and no test drives it below 1.0 again.

The oracle below is a float64 python loop over the cumulative mass, sharing no
tensor op with the implementation, and it returns *token indices* -- so both a
missing restore and a nucleus off-by-one move it.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers.sampler import Sampler, _apply_top_p  # noqa: E402

MARKER = "top-p-token-index-order-pin-130"
SEED = 130

# Deliberately not sorted: the largest logit is at index 2, the smallest at 3.
# float32 softmax -> [0.152, 0.092, 0.680, 0.0205, 0.0558], so the nucleus is
# {2} at top_p=0.5, {2, 0} at 0.7 and {2, 0, 1} at 0.9.
ROW = [1.0, 0.5, 2.5, -1.0, 0.0]
ARGMAX_INDEX = 2
LOGITS = torch.tensor([ROW], dtype=torch.float32)

TOP_PS = (0.5, 0.7, 0.9, 0.95)


def _reference_kept_indices(row, top_p):
    """Token indices the nucleus rule keeps, in float64 and without tensors."""
    values = [float(v) for v in row]
    order = sorted(range(len(values)), key=lambda i: -values[i])
    peak = max(values)
    weights = [math.exp(values[i] - peak) for i in order]
    total = sum(weights)
    kept, cumulative = set(), 0.0
    for rank, token_index in enumerate(order):
        # The documented rule: a token survives when the mass *before* it is
        # still inside the nucleus, so the first token outside it is kept too.
        if cumulative <= top_p:
            kept.add(token_index)
        cumulative += weights[rank] / total
    return kept


@pytest.mark.parametrize("top_p", TOP_PS)
def test_top_p_keeps_logits_at_their_own_token_indices(top_p):
    filtered = _apply_top_p(LOGITS.clone(), torch.tensor([top_p]))

    assert filtered.shape == LOGITS.shape
    finite = {i for i in range(LOGITS.size(1)) if torch.isfinite(filtered[0, i])}
    assert finite == _reference_kept_indices(ROW, top_p), (top_p, sorted(finite))
    # Each survivor must carry *its own* logit value, at its own position:
    # returning the sorted row would put 2.5 at index 0 and -1.0 at index 2.
    for index in finite:
        assert filtered[0, index].item() == LOGITS[0, index].item(), (top_p, index)
    # The argmax is always in the nucleus and never moves.
    assert torch.isfinite(filtered[0, ARGMAX_INDEX])
    assert filtered[0, ARGMAX_INDEX].item() == ROW[ARGMAX_INDEX]


def test_sampler_returns_the_nucleus_token_id_not_its_rank():
    """With top_p=0.5 only token 2 survives, so every draw must be token 2."""
    torch.manual_seed(SEED)
    temperatures = torch.tensor([1.0])
    top_ks = torch.tensor([-1])
    top_ps = torch.tensor([0.5])
    for _ in range(32):
        out = Sampler()(LOGITS, temperatures, top_ks, top_ps)
        assert out.tolist() == [ARGMAX_INDEX], out.tolist()


def test_top_p_is_applied_per_row():
    # Row 0's nucleus is {0} at top_p=0.5 but {0, 1, 2, 3} at 0.9; row 1 is the
    # permuted row above, whose nucleus is {2, 0, 1} at 0.9.  The two rows use
    # different thresholds, so a broadcast/`max()`/`min()` mistake shows up as
    # one row being filtered with the other row's top_p.
    logits = torch.tensor([[2.0, 1.0, 0.5, 0.0, -1.0], ROW], dtype=torch.float32)
    top_ps = [0.5, 0.9]
    filtered = _apply_top_p(logits.clone(), torch.tensor(top_ps))

    for row_index, top_p in enumerate(top_ps):
        finite = {i for i in range(logits.size(1)) if torch.isfinite(filtered[row_index, i])}
        assert finite == _reference_kept_indices(logits[row_index].tolist(), top_p), (
            row_index,
            sorted(finite),
        )
        for index in finite:
            assert filtered[row_index, index].item() == logits[row_index, index].item()
    assert filtered[0, 0].item() == 2.0
    assert filtered[1, 2].item() == ROW[ARGMAX_INDEX]
    # The looser row really does keep more tokens than the tighter one.
    assert torch.isfinite(filtered[1]).sum() > torch.isfinite(filtered[0]).sum()


def test_top_p_keeps_the_boundary_token_exactly():
    """The token whose predecessor mass is *equal* to top_p is kept.

    Uniform logits give exactly representable probabilities (1/4 each), so the
    pre-token mass at rank 2 is exactly 0.5 and the strict/non-strict choice is
    observable instead of float noise: the nucleus must keep 3 of 4 tokens.
    """
    logits = torch.zeros(1, 4, dtype=torch.float32)
    filtered = _apply_top_p(logits.clone(), torch.tensor([0.5]))
    kept = torch.isfinite(filtered[0])
    assert int(kept.sum()) == 3, filtered.tolist()
    # Ties keep their own value at their own index; nothing is invented.
    assert torch.equal(filtered[0, kept], logits[0, kept])


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
