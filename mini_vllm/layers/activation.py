"""Activation functions."""

import torch
import torch.nn.functional as F
from torch import nn

from mini_vllm.platform import maybe_compile


class SiluAndMul(nn.Module):
    """``silu(x[:d]) * x[d:]`` — the fused SwiGLU gate used by Qwen/Llama MLPs."""

    @maybe_compile
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x, y = x.chunk(2, -1)
        return F.silu(x) * y
