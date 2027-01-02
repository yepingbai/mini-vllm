"""A wholly non-finite greedy row must not return a banned id.

The greedy path scrubs non-finite logits to ``-inf`` so a NaN or an overflowed
logit can no longer hijack ``argmax``.  That scrub makes two different things
indistinguishable, though: an id removed by a ban (``min_tokens`` bans eos and
stop) is written as ``-inf`` too.  When *every* logit of a row is non-finite --
all NaN from a legal ``repetition_penalty`` overflow, or a genuinely all
``-inf`` row -- the whole row is ``-inf``, the tie resolves to index 0, and if
index 0 is banned the sampler returns exactly the token the ban removed.  The
sequence then finishes early and is appended, which is the failure mode the
ban/pre-short-circuit ordering was introduced to prevent.

The ``temperature > 0`` branch already fails closed inside the row's own
support (uniform over the *unbanned* ids) and documents why the whole
vocabulary is only used when nothing else is left.  Greedy needs the same
invariant, and it has to read the ban bookkeeping rather than the logits,
because after the scrub the two are the same ``-inf``.

Both greedy call sites are covered here: the all-greedy short-circuit and the
mixed-batch tail that reuses its token.
"""

import torch

from mini_vllm.layers.sampler import Sampler


def test_all_greedy_nan_row_skips_a_banned_zero() -> None:
    logits = torch.tensor([[float("nan")] * 6])
    # Ids 0 and 2 are banned (eos / stop under ``min_tokens``); 0 is the id
    # ``argmax`` lands on for an all ``-inf`` row.
    ban_ids = torch.tensor([0, 2])
    ban_rows = torch.tensor([0, 0])
    out = Sampler().forward(
        logits, torch.zeros(1), ban_ids=ban_ids, ban_rows=ban_rows
    )
    assert out.tolist() == [1]


def test_all_greedy_negative_inf_row_skips_a_banned_zero() -> None:
    logits = torch.tensor([[float("-inf")] * 6])
    ban_ids = torch.tensor([0])
    ban_rows = torch.tensor([0])
    out = Sampler().forward(
        logits, torch.zeros(1), ban_ids=ban_ids, ban_rows=ban_rows
    )
    assert out.tolist() == [1]


def test_mixed_batch_greedy_row_skips_a_banned_zero() -> None:
    logits = torch.tensor(
        [
            [float("nan")] * 6,
            [0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
        ]
    )
    ban_ids = torch.tensor([0, 2, 0, 2])
    ban_rows = torch.tensor([0, 0, 1, 1])
    # Row 0 is greedy (goes through the tail), row 1 samples its finite row.
    out = Sampler().forward(
        logits,
        torch.tensor([0.0, 1.0]),
        ban_ids=ban_ids,
        ban_rows=ban_rows,
    )
    assert out[0].item() == 1
    assert 0 <= out[1].item() < 6


def test_finite_greedy_row_is_unchanged_by_the_ban_bookkeeping() -> None:
    logits = torch.tensor([[0.0, 1.0, 5.0, 2.0, -1.0, 0.5]])
    ban_ids = torch.tensor([0, 2])
    ban_rows = torch.tensor([0, 0])
    out = Sampler().forward(
        logits, torch.zeros(1), ban_ids=ban_ids, ban_rows=ban_rows
    )
    # Id 2 holds the 5.0 maximum and is banned, so its ``-inf`` scrub leaves
    # 2.0 (id 3) as the row's maximum; the bookkeeping must not touch it.
    assert out.tolist() == [3]
