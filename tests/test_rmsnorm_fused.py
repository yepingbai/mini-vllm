"""RMSNorm must be a bit-exact fusion, not a numerics change.

Cycle 132037 replaced the decomposed ``pow/mean/rsqrt/mul/weight`` chain with
the single native ``torch.nn.functional.rms_norm`` kernel.  There are 113
RMSNorm calls per batch-1 decode step (12.9% of the step clock) and 5 per layer
across 512 prefill rows (19.9% of a 512-token prefill step), so the win is
entirely dispatch removal -- which is only admissible if the numbers do not
move at all.  These tests pin that: same dtype, ``torch.equal`` on every row
count the engine actually feeds it, and the residual-add path still returns the
pre-norm residual rather than the normalised value.
"""

import pytest
import torch

from mini_vllm.layers.layernorm import RMSNorm

H = 1024


def _module() -> RMSNorm:
    torch.manual_seed(0)
    module = RMSNorm(H)
    with torch.no_grad():
        module.weight.copy_(torch.randn(H).abs() + 0.5)
    return module


def _reference_norm(module: RMSNorm, x: torch.Tensor) -> torch.Tensor:
    """The exact chain the fused kernel replaced."""
    variance = x.pow(2).mean(dim=-1, keepdim=True)
    return x * torch.rsqrt(variance + module.eps)


def _reference_rms(module: RMSNorm, x: torch.Tensor) -> torch.Tensor:
    orig_dtype = x.dtype
    return (_reference_norm(module, x.float()).to(orig_dtype)) * module.weight


def _reference_add(module: RMSNorm, x: torch.Tensor, residual: torch.Tensor):
    orig_dtype = x.dtype
    total = x.float() + residual.float()
    return (_reference_norm(module, total).to(orig_dtype)) * module.weight, total.to(orig_dtype)


@pytest.mark.parametrize("rows", [1, 7, 8, 512, 4095, 4096])
def test_rms_forward_is_bit_identical(rows: int) -> None:
    module = _module()
    x = torch.randn(rows, H)

    got = module.rms_forward(x)
    want = _reference_rms(module, x)

    assert got.dtype == want.dtype
    assert torch.equal(got, want), (got - want).abs().max().item()


@pytest.mark.parametrize("rows", [1, 8, 512, 4096])
def test_add_rms_forward_is_bit_identical(rows: int) -> None:
    module = _module()
    x = torch.randn(rows, H)
    residual = torch.randn(rows, H)

    got, got_residual = module.add_rms_forward(x, residual)
    want, want_residual = _reference_add(module, x, residual)

    assert torch.equal(got, want), (got - want).abs().max().item()
    assert torch.equal(got_residual, want_residual)
    # The residual handed to the next layer is the sum, not the normalisation.
    assert torch.equal(got_residual, x + residual)


@pytest.mark.parametrize("dtype", [torch.bfloat16, torch.float16])
def test_half_precision_falls_back_to_the_legacy_chain(dtype: torch.dtype) -> None:
    """The fused kernel only claims fp32; other dtypes must be untouched.

    On bf16/fp16 the native kernel reassociates against the legacy
    cast-then-multiply order, so the module is required to hand those inputs to
    the original chain verbatim -- and to keep returning that chain's dtype
    (the weight's, not the input's).
    """
    module = _module()
    x = torch.randn(8, H, dtype=dtype)
    residual = torch.randn(8, H, dtype=dtype)

    got = module.rms_forward(x)
    want = _reference_rms(module, x)
    assert got.dtype == want.dtype
    assert torch.equal(got, want)

    got_add, got_residual = module.add_rms_forward(x, residual)
    want_add, want_residual = _reference_add(module, x, residual)
    assert got_add.dtype == want_add.dtype
    assert torch.equal(got_add, want_add)
    assert torch.equal(got_residual, want_residual)


def test_fused_kernel_receives_unity_weight_scaling() -> None:
    """A zeroed weight must still zero the output, i.e. weight is applied."""
    module = _module()
    x = torch.randn(8, H)
    with torch.no_grad():
        module.weight.zero_()

    assert torch.equal(module.rms_forward(x), torch.zeros(8, H))
