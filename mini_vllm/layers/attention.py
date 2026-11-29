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


def _store_kvcache_torch_masked(key, value, k_cache, v_cache, slot_mapping):
    """Original scatter path; kept as the fallback for exotic layouts/``-1`` slots."""
    # [N, H, D] and [num_blocks, block_size, H, D] -> flat slot view
    flat_k = k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))
    flat_v = v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))
    mask = slot_mapping != -1
    if not bool(mask.any()):
        return
    slots = slot_mapping[mask].to(torch.long)
    flat_k.index_copy_(0, slots, key[mask].to(flat_k.dtype))
    flat_v.index_copy_(0, slots, value[mask].to(flat_v.dtype))


def _store_kvcache_torch_fused(key, value, k_cache, v_cache, slot_mapping) -> bool:
    """Write K and V for one layer with a single ``index_copy_``.

    ``ModelRunner`` allocates ``kv_cache`` as ``(2, num_layers, blocks,
    block_size, H, D)`` and hands each layer ``kv_cache[0, layer]`` /
    ``kv_cache[1, layer]``.  For a given layer the V block therefore starts
    exactly ``num_layers * k_cache.numel()`` elements after the K block, so a
    rank-3 ``as_strided`` alias whose dim-0 stride is that offset covers both
    tensors.  One ``index_copy_`` along dim 1 then writes K and V together,
    halving the per-layer dispatch count of the store.

    Returns ``False`` when the layout assumptions do not hold, so the caller
    can fall back to the masked path.
    """
    if not (k_cache.is_contiguous() and v_cache.is_contiguous()):
        return False
    if not (k_cache.dtype == v_cache.dtype == key.dtype == value.dtype):
        return False
    if not (k_cache.device == v_cache.device == key.device == value.device):
        return False
    numel = k_cache.numel()
    if numel == 0:
        return False
    elem = k_cache.element_size()
    v_off = (v_cache.data_ptr() - k_cache.data_ptr()) // elem
    if v_off <= 0 or v_off % numel != 0:
        return False
    storage = k_cache.untyped_storage()
    if k_cache.storage_offset() + v_off + numel > storage.size() // elem:
        return False
    num_heads, head_dim = k_cache.size(-2), k_cache.size(-1)
    width = num_heads * head_dim
    rows = numel // width
    dest = torch.as_strided(
        k_cache,
        (2, rows, width),
        (v_off, width, 1),
        storage_offset=k_cache.storage_offset(),
    )
    n = key.numel() // width
    src = torch.stack((key.reshape(n, width), value.reshape(n, width)))
    dest.index_copy_(1, slot_mapping.to(torch.long), src)
    return True


def _store_kvcache_torch(key, value, k_cache, v_cache, slot_mapping):
    # The engine never emits -1 slots (prepare_prefill/prepare_decode only
    # build slots from real blocks), so one cheap check keeps the fast path
    # single-dispatch while preserving the old semantics if it ever changes.
    if slot_mapping.numel() and bool((slot_mapping < 0).any()):
        _store_kvcache_torch_masked(key, value, k_cache, v_cache, slot_mapping)
        return
    try:
        if _store_kvcache_torch_fused(key, value, k_cache, v_cache, slot_mapping):
            return
    except (RuntimeError, IndexError, NotImplementedError):
        pass
    _store_kvcache_torch_masked(key, value, k_cache, v_cache, slot_mapping)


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


def _naive_decode(q, k_cache, v_cache, context):
    """Decode attention with one batched SDPA per layer instead of one per request.

    All requests in a decode step share the same query position, so their KV
    slices can be gathered into a single ``[B, H_kv, L, D]`` tensor (padded to
    the longest context) and attended together.  This replaces ``B`` tiny SDPA
    launches per layer with one, which is the dominant per-layer overhead on
    CPU.  Rows shorter than ``L`` are masked out.
    """
    context_lens = context.context_lens
    block_tables = context.block_tables
    batch = q.size(0)
    if batch == 1:
        k_i, v_i = _gather_cached(k_cache, v_cache, block_tables[0].tolist(), context_lens[0].item())
        o = _sdpa(
            q[0:1].transpose(0, 1).unsqueeze(0),
            k_i.transpose(0, 1).unsqueeze(0),
            v_i.transpose(0, 1).unsqueeze(0),
        )
        return o.squeeze(0).transpose(0, 1)

    lengths = context_lens.tolist()
    max_len = max(lengths)
    block_size = k_cache.size(1)
    num_blocks = (max_len + block_size - 1) // block_size
    ids = block_tables[:, :num_blocks].to(torch.long).clamp_(min=0)
    # [B, num_blocks, block_size, H, D] -> [B, L, H, D]
    k = k_cache[ids].reshape(batch, -1, k_cache.size(-2), k_cache.size(-1))[:, :max_len]
    v = v_cache[ids].reshape(batch, -1, v_cache.size(-2), v_cache.size(-1))[:, :max_len]
    q_b = q.unsqueeze(2)  # [B, H_q, 1, D]
    k_b = k.transpose(1, 2)  # [B, H_kv, L, D]
    v_b = v.transpose(1, 2)
    if all(length == max_len for length in lengths):
        o = _sdpa(q_b, k_b, v_b)
    else:
        key_mask = torch.arange(max_len, device=q.device).unsqueeze(0) < context_lens.unsqueeze(1)
        o = _sdpa(q_b, k_b, v_b, mask=key_mask.unsqueeze(1).unsqueeze(2))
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
