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


def _store_kvcache_torch(key, value, k_cache, v_cache, slot_mapping):
    # [N, H, D] and [num_blocks, block_size, H, D] -> flat slot view
    flat_k = k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))
    flat_v = v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))
    # Every slot produced by ``prepare_decode``/``prepare_prefill`` is a real
    # block slot, so ``slot_mapping`` has no ``-1`` sentinel on the hot path and
    # the old ``!= -1`` mask was all-True: building it (compare + ``any`` +
    # ``nonzero`` + three boolean indexes) was pure per-layer dispatch overhead.
    # One cheap guard keeps the masked fallback for any caller that does pass a
    # sentinel, so stored values stay byte-identical either way.
    if bool((slot_mapping >= 0).all()):
        slots = slot_mapping.to(torch.long)
        flat_k.index_copy_(0, slots, key)
        flat_v.index_copy_(0, slots, value)
        return
    mask = slot_mapping != -1
    if not bool(mask.any()):
        return
    slots = slot_mapping[mask].to(torch.long)
    flat_k.index_copy_(0, slots, key[mask].to(flat_k.dtype))
    flat_v.index_copy_(0, slots, value[mask].to(flat_v.dtype))


def store_kvcache(key, value, k_cache, v_cache, slot_mapping) -> None:
    """Scatter the newly computed keys/values into the paged cache."""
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
        _store_kvcache_torch(key, value, k_cache, v_cache, slot_mapping)


# --------------------------------------------------------------------------- #
# Portable attention
# --------------------------------------------------------------------------- #


def _sdpa(q: torch.Tensor, k: torch.Tensor, v: torch.Tensor, mask=None, is_causal: bool = False):
    """SDPA with grouped-query attention support across torch versions."""
    use_gqa = q.size(1) != k.size(1)
    try:
        if use_gqa:
            return F.scaled_dot_product_attention(
                q, k, v, attn_mask=mask, is_causal=is_causal, enable_gqa=True
            )
        return F.scaled_dot_product_attention(q, k, v, attn_mask=mask, is_causal=is_causal)
    except TypeError:  # pragma: no cover - torch < 2.5
        if use_gqa:
            repeat = q.size(1) // k.size(1)
            k = k.repeat_interleave(repeat, dim=1)
            v = v.repeat_interleave(repeat, dim=1)
        return F.scaled_dot_product_attention(q, k, v, attn_mask=mask, is_causal=is_causal)


def _gather_cached(k_cache: torch.Tensor, v_cache: torch.Tensor, block_ids: list[int], length: int):
    """Materialize ``length`` KV tokens out of the paged cache."""
    block_size = k_cache.size(1)
    num_blocks = (length + block_size - 1) // block_size
    ids = [b for b in block_ids[:num_blocks] if b >= 0]
    if not ids:  # pragma: no cover - defensive
        raise RuntimeError("empty block table while gathering the KV cache")
    k = k_cache[ids].reshape(-1, k_cache.size(-2), k_cache.size(-1))[:length]
    v = v_cache[ids].reshape(-1, v_cache.size(-2), v_cache.size(-1))[:length]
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
        )
        out[q_start:q_end] = o.squeeze(0).transpose(0, 1)
    return out


# Per-step decode plan.  Every layer of one decode step sees the very same
# ``block_tables`` / ``context_lens`` tensors (``prepare_decode`` builds them
# once per step), yet the block-id list, the ``num_blocks`` slice and the
# padding mask were re-derived once per layer (28x per step), and a Python list
# had to be re-converted to a tensor on every ``k_cache[ids]`` call.  The cache
# is keyed on object identity and holds references to the key tensors, so their
# ids can never be recycled while an entry is live; a new step allocates new
# tensors and therefore misses the cache.
_STEP_PLAN: list = [None, None, None]  # block_tables, context_lens, plan


def _decode_plan(context, k_cache) -> tuple:
    block_tables = context.block_tables
    context_lens = context.context_lens
    if _STEP_PLAN[0] is block_tables and _STEP_PLAN[1] is context_lens:
        return _STEP_PLAN[2]
    block_size = k_cache.size(1)
    if context_lens.numel() == 1:
        length = context_lens[0].item()
        num_blocks = (length + block_size - 1) // block_size
        ids = [b for b in block_tables[0].tolist()[:num_blocks] if b >= 0]
        if not ids:  # pragma: no cover - defensive
            raise RuntimeError("empty block table while gathering the KV cache")
        plan = ("single", torch.tensor(ids, dtype=torch.long), length)
    else:
        lengths = context_lens.tolist()
        max_len = max(lengths)
        num_blocks = (max_len + block_size - 1) // block_size
        ids = block_tables[:, :num_blocks].to(torch.long).clamp_(min=0)
        mask = None
        if any(length != max_len for length in lengths):
            key_mask = torch.arange(max_len, device=context_lens.device).unsqueeze(0) < (
                context_lens.unsqueeze(1)
            )
            mask = key_mask.unsqueeze(1).unsqueeze(2)
        plan = ("batch", ids, max_len, mask)
    _STEP_PLAN[0], _STEP_PLAN[1], _STEP_PLAN[2] = block_tables, context_lens, plan
    return plan


def _naive_decode(q, k_cache, v_cache, context):
    """Decode attention with one batched SDPA per layer instead of one per request.

    All requests in a decode step share the same query position, so their KV
    slices can be gathered into a single ``[B, H_kv, L, D]`` tensor (padded to
    the longest context) and attended together.  This replaces ``B`` tiny SDPA
    launches per layer with one, which is the dominant per-layer overhead on
    CPU.  Rows shorter than ``L`` are masked out.

    The step-invariant block-index/mask plan is built once per step by
    ``_decode_plan`` instead of once per layer.
    """
    plan = _decode_plan(context, k_cache)
    if plan[0] == "single":
        ids, length = plan[1], plan[2]
        k_i = k_cache.index_select(0, ids).reshape(-1, k_cache.size(-2), k_cache.size(-1))[:length]
        v_i = v_cache.index_select(0, ids).reshape(-1, v_cache.size(-2), v_cache.size(-1))[:length]
        o = _sdpa(
            q[0:1].transpose(0, 1).unsqueeze(0),
            k_i.transpose(0, 1).unsqueeze(0),
            v_i.transpose(0, 1).unsqueeze(0),
        )
        return o.squeeze(0).transpose(0, 1)

    ids, max_len, mask = plan[1], plan[2], plan[3]
    batch = q.size(0)
    # [B, num_blocks, block_size, H, D] -> [B, L, H, D]
    k = k_cache[ids].reshape(batch, -1, k_cache.size(-2), k_cache.size(-1))[:, :max_len]
    v = v_cache[ids].reshape(batch, -1, v_cache.size(-2), v_cache.size(-1))[:, :max_len]
    q_b = q.unsqueeze(2)  # [B, H_q, 1, D]
    k_b = k.transpose(1, 2)  # [B, H_kv, L, D]
    v_b = v.transpose(1, 2)
    if mask is None:
        o = _sdpa(q_b, k_b, v_b)
    else:
        o = _sdpa(q_b, k_b, v_b, mask=mask)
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
        if cache_ready:
            store_kvcache(k, v, k_cache, v_cache, context.slot_mapping)
        # Prefill also works without a cache (that is how the warmup runs), so
        # the flash path is chosen on device/backend alone for prefill.
        if self.backend == "flash" and q.is_cuda and (cache_ready or context.is_prefill):
            return self._flash_forward(q, k, v, context)
        if context.is_prefill:
            return _naive_prefill(q, k, v, k_cache, v_cache, context, self.scale)
        return _naive_decode(q, k_cache, v_cache, context)
