"""Per-step attention metadata shared with the model through a module global.

The model layers are called without explicit metadata arguments (that is what
keeps the model code readable), so the scheduler step publishes the batch
layout here before the forward pass and clears it afterwards.
"""

from dataclasses import dataclass

import torch


@dataclass(slots=True)
class Context:
    is_prefill: bool = False
    # cumulative sequence lengths (inclusive of a leading 0) for the varlen path
    cu_seqlens_q: torch.Tensor | None = None
    cu_seqlens_k: torch.Tensor | None = None
    max_seqlen_q: int = 0
    max_seqlen_k: int = 0
    # flat KV-cache slot index for every query token
    slot_mapping: torch.Tensor | None = None
    # decode only: number of valid KV tokens per sequence
    context_lens: torch.Tensor | None = None
    # [num_seqs, max_num_blocks] paged KV-cache block table (only when cached)
    block_tables: torch.Tensor | None = None
    # flat ``row * mirror_stride + position`` per query token for the bounded
    # dense decode mirror.  ``None`` means this step neither writes nor reads
    # the mirror (cold start, disabled, or a context longer than the mirror),
    # which routes decode back to the paged gather.
    mirror_index: torch.Tensor | None = None
    # decode only: the mirror row each batch entry owns, in batch order.  Rows
    # are per-sequence identity, so they are NOT the batch index once a row is
    # released in the middle of the batch: ``None`` means the rows happen to be
    # ``0..batch-1`` in batch order and decode can slice the mirror directly,
    # a tensor means the rows must be gathered in that order.
    mirror_rows: torch.Tensor | None = None
    # Lazily filled memo for decode metadata that is constant within one step
    # (the per-sequence lengths, their max, the uniform-length predicate and the
    # batch-1 block ids).  A fresh Context is built by every set_context() call,
    # so the memo is step-scoped by construction and cannot leak across steps.
    decode_memo: dict | None = None


_CONTEXT = Context()


def get_context() -> Context:
    return _CONTEXT


def set_context(
    is_prefill: bool,
    cu_seqlens_q: torch.Tensor | None = None,
    cu_seqlens_k: torch.Tensor | None = None,
    max_seqlen_q: int = 0,
    max_seqlen_k: int = 0,
    slot_mapping: torch.Tensor | None = None,
    context_lens: torch.Tensor | None = None,
    block_tables: torch.Tensor | None = None,
    mirror_index: torch.Tensor | None = None,
    mirror_rows: torch.Tensor | None = None,
) -> None:
    global _CONTEXT
    _CONTEXT = Context(
        is_prefill=is_prefill,
        cu_seqlens_q=cu_seqlens_q,
        cu_seqlens_k=cu_seqlens_k,
        max_seqlen_q=max_seqlen_q,
        max_seqlen_k=max_seqlen_k,
        slot_mapping=slot_mapping,
        context_lens=context_lens,
        block_tables=block_tables,
        mirror_index=mirror_index,
        mirror_rows=mirror_rows,
    )


def reset_context() -> None:
    global _CONTEXT
    _CONTEXT = Context()
