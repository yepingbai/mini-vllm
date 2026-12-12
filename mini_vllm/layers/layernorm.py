"""RMSNorm with a fused residual add."""

import torch
from torch import nn

from mini_vllm.platform import maybe_compile

_rsqrt = torch.rsqrt
_f32 = torch.float32
# Dtypes whose arithmetic is already at least as precise as the fp32 the
# widening branch computes in.  ``float64`` belongs here: ``config.py`` admits
# it, ``tests/test_config_dtype_validation.py`` pins it and
# ``model_runner.py`` builds the whole model in it, but ``orig_dtype is _f32``
# sent it down the *narrowing* branch, so every norm round-tripped through
# float32 (~3e-7 relative) and the residual stream was rewritten at that
# precision on every one of the 28 layers.
_wide = (_f32, torch.float64)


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
        xf = x if orig_dtype in _wide else x.float()
        out = self._norm(xf)
        if out.dtype is not orig_dtype:
            out = out.to(orig_dtype)
        return out * self.weight

    @maybe_compile
    def add_rms_forward(self, x: torch.Tensor, residual: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        orig_dtype = x.dtype
        if orig_dtype in _wide:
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
