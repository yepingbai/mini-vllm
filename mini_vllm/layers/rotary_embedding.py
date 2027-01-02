"""Rotary position embeddings (RoPE) with a precomputed cos/sin table."""

from functools import lru_cache

import torch
from torch import nn

from mini_vllm.platform import maybe_compile

_chunk = torch.chunk
_cat = torch.cat
_f32 = torch.float32


def apply_rotary_emb(x: torch.Tensor, cos: torch.Tensor, sin: torch.Tensor) -> torch.Tensor:
    # ``.float()``/``.to(dtype)`` are no-ops in the fp32 decode/prefill case but
    # still dispatch; skipping them when the dtype already matches changes no
    # value and removes four dispatches per layer.
    xf = x if x.dtype is _f32 else x.float()
    x1, x2 = _chunk(xf, 2, dim=-1)
    y1 = x1 * cos - x2 * sin
    y2 = x2 * cos + x1 * sin
    out = _cat((y1, y2), dim=-1)
    return out if out.dtype is x.dtype else out.to(x.dtype)


class RotaryEmbedding(nn.Module):
    def __init__(self, head_size: int, rotary_dim: int, max_position_embeddings: int, base: float):
        super().__init__()
        self.head_size = head_size
        assert rotary_dim == head_size, "partial rotary embeddings are not supported"
        inv_freq = 1.0 / (base ** (torch.arange(0, rotary_dim, 2, dtype=torch.float) / rotary_dim))
        positions = torch.arange(max_position_embeddings, dtype=torch.float)
        freqs = torch.einsum("i,j -> ij", positions, inv_freq)
        cache = torch.cat((freqs.cos(), freqs.sin()), dim=-1).unsqueeze_(1)
        self.register_buffer("cos_sin_cache", cache, persistent=False)

    @maybe_compile
    def forward(self, positions: torch.Tensor, query: torch.Tensor, key: torch.Tensor):
        cos_sin = self.cos_sin_cache[positions]
        cos, sin = cos_sin.chunk(2, dim=-1)
        return apply_rotary_emb(query, cos, sin), apply_rotary_emb(key, cos, sin)


@lru_cache(maxsize=8)
def get_rope(head_size: int, rotary_dim: int, max_position: int, base: float) -> RotaryEmbedding:
    return RotaryEmbedding(head_size, rotary_dim, max_position, base)
