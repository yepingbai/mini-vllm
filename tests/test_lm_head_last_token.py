"""The LM head must project only the LAST token of every prefill sequence.

MARKER: lm-head-lastrow-pin-122800

`mini_vllm/layers/embed_head.py:47-55` is the only place that decides how many
rows reach the 622 MB `[151936, 1024]` head weight::

    if context.is_prefill:
        last_indices = context.cu_seqlens_q[1:] - 1
        x = x[last_indices].contiguous()
    logits = _linear(x, self.weight)

Nothing in `tests/` constructs `ParallelLMHead` or `VocabParallelEmbedding`
(grep: zero hits), so that selection is unpinned.  It is also the branch that
makes the decode head cost what it costs: after the slice a 512-token prefill
pushes ONE row through the weight (one panel `bmm` of batch `_BMM_PANELS` with
rows==1, i.e. one streaming read of the weight) instead of 512 rows, which at
rows=512 would also fall out of the panel branch entirely into `F.linear`
(`linear.py:58`).  The value of every generated token depends on it, and no
other test observes it:

  * `tests/test_linear_layout.py` calls `linear._linear` directly and never
    goes through `ParallelLMHead`, so it cannot see the slicing at all;
  * `tests/test_attention_kv.py` / the ragged-decode test cover `_naive_decode`,
    a different module;
  * the gate only ever ran 128-token single-sequence prompts, where "keep the
    last row" and "keep row 0" differ by exactly one token.

Mutations these tests catch (each one is silent today):
  M1 `x = x[last_indices]` deleted            -> [512, V] instead of [1, V]
  M2 `last_indices = cu_seqlens_q[:-1]`       -> row 0 of every sequence
                                                 (shape ok, wrong tokens!)
  M3 `x = x[-1:]`                             -> single sequence passes, every
                                                 shorter sequence in a ragged
                                                 batch gets the WRONG token
  M4 `last_indices = cu_seqlens_q[1:]`        -> IndexError on the last index
  M5 `last_indices = cu_seqlens_q[1:] - 2`    -> off-by-one, one token early

The head here is scaled down (VOCAB=4096, HIDDEN=1024 -> 16 MB) so the whole
file stays far under the 50 MB / 0.3 s budget; the *selection* logic is
shape-independent (it only reads `cu_seqlens_q` and `x.size(-1)`), and the
panel-count-per-shape behaviour it feeds is already pinned for the real
`[151936, 1024]` weight by `test_linear_layout.py::test_head_rows_1_and_8_*`.
`test_forced_large_panel_path_also_takes_one_row` additionally forces the
4-panel large-weight branch on the same small head, so the "one row, whatever
panel count" claim is covered without materialising 622 MB.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers import linear as linear_mod  # noqa: E402
from mini_vllm.layers.embed_head import ParallelLMHead  # noqa: E402
from mini_vllm.utils.context import reset_context, set_context  # noqa: E402

MARKER = "lm-head-lastrow-pin-122800"
SEED = 122800

# Scaled-down 0.6B head: real one is [151936, 1024] = 622 MB.
VOCAB = 4096
HIDDEN = 1024
PREFILL_LEN = 512


@pytest.fixture(autouse=True)
def clean_context():
    """`embed_head` reads a module global; never leak it into other tests."""
    reset_context()
    try:
        yield
    finally:
        reset_context()


@pytest.fixture(scope="module")
def head() -> ParallelLMHead:
    module = ParallelLMHead(VOCAB, HIDDEN)
    generator = torch.Generator().manual_seed(SEED)
    with torch.no_grad():
        module.weight.copy_(torch.randn(VOCAB, HIDDEN, generator=generator))
    # 16 MB, contiguous, 2-D, vocab % _BMM_PANELS == 0: the panel branch applies.
    assert module.weight.shape == (VOCAB, HIDDEN)
    assert module.weight.is_contiguous()
    return module


@pytest.fixture
def bmm_shapes(monkeypatch):
    """Record the activation shape of every panel-branch `bmm` in one test."""
    seen: list[tuple[int, ...]] = []
    real_bmm = torch.bmm

    def spy(a, b):
        seen.append(tuple(a.shape))
        return real_bmm(a, b)

    monkeypatch.setattr(linear_mod.torch, "bmm", spy)
    return seen


def _prefill(cu_seqlens: list[int], total: int) -> torch.Tensor:
    """A [total, HIDDEN] prefill activation, one row per token."""
    cu = torch.tensor(cu_seqlens, dtype=torch.int32)
    set_context(
        is_prefill=True,
        cu_seqlens_q=cu,
        cu_seqlens_k=cu.clone(),
        max_seqlen_q=max(b - a for a, b in zip(cu_seqlens, cu_seqlens[1:])),
        max_seqlen_k=max(b - a for a, b in zip(cu_seqlens, cu_seqlens[1:])),
        slot_mapping=torch.arange(total, dtype=torch.int64),
    )
    generator = torch.Generator().manual_seed(SEED + total)
    return torch.randn(total, HIDDEN, generator=generator)


def _alone(head: ParallelLMHead, rows: torch.Tensor) -> torch.Tensor:
    """What the head returns for these rows outside a prefill (decode path)."""
    set_context(is_prefill=False)
    return head(rows)


def test_512_token_prefill_keeps_only_the_last_row(head, bmm_shapes):
    """M1/M2: 512 prompt tokens -> exactly one logits row, and it is token 511."""
    x = _prefill([0, PREFILL_LEN], PREFILL_LEN)
    bmm_shapes.clear()
    logits = head(x)

    # M1 (slice dropped) gives [512, VOCAB]; M2 (wrong index) keeps the shape.
    assert logits.shape == (1, VOCAB), logits.shape
    # One panel bmm, batch == panel count, ONE activation row -- not 512.
    assert len(bmm_shapes) == 1, bmm_shapes
    assert bmm_shapes[0] == (linear_mod._BMM_PANELS, 1, HIDDEN), bmm_shapes

    last = x[PREFILL_LEN - 1 : PREFILL_LEN]
    expected = _alone(head, last)
    assert expected.shape == (1, VOCAB)
    assert torch.equal(logits, expected), (logits - expected).abs().max().item()

    # The panel branch is bit-exact against the fall-through at rows==1 for this
    # shape (same claim as test_linear_layout.py::test_head_rows_1_and_8_*).
    assert torch.equal(logits, F.linear(last, head.weight))


def test_ragged_prefill_keeps_the_last_row_of_each_sequence(head, bmm_shapes):
    """M3/M4/M5: 3 sequences of 3, 1 and 508 tokens -> rows 2, 3 and 511.

    `x[-1:]` (M3) survives a single-sequence prefill and dies here.
    """
    cu = [0, 3, 4, PREFILL_LEN]
    x = _prefill(cu, PREFILL_LEN)
    bmm_shapes.clear()
    logits = head(x)

    assert logits.shape == (3, VOCAB), logits.shape
    assert bmm_shapes == [(linear_mod._BMM_PANELS, 3, HIDDEN)], bmm_shapes

    last_indices = [3 - 1, 4 - 1, PREFILL_LEN - 1]
    assert last_indices == [2, 3, 511]
    expected = _alone(head, x[last_indices])
    assert torch.equal(logits, expected), (logits - expected).abs().max().item()

    # Row-by-row too, so a permuted `last_indices` cannot cancel out.  A 1-row
    # bmm and a 3-row bmm are one rounding step apart (same effect 111014
    # measured at rows 5/6/7), so only the batched reference above is
    # `torch.equal`; this per-row check uses the greedy-safe 1e-3 bound
    # (smallest golden top-1/top-2 margin is 4.38e-3, so margin/2 > 1e-3).
    for row, token in enumerate(last_indices):
        one = _alone(head, x[token : token + 1])
        torch.testing.assert_close(
            logits[row : row + 1], one, rtol=0.0, atol=1e-3, msg=f"row={row} token={token}"
        )
    # And the wrong row really is different data (guards a degenerate fixture).
    for row, token in enumerate(last_indices):
        if token >= 1:
            other = _alone(head, x[token - 1 : token])
            assert (logits[row : row + 1] - other).abs().max().item() > 1e-2, (row, token)


def test_prefill_then_decode_of_the_same_token_agree(head):
    """Prefill and decode must produce the same logits for the same hidden row."""
    x = _prefill([0, PREFILL_LEN], PREFILL_LEN)
    prefill_logits = head(x)
    decode_logits = _alone(head, x[PREFILL_LEN - 1 : PREFILL_LEN])
    assert torch.equal(prefill_logits, decode_logits)


def test_forced_large_panel_path_also_takes_one_row(head, bmm_shapes, monkeypatch):
    """M1 under the 4-panel large-weight branch, without a 622 MB allocation."""
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", 1_000_000)
    assert head.weight.numel() >= linear_mod._LARGE_WEIGHT_ELEMS
    assert head.weight.size(0) % linear_mod._BMM_PANELS_HEAD_SMALL == 0

    x = _prefill([0, PREFILL_LEN], PREFILL_LEN)
    bmm_shapes.clear()
    logits = head(x)

    # One row on a large weight takes the wide head split, not the 4-panel one.
    assert bmm_shapes == [(linear_mod._BMM_PANELS_HEAD_SMALL, 1, HIDDEN)], bmm_shapes
    last = x[PREFILL_LEN - 1 : PREFILL_LEN]
    assert torch.equal(logits, F.linear(last, head.weight))


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
