"""Pin that a row's top-k kept set never depends on its batch neighbours.

MARKER: top-k-batch-invariant-ties-pin-194

The rank cut landed in 192030 took ``topk(logits, max_k, dim=-1).indices`` and
kept the positions whose rank was below the row's k.  ``torch.topk``'s tie order
is unspecified and depends on the k it is asked for, so the *batch-wide* max_k
decided which of several equal logits a row kept: an all-tied row asking
``top_k=1`` kept index 0 on its own and a different index beside a co-row that
asked for the full vocab.  That is silent cross-request corruption -- the same
request produces a different token depending on what else is in flight.

The rule pinned here: the cut is by value, and ties at the cut are filled in
ascending index order, so the kept set is a pure function of (row, k).
"""

from __future__ import annotations

import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers.sampler import _apply_top_k  # noqa: E402

MARKER = "top-k-batch-invariant-ties-pin-194"
VOCAB = 151936  # the shipped Qwen3-0.6B vocab, where topk switches algorithms


def _kept(row_logits, k: int, co_k: int | None = None) -> list[int]:
    row = torch.tensor([row_logits], dtype=torch.float64)
    if co_k is None:
        out = _apply_top_k(row, torch.tensor([k]))
        return [i for i, v in enumerate(out[0].tolist()) if v != float("-inf")]
    rows = row.repeat(2, 1)
    out = _apply_top_k(rows, torch.tensor([k, co_k]))
    return [i for i, v in enumerate(out[0].tolist()) if v != float("-inf")]


def test_a_fully_tied_row_keeps_the_same_token_solo_and_in_batch():
    solo = _kept([1.0] * VOCAB, 1)
    batched = _kept([1.0] * VOCAB, 1, co_k=VOCAB)
    assert solo == batched, (solo, batched)
    # The documented fill order is by position, so index 0 wins the tie.
    assert solo == [0]


def test_the_tie_fill_is_ascending_index():
    assert _kept([1.0, 1.0, 1.0, 0.0], 1) == [0]
    assert _kept([1.0, 1.0, 1.0, 0.0], 2) == [0, 1]
    assert _kept([0.0, 1.0, 1.0, 1.0], 2) == [1, 2]


def test_exactly_k_survives_a_tie_at_the_cut_off():
    assert len(_kept([2.0, 1.5, 1.5, 1.5, 0.0], 2)) == 2
    assert _kept([2.0, 1.5, 1.5, 1.5, 0.0], 2) == [0, 1]


def test_an_untied_row_is_the_ranked_prefix():
    logits = [3.0, 1.0, 2.0, 0.5, -1.0]
    assert _kept(logits, 2) == [0, 2]
    assert _kept(logits, 3) == [0, 1, 2]


def test_a_disabled_row_still_keeps_its_whole_support():
    row = torch.tensor([[1.0, 1.0, 1.0], [1.0, 1.0, 1.0]], dtype=torch.float64)
    out = _apply_top_k(row, torch.tensor([-1, 1]))
    assert out[0].tolist() == [1.0, 1.0, 1.0]
    assert sum(1 for v in out[1].tolist() if v != float("-inf")) == 1
