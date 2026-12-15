"""Paged attention with two interchangeable backends.

``flash``  - FlashAttention varlen / with-kvcache kernels (CUDA + flash-attn).
``naive``  - pure PyTorch gather + ``scaled_dot_product_attention``. Portable
             (CPU included) and used automatically when flash-attn is missing,
             which is what makes the engine runnable outside a GPU box.

Both backends read the per-step batch layout from
:mod:`mini_vllm.utils.context`.
"""

import torch
import torch.nn.functional as F
from torch import nn

_chunk = torch.chunk

from mini_vllm.platform import triton_available
from mini_vllm.utils.context import get_context

# --------------------------------------------------------------------------- #
# KV-cache writes
# --------------------------------------------------------------------------- #

_TRITON_KERNEL = None


def _get_store_kvcache_kernel():
    global _TRITON_KERNEL
    if _TRITON_KERNEL is None:
        import triton
        import triton.language as tl

        @triton.jit
        def store_kvcache_kernel(
            key_ptr,
            key_stride,
            value_ptr,
            value_stride,
            k_cache_ptr,
            v_cache_ptr,
            slot_mapping_ptr,
            D: tl.constexpr,
        ):
            idx = tl.program_id(0)
            slot = tl.load(slot_mapping_ptr + idx)
            if slot == -1:
                return
            key_offsets = idx * key_stride + tl.arange(0, D)
            value_offsets = idx * value_stride + tl.arange(0, D)
            key = tl.load(key_ptr + key_offsets)
            value = tl.load(value_ptr + value_offsets)
            cache_offsets = slot * D + tl.arange(0, D)
            tl.store(k_cache_ptr + cache_offsets, key)
            tl.store(v_cache_ptr + cache_offsets, value)

        _TRITON_KERNEL = store_kvcache_kernel
    return _TRITON_KERNEL


def _store_kvcache_torch(key, value, k_cache, v_cache, slot_mapping, slots_nonneg=None):
    # [N, H, D] and [num_blocks, block_size, H, D] -> flat slot view
    flat_k = k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))
    flat_v = v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))
    # ``slots_nonneg`` is the same ``min() >= 0`` test already evaluated once
    # for this step by Attention.forward; the reduction is identical, it is
    # just not re-run for all 28 layers.
    if slots_nonneg is None:
        slots_nonneg = int(slot_mapping.min()) >= 0
    if key.dtype == flat_k.dtype and slots_nonneg:
        # Fast path (the normal decode/prefill case): every token owns a slot,
        # so the bool mask, its ``any()`` reduction and the boolean indexing of
        # ``key``/``value`` are all no-ops.  Values written are identical to the
        # masked path because an all-True mask selects every row unchanged.
        slots = slot_mapping if slot_mapping.dtype == torch.long else slot_mapping.to(torch.long)
        flat_k.index_copy_(0, slots, key)
        flat_v.index_copy_(0, slots, value)
        return
    mask = slot_mapping != -1
    if not bool(mask.any()):
        return
    slots = slot_mapping[mask].to(torch.long)
    flat_k.index_copy_(0, slots, key[mask].to(flat_k.dtype))
    flat_v.index_copy_(0, slots, value[mask].to(flat_v.dtype))


def _store_kvcache_mirror(key, value, k_mirror, v_mirror, mirror_index) -> None:
    """Append the freshly computed rows to the dense mirror at ``[row, pos]``.

    ``mirror_index`` holds one flat ``row * stride + position`` per query token,
    built by :class:`~mini_vllm.engine.model_runner.ModelRunner` from the same
    batch layout that produced ``slot_mapping``.  Values written are the exact
    ``key``/``value`` rows the paged scatter writes, so the mirror is a
    re-layout of the cache, never an approximation.
    """
    flat_k = k_mirror.view(-1, k_mirror.size(-2), k_mirror.size(-1))
    flat_v = v_mirror.view(-1, v_mirror.size(-2), v_mirror.size(-1))
    slots = mirror_index if mirror_index.dtype == torch.long else mirror_index.to(torch.long)
    if key.dtype == flat_k.dtype and value.dtype == flat_v.dtype:
        flat_k.index_copy_(0, slots, key)
        flat_v.index_copy_(0, slots, value)
        return
    flat_k.index_copy_(0, slots, key.to(flat_k.dtype))
    flat_v.index_copy_(0, slots, value.to(flat_v.dtype))


def store_kvcache(
    key,
    value,
    k_cache,
    v_cache,
    slot_mapping,
    k_mirror=None,
    v_mirror=None,
    mirror_index=None,
    slots_nonneg=None,
) -> None:
    """Scatter the newly computed keys/values into the paged cache.

    When a bounded dense mirror is live (``k_mirror``/``v_mirror`` non-empty and
    ``mirror_index`` supplied) the same rows are appended to it as well, so a
    later decode step can read a contiguous ``[seq, position]`` view.
    """
    if slot_mapping is None or slot_mapping.numel() == 0:
        return
    if key.is_cuda and triton_available():
        kernel = _get_store_kvcache_kernel()
        num_heads, head_dim = key.shape[1], key.shape[2]
        dim = num_heads * head_dim
        kernel[(slot_mapping.numel(),)](
            key,
            key.stride(0),
            value,
            value.stride(0),
            k_cache,
            v_cache,
            slot_mapping,
            dim,
        )
    else:
        _store_kvcache_torch(key, value, k_cache, v_cache, slot_mapping, slots_nonneg)
    if mirror_index is not None and mirror_index.numel() == key.size(0) and k_mirror.numel() > 0:
        _store_kvcache_mirror(key, value, k_mirror, v_mirror, mirror_index)


# --------------------------------------------------------------------------- #
# Portable attention
# --------------------------------------------------------------------------- #


def _sdpa(
    q: torch.Tensor,
    k: torch.Tensor,
    v: torch.Tensor,
    mask=None,
    is_causal: bool = False,
    scale: float | None = None,
):
    """SDPA with grouped-query attention support across torch versions.

    ``scale=None`` keeps torch's own ``1/sqrt(E)`` default, so callers that do
    not care stay bit-identical; callers that do care must pass it explicitly
    or their ``softmax_scale`` silently evaporates on this backend.
    """
    use_gqa = q.size(1) != k.size(1)
    try:
        if use_gqa:
            return F.scaled_dot_product_attention(
                q, k, v, attn_mask=mask, is_causal=is_causal, enable_gqa=True, scale=scale
            )
        return F.scaled_dot_product_attention(
            q, k, v, attn_mask=mask, is_causal=is_causal, scale=scale
        )
    except TypeError:  # pragma: no cover - torch < 2.5
        if use_gqa:
            repeat = q.size(1) // k.size(1)
            k = k.repeat_interleave(repeat, dim=1)
            v = v.repeat_interleave(repeat, dim=1)
        return F.scaled_dot_product_attention(
            q, k, v, attn_mask=mask, is_causal=is_causal, scale=scale
        )


def _gather_cached(k_cache: torch.Tensor, v_cache: torch.Tensor, block_ids: list[int], length: int):
    """Materialize ``length`` KV tokens out of the paged cache."""
    block_size = k_cache.size(1)
    num_blocks = (length + block_size - 1) // block_size
    ids = [b for b in block_ids[:num_blocks] if b >= 0]
    if not ids:  # pragma: no cover - defensive
        raise RuntimeError("empty block table while gathering the KV cache")
    # A ``-1`` placeholder inside the blocks the request needs is not a short
    # read: the sequence's KV was never stored for those rows, so the copy below
    # would hand back fewer than ``length`` tokens and the slice would still
    # return the truncated tensor (``[:length]`` on a shorter axis is silent).
    # Attention then runs over the surviving prefix as if it were the whole
    # context, so the answer is wrong rather than an error.
    # ``_cache_view`` already refuses such a table (returning ``None``), which is
    # what routes short tables here, so refuse it here too.
    if len(ids) < num_blocks:
        raise RuntimeError(
            f"block table covers {len(ids)} of the {num_blocks} blocks needed for {length} tokens"
        )
    k = k_cache[ids].reshape(-1, k_cache.size(-2), k_cache.size(-1))[:length]
    v = v_cache[ids].reshape(-1, v_cache.size(-2), v_cache.size(-1))[:length]
    return k, v


def _cache_view(k_cache: torch.Tensor, v_cache: torch.Tensor, block_ids: list[int], length: int):
    """View ``length`` KV tokens directly out of the paged cache, no copy.

    Only possible when the block table is one contiguous ascending run, which
    is the normal case for a single freshly-allocated sequence.  Returns
    ``None`` otherwise (``-1`` padding, prefix-cache reuse, fragmented blocks)
    so the caller falls back to :func:`_gather_cached`.
    """
    block_size = k_cache.size(1)
    num_blocks = (length + block_size - 1) // block_size
    ids = block_ids[:num_blocks]
    # A table shorter than the request covers cannot be viewed: the slice below
    # would run past the declared blocks and read the next sequence's tokens out
    # of the cache.  Refuse it and let the caller gather what is really declared.
    if len(ids) < num_blocks:
        return None
    if not ids or ids[0] < 0:
        return None
    first = ids[0]
    for i, block_id in enumerate(ids):
        if block_id != first + i:
            return None
    offset = first * block_size
    k = k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))[offset : offset + length]
    v = v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))[offset : offset + length]
    return k, v


def _naive_prefill(q, k, v, k_cache, v_cache, context, scale):
    cu_q = context.cu_seqlens_q.tolist()
    cu_k = context.cu_seqlens_k.tolist()
    block_tables = context.block_tables.tolist() if context.block_tables is not None else None
    out = torch.empty_like(q)
    for i in range(len(cu_q) - 1):
        q_start, q_end = cu_q[i], cu_q[i + 1]
        k_start, k_end = cu_k[i], cu_k[i + 1]
        seqlen_q = q_end - q_start
        seqlen_k = k_end - k_start
        # Position of the first query inside its own sequence.
        first_pos = seqlen_k - seqlen_q
        q_i = q[q_start:q_end]
        if block_tables is not None:  # prefix cache / chunked prefill
            k_i, v_i = _gather_cached(k_cache, v_cache, block_tables[i], seqlen_k)
        else:
            k_i, v_i = k[k_start:k_end], v[k_start:k_end]
        if first_pos == 0 and seqlen_q == seqlen_k:  # plain causal mask
            mask, is_causal = None, True
        else:  # queries start mid-sequence: build the mask explicitly
            q_pos = torch.arange(first_pos, seqlen_k, device=q.device)
            k_pos = torch.arange(seqlen_k, device=q.device)
            mask, is_causal = k_pos.unsqueeze(0) <= q_pos.unsqueeze(1), False
        o = _sdpa(
            q_i.transpose(0, 1).unsqueeze(0),
            k_i.transpose(0, 1).unsqueeze(0),
            v_i.transpose(0, 1).unsqueeze(0),
            mask=mask,
            is_causal=is_causal,
            scale=scale,
        )
        out[q_start:q_end] = o.squeeze(0).transpose(0, 1)
    return out


def _step_memo(context) -> dict:
    """Step-scoped memo for decode metadata that only changes between steps.

    ``set_context`` builds a fresh ``Context`` per step, so anything memoised
    here dies with the step.  Duck-typed contexts that cannot hold the dict
    (tests pass minimal stand-ins) get a throwaway one: they recompute and stay
    correct, just without the saving.
    """
    memo = getattr(context, "decode_memo", None)
    if memo is None:
        memo = {}
        try:
            context.decode_memo = memo
        except AttributeError:
            pass
    return memo


def _naive_decode(q, k_cache, v_cache, context, k_mirror=None, v_mirror=None, scale=None):
    """Decode attention with one batched SDPA per layer instead of one per request.

    All requests in a decode step share the same query position, so their KV
    slices can be gathered into a single ``[B, H_kv, L, D]`` tensor (padded to
    the longest context) and attended together.  This replaces ``B`` tiny SDPA
    launches per layer with one, which is the dominant per-layer overhead on
    CPU.  Rows shorter than ``L`` are masked out.

    When a dense mirror is live and this step was written into it
    (``context.mirror_index`` is not ``None``), the ``[B, L]`` slice is a
    zero-copy view instead of an advanced-index gather + reshape + copy.
    Otherwise the paged gather below runs unchanged.
    """
    context_lens = context.context_lens
    block_tables = context.block_tables
    batch = q.size(0)
    memo = _step_memo(context)
    if batch == 1:
        # ``.tolist()``/``.item()`` are pure-metadata round-trips that only
        # change when the step does; one decode step runs every layer, so they
        # are computed once per step instead of once per layer.
        block_ids = memo.get("block_ids")
        if block_ids is None:
            block_ids = memo["block_ids"] = block_tables[0].tolist()
        length = memo.get("len0")
        if length is None:
            length = memo["len0"] = context_lens[0].item()
        cached = _cache_view(k_cache, v_cache, block_ids, length)
        if cached is None:  # fragmented / -1 padded table: copy as before
            cached = _gather_cached(k_cache, v_cache, block_ids, length)
        k_i, v_i = cached
        o = _sdpa(
            q[0:1].transpose(0, 1).unsqueeze(0),
            k_i.transpose(0, 1).unsqueeze(0),
            v_i.transpose(0, 1).unsqueeze(0),
            scale=scale,
        )
        return o.squeeze(0).transpose(0, 1)

    lengths = memo.get("lens")
    if lengths is None:
        lengths = memo["lens"] = context_lens.tolist()
    max_len = memo.get("max_len")
    if max_len is None:
        max_len = memo["max_len"] = max(lengths)
    mirrored = (
        k_mirror is not None
        and k_mirror.numel() > 0
        and context.mirror_index is not None
        and batch <= k_mirror.size(0)
        and max_len <= k_mirror.size(1)
        and (context.mirror_rows is None or context.mirror_rows.numel() == batch)
    )
    if mirrored:
        # Zero-copy contiguous-per-sequence view: row stride is the mirror's
        # token stride, so no gather, no reshape, no allocation.  Only valid
        # while batch entry ``i`` really owns row ``i``; a row released in the
        # middle of the batch leaves ``mirror_rows`` non-identity and the rows
        # must then be gathered in batch order (a small row-only copy, still
        # far cheaper than the per-token paged gather).
        rows = context.mirror_rows
        if rows is None:
            k = k_mirror[:batch, :max_len]
            v = v_mirror[:batch, :max_len]
        else:
            k = k_mirror.index_select(0, rows)[:, :max_len]
            v = v_mirror.index_select(0, rows)[:, :max_len]
    else:
        block_size = k_cache.size(1)
        num_blocks = (max_len + block_size - 1) // block_size
        ids = block_tables[:, :num_blocks].to(torch.long).clamp_(min=0)
        # [B, num_blocks, block_size, H, D] -> [B, L, H, D]
        k = k_cache[ids].reshape(batch, -1, k_cache.size(-2), k_cache.size(-1))[:, :max_len]
        v = v_cache[ids].reshape(batch, -1, v_cache.size(-2), v_cache.size(-1))[:, :max_len]
    q_b = q.unsqueeze(2)  # [B, H_q, 1, D]
    k_b = k.transpose(1, 2)  # [B, H_kv, L, D]
    v_b = v.transpose(1, 2)
    if "uniform" not in memo:
        memo["uniform"] = all(length == max_len for length in lengths)
    if memo["uniform"]:
        o = _sdpa(q_b, k_b, v_b, scale=scale)
    else:
        key_mask = torch.arange(max_len, device=q.device).unsqueeze(0) < context_lens.unsqueeze(1)
        o = _sdpa(q_b, k_b, v_b, mask=key_mask.unsqueeze(1).unsqueeze(2), scale=scale)
    return o.squeeze(2)


class Attention(nn.Module):
    def __init__(self, num_heads: int, head_dim: int, scale: float, num_kv_heads: int, backend: str = "naive"):
        super().__init__()
        self.num_heads = num_heads
        self.head_dim = head_dim
        self.scale = scale
        self.num_kv_heads = num_kv_heads
        self.backend = backend
        # Replaced by views into the runner-owned KV cache at startup.
        self.k_cache = torch.tensor([])
        self.v_cache = torch.tensor([])
        # Bounded dense decode mirror (runner-owned, eager decode only).  Empty
        # tensors mean "no mirror": every read takes the paged gather.
        self.k_mirror = torch.tensor([])
        self.v_mirror = torch.tensor([])

    def _flash_forward(self, q, k, v, context):
        from flash_attn import flash_attn_varlen_func, flash_attn_with_kvcache

        if context.is_prefill:
            if context.block_tables is not None:  # prefix cache: read keys from the cache
                k, v = self.k_cache, self.v_cache
            return flash_attn_varlen_func(
                q,
                k,
                v,
                max_seqlen_q=context.max_seqlen_q,
                cu_seqlens_q=context.cu_seqlens_q,
                max_seqlen_k=context.max_seqlen_k,
                cu_seqlens_k=context.cu_seqlens_k,
                softmax_scale=self.scale,
                causal=True,
                block_table=context.block_tables,
            )
        return flash_attn_with_kvcache(
            q.unsqueeze(1),
            self.k_cache,
            self.v_cache,
            cache_seqlens=context.context_lens,
            block_table=context.block_tables,
            softmax_scale=self.scale,
            causal=True,
        )

    def forward(self, q: torch.Tensor, k: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
        context = get_context()
        k_cache, v_cache = self.k_cache, self.v_cache
        cache_ready = k_cache.numel() > 0 and v_cache.numel() > 0
        mirror_index = context.mirror_index
        step_memo = _step_memo(context)
        if "slots_nonneg" not in step_memo:
            slot_mapping = context.slot_mapping
            step_memo["slots_nonneg"] = bool(
                slot_mapping is not None
                and slot_mapping.numel() > 0
                and int(slot_mapping.min()) >= 0
            )
        slots_nonneg = step_memo["slots_nonneg"]
        if cache_ready:
            store_kvcache(
                k,
                v,
                k_cache,
                v_cache,
                context.slot_mapping,
                k_mirror=self.k_mirror,
                v_mirror=self.v_mirror,
                mirror_index=mirror_index,
                slots_nonneg=slots_nonneg,
            )
        # Prefill also works without a cache (that is how the warmup runs), so
        # the flash path is chosen on device/backend alone for prefill.
        if self.backend == "flash" and q.is_cuda and (cache_ready or context.is_prefill):
            return self._flash_forward(q, k, v, context)
        if context.is_prefill:
            return _naive_prefill(q, k, v, k_cache, v_cache, context, self.scale)
        return _naive_decode(
        q, k_cache, v_cache, context, self.k_mirror, self.v_mirror, scale=self.scale
    )
