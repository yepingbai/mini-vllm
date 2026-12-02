"""RMSNorm with a fused residual add."""

import torch
from torch import nn

from mini_vllm.platform import maybe_compile

_rsqrt = torch.rsqrt
_f32 = torch.float32


def _norm(x: torch.Tensor, eps: float) -> torch.Tensor:
    variance = x.pow(2).mean(dim=-1, keepdim=True)
    return x * _rsqrt(variance + eps)


class RMSNorm(nn.Module):
    def __init__(self, hidden_size: int, eps: float = 1e-6):
        super().__init__()
        self.eps = eps
        self.weight = nn.Parameter(torch.ones(hidden_size))

    def _norm(self, x: torch.Tensor) -> torch.Tensor:
        return _norm(x, self.eps)

    @maybe_compile
    def rms_forward(self, x: torch.Tensor) -> torch.Tensor:
        orig_dtype = x.dtype
        xf = x if orig_dtype is _f32 else x.float()
        out = self._norm(xf)
        if out.dtype is not orig_dtype:
            out = out.to(orig_dtype)
        return out * self.weight

    @maybe_compile
    def add_rms_forward(self, x: torch.Tensor, residual: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        orig_dtype = x.dtype
        if orig_dtype is _f32:
            total = x + residual
            residual = total
        else:
            total = x.float() + residual.float()
            residual = total.to(orig_dtype)
        out = self._norm(total)
        if out.dtype is not orig_dtype:
            out = out.to(orig_dtype)
        return out * self.weight, residual

    def forward(
        self,
        x: torch.Tensor,
        residual: torch.Tensor | None = None,
    ) -> torch.Tensor | tuple[torch.Tensor, torch.Tensor]:
        if residual is None:
            return self.rms_forward(x)
        return self.add_rms_forward(x, residual)
