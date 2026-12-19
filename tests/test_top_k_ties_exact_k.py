"""Pin that ``top_k`` keeps exactly ``k`` tokens when the logits tie.

MARKER: top-k-ties-exact-k-pin-192

``_apply_top_k`` used to mask by *value*: every token whose logit was not below
the k-th largest survived, so ties at the cut-off kept extra support.  With
``top_k == 1`` that is not greedy -- two tied maxima both stayed alive and the
sampler could return the second one.  ``top_k`` is documented as "keep the k
most likely tokens", so the cut has to be by *rank*, not by value.

The reference below is a python ranked sort over the raw logits and shares no
tensor op with the implementation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers.sampler import _apply_top_k  # noqa: E402

MARKER = "top-k-ties-exact-k-pin-192"


def _kept(logits, k: int) -> list[int]:
    row = torch.tensor([logits], dtype=torch.float64)
    out = _apply_top_k(row, torch.tensor([k]))
    return [i for i, v in enumerate(out[0].tolist()) if v != float("-inf")]


def _reference_kept(logits, k: int) -> list[int]:
    """Ranked cut with a stable tie-break: highest value first, then lowest index."""
    order = sorted(range(len(logits)), key=lambda i: (-logits[i], i))
    return sorted(order[:k])


def test_top_k_one_keeps_exactly_one_token_on_a_tie():
    # Two tied maxima: the old value threshold kept both, so top_k=1 was not greedy.
    assert _kept([1.0, 1.0, 0.5], 1) == [0]


def test_ties_at_the_cut_off_do_not_leak_extra_support():
    assert _kept([2.0, 1.5, 1.5, 1.5, 0.0], 2) == [0, 1]
    assert len(_kept([2.0, 1.5, 1.5, 1.5, 0.0], 2)) == 2


@pytest.mark.parametrize("k", [1, 2, 3, 4, 5])
def test_the_kept_set_is_the_ranked_prefix_without_ties(k):
    logits = [3.0, 1.0, 2.0, 0.5, -1.0]
    assert _kept(logits, k) == _reference_kept(logits, k)


def test_a_disabled_row_keeps_its_whole_tied_support():
    # Interaction with the mixed-batch contract: top_k=-1 is a no-op even when
    # the row is full of ties and another row in the batch asks for k=1.
    row = torch.tensor([[1.0, 1.0, 1.0], [1.0, 1.0, 1.0]], dtype=torch.float64)
    out = _apply_top_k(row, torch.tensor([-1, 1]))
    assert out[0].tolist() == [1.0, 1.0, 1.0]
    assert sum(1 for v in out[1].tolist() if v != float("-inf")) == 1
