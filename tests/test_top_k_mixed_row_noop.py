"""Pin that a ``top_k == -1`` (disabled) row stays a no-op inside a mixed batch.

MARKER: top-k-mixed-batch-noop-pin-135

README.md and ``SamplingParams`` define ``top_k == -1`` as "disabled", and
``_apply_top_k`` honours that with a whole-batch guard ``if (top_k <= 0).all()``.
The moment one row asks for a positive ``top_k`` the batch takes the top-k
path, and the old code reused ``top_k.clamp(min=1, max=max_k)`` as the gather
index *and* as the row's k.  Every disabled row was therefore silently clamped
to ``k == 1``: it kept only its argmax, so its request sampled greedily.  That
is silent cross-request corruption -- no exception, an in-range token, and a
distribution that looks like a plausible low-temperature answer.

The fix keeps the clamp only as a gather-index guard and applies the cut-off
per row via ``(logits < thresholds) & active.unsqueeze(1)``.

The reference kept-set below is a float64 python loop over the raw logits and
shares no tensor op with the implementation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers.sampler import Sampler, _apply_top_k  # noqa: E402

MARKER = "top-k-mixed-batch-noop-pin-135"
SEED = 135

#: Spread-out row, so top-3 and top-50 differ visibly from the full support.
LOGITS = [2.0, 1.5, 1.0, 0.5, 0.0, -0.5, -1.0, -1.5]
K = 3
DISABLED = -1
#: Loose tolerance: two independent 2000-draw samples of the same distribution
#: differ by well under this on an 8-token vocabulary.
TV_TOLERANCE = 0.10
DRAWS = 2000


def _reference_kept(row, k):
    """Indices a correct top-k keeps, computed without torch."""
    if k <= 0:
        return set(range(len(row)))
    order = sorted(range(len(row)), key=lambda i: -row[i])
    return set(order[:k])


def _finite_indices(row_tensor):
    return {i for i in range(row_tensor.numel()) if torch.isfinite(row_tensor[i])}


def _distribution(seen, vocab):
    return [seen.count(i) / len(seen) for i in range(vocab)]


def test_solo_disabled_top_k_is_a_noop():
    logits = torch.tensor([LOGITS], dtype=torch.float32)
    out = _apply_top_k(logits.clone(), torch.tensor([DISABLED]))
    assert torch.equal(out, logits), "solo top_k=-1 must be bit-identical"
    assert _finite_indices(out[0]) == set(range(len(LOGITS)))


def test_solo_positive_top_k_keeps_exactly_its_support():
    logits = torch.tensor([LOGITS], dtype=torch.float32)
    for k in (K, 50):
        out = _apply_top_k(logits.clone(), torch.tensor([k]))
        kept = _reference_kept(LOGITS, k)
        assert _finite_indices(out[0]) == kept, (k, sorted(_finite_indices(out[0])), sorted(kept))
        for index in kept:
            assert out[0, index].item() == logits[0, index].item()


def test_mixed_batch_leaves_the_disabled_row_untouched():
    logits = torch.tensor([LOGITS, LOGITS], dtype=torch.float32)
    for positive_k in (K, 50):
        out = _apply_top_k(logits.clone(), torch.tensor([positive_k, DISABLED]))

        # Row 0 follows its own k.  With k > vocab_size nothing is dropped, so
        # only the strict case proves the batch took the filtering path.
        assert _finite_indices(out[0]) == _reference_kept(LOGITS, positive_k)
        if positive_k < len(LOGITS):
            assert len(_finite_indices(out[0])) < len(LOGITS)
        else:
            assert _finite_indices(out[0]) == set(range(len(LOGITS)))

        # Row 1 -- the disabled one -- must survive every token, value unchanged.
        assert _finite_indices(out[1]) == set(range(len(LOGITS))), (
            positive_k,
            "a top_k=-1 row was clamped while sharing the batch",
            sorted(_finite_indices(out[1])),
        )
        assert torch.equal(out[1], logits[1]), (positive_k, out[1].tolist())


def test_mixed_batch_draws_match_the_solo_distribution():
    """End-to-end: the -1 row's samples must not collapse onto the argmax."""
    logits = torch.tensor([LOGITS, LOGITS], dtype=torch.float32)
    temperatures = torch.tensor([1.0, 0.9])
    sampler = Sampler()

    torch.manual_seed(SEED)
    mixed = []
    for _ in range(DRAWS):
        out = sampler(logits, temperatures, torch.tensor([K, DISABLED]))
        mixed.append(int(out[1]))

    torch.manual_seed(SEED)
    solo = []
    for _ in range(DRAWS):
        out = sampler(logits[:1], temperatures[:1], torch.tensor([DISABLED]))
        solo.append(int(out[0]))

    assert len(set(mixed)) > 1, ("the -1 row sampled greedily", sorted(set(mixed)))
    assert len(set(mixed)) >= len(LOGITS) - 2, sorted(set(mixed))

    mixed_pmf = _distribution(mixed, len(LOGITS))
    solo_pmf = _distribution(solo, len(LOGITS))
    total_variation = 0.5 * sum(abs(a - b) for a, b in zip(mixed_pmf, solo_pmf))
    assert total_variation < TV_TOLERANCE, (
        "mixed-batch -1 row diverged from its solo distribution",
        round(total_variation, 4),
        mixed_pmf,
        solo_pmf,
    )


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
