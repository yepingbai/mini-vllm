"""RMSNorm must not narrow float64 through float32.

``float64`` is an admitted runtime dtype -- ``mini_vllm/config.py`` accepts it,
``tests/test_config_dtype_validation.py`` pins that acceptance and
``model_runner.py`` builds the whole model in the configured dtype -- but the
norm's widening predicate was ``orig_dtype is _f32``, so *everything else* took
the "cast up to float32" branch.  For float16/bfloat16 that is the right thing
(it is the whole point of the branch); for float64 it is a silent 7-digit
demotion of every norm output on every layer, and ``add_rms_forward`` rewrote
the residual stream itself at that precision, so the error compounded across
the 28 layers of Qwen3-0.6B.

Measured before the fix (H=1024, seed 0, exact float64 reference): 2.94e-07 on
``rms_forward`` and 3.05e-07 on the returned residual.  After: 0.0, i.e.
bitwise equal to the same arithmetic done in float64, while float32, float16
and bfloat16 outputs are bit-identical to before (their branch did not change).
"""

import torch

from mini_vllm.layers.layernorm import RMSNorm

H = 1024
EPS = 1e-6


def _reference(x: torch.Tensor) -> torch.Tensor:
    return x / torch.sqrt(x.pow(2).mean(dim=-1, keepdim=True) + EPS)


def _norm64(hidden: int = H) -> RMSNorm:
    """The module as ``model_runner`` would build it for dtype=float64."""
    return RMSNorm(hidden, eps=EPS).double()


def test_float64_rms_forward_is_exact():
    torch.manual_seed(0)
    x = torch.randn(4, H, dtype=torch.float64)
    norm = _norm64()
    out = norm.rms_forward(x)
    assert out.dtype is torch.float64
    # 1e-12 is ~5 orders of magnitude below the 2.94e-07 float32 round-trip the
    # old predicate cost, and ~4 orders above float64's own ulp at this scale.
    assert torch.allclose(out, _reference(x) * norm.weight, atol=1e-12, rtol=0), (
        (out - _reference(x) * norm.weight).abs().max().item()
    )


def test_float64_residual_stream_stays_float64():
    torch.manual_seed(0)
    x = torch.randn(8, H, dtype=torch.float64)
    residual = torch.randn(8, H, dtype=torch.float64)
    norm = _norm64()
    out, new_residual = norm.add_rms_forward(x, residual)
    total = x + residual
    assert new_residual.dtype is torch.float64
    assert torch.equal(new_residual, total), "the residual stream must not be rounded"
    assert torch.allclose(out, _reference(total) * norm.weight, atol=1e-12, rtol=0)


def test_float64_never_calls_float_cast(monkeypatch):
    """A float64 input must not take the narrowing branch at all."""
    calls = []
    real_float = torch.Tensor.float

    def _spy(self):
        calls.append(self.dtype)
        return real_float(self)

    monkeypatch.setattr(torch.Tensor, "float", _spy)
    x = torch.randn(2, H, dtype=torch.float64)
    norm = _norm64()
    norm.rms_forward(x)
    norm.add_rms_forward(x, x)
    assert calls == [], f"float64 was narrowed through float32: {calls}"


def test_half_precision_still_widens_to_float32(monkeypatch):
    """The widening branch keeps its original job: fp16/bf16 are cast up once.

    Unchanged, pre-existing behaviour, asserted bit-for-bit: one ``.float()`` per
    call, the norm runs in float32, the result is cast back for the cast-back and
    then the float32 weight promotes the product (so the returned dtype is
    float32 for a half-precision input -- that predates this patch).
    """
    seen = []
    real_float = torch.Tensor.float

    def _spy(self):
        seen.append(self.dtype)
        return real_float(self)

    monkeypatch.setattr(torch.Tensor, "float", _spy)
    norm = RMSNorm(H, eps=EPS)
    casts = []
    for dtype in (torch.float16, torch.bfloat16):
        x = torch.randn(2, H, dtype=dtype)
        before = len(seen)
        out = norm.rms_forward(x)
        casts.append(len(seen) - before)
        # ``real_float`` keeps the reference off the spy.
        ref = norm._norm(real_float(x)).to(dtype).float() * norm.weight
        assert torch.equal(out, ref)
    assert casts == [1, 1], f"expected exactly one widening cast per call, got {casts}"
    # The reference line casts too, so only assert that no float32/float64 tensor
    # was ever the *source* of a cast.
    assert set(seen) == {torch.float16, torch.bfloat16}, seen


def test_float32_still_takes_the_narrow_path_without_a_cast(monkeypatch):
    calls = []
    real_float = torch.Tensor.float

    def _spy(self):
        calls.append(self.dtype)
        return real_float(self)

    monkeypatch.setattr(torch.Tensor, "float", _spy)
    norm = RMSNorm(H, eps=EPS)
    x = torch.randn(2, H, dtype=torch.float32)
    out = norm.rms_forward(x)
    assert out.dtype is torch.float32
    assert calls == [], "float32 must stay in float32, as before"
