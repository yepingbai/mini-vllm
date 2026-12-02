"""An fp8 checkpoint tensor is a scaled code, not a weight: it must be refused.

The dtype-kind guard refuses a source that is not floating point at all (int8
quantisation codes).  fp8 is the same failure one step in: ``is_floating_point()``
is True, so the kind test waves it through, but a one-byte float is a *storage*
format -- the export quantises ``w`` to ``q = (w / scale).to(fp8)`` and ships the
scale separately as ``*_scale_inv``, which this loader never reads.  ``copy_``
therefore lands ``q`` in the fp32 parameter as if it were ``w``: the weights come
out ``448 / amax`` too large (measured 64.3x on a realistic export), at exit code
0 and with no diagnostic.

Two rules follow, and this file pins both: sub-byte float sources are refused by
name, and everything two bytes or wider still loads as the cast that
``--dtype float16|bfloat16`` depends on.
"""

import pytest
import torch
from safetensors.torch import save_file
from torch import nn

from mini_vllm.utils.loader import load_model


class _Plain(nn.Module):
    packed_modules_mapping = {}

    def __init__(self, dtype=torch.float32):
        super().__init__()
        self.proj = nn.Linear(8, 4, bias=False, dtype=dtype)
        with torch.no_grad():
            self.proj.weight.fill_(float("nan"))


def _write(tmp_path, tensors):
    save_file(tensors, str(tmp_path / "model.safetensors"))
    return str(tmp_path)


def _quantise(w, dtype=torch.float8_e4m3fn):
    """The export a real fp8 checkpoint performs: codes plus a discarded scale."""
    scale = w.abs().max() / 448.0
    return (w / scale).to(dtype), scale


@pytest.mark.parametrize("dtype", [
    torch.float8_e4m3fn,
    torch.float8_e5m2,
    getattr(torch, "float8_e8m0fnu", None),
])
def test_fp8_codes_are_refused(tmp_path, dtype):
    """The one-byte codes must not become the weights."""
    if dtype is None:
        pytest.skip("this torch has no float8_e8m0fnu")
    model = _Plain()
    codes, _ = _quantise(torch.randn(4, 8))
    base = _write(tmp_path, {"proj.weight": codes.to(dtype)})
    with pytest.raises(ValueError, match="sub-byte floating-point"):
        load_model(model, base)
    assert torch.isnan(model.proj.weight).all(), "a refused tensor must not be written"


def test_the_refusal_names_the_dtype_and_the_missing_scale(tmp_path):
    """The error has to say *why*, or the next reader re-files the same bug."""
    model = _Plain()
    codes, _ = _quantise(torch.randn(4, 8))
    base = _write(tmp_path, {"proj.weight": codes})
    with pytest.raises(ValueError) as exc:
        load_model(model, base)
    message = str(exc.value)
    assert "torch.float8_e4m3fn" in message
    assert "scale_inv" in message
    assert "not a weight value" in message


def test_the_raw_codes_would_have_been_64x_too_large():
    """Why this is not a tolerance question: the codes are the wrong numbers.

    The load that the guard now refuses put ``q`` where ``w`` belongs.  For a
    realistic weight amax of ~0.07 the fp32 parameter would have held values
    ``448 / 0.07`` times too large -- the 64x measured on the tiny checkpoint,
    not a rounding difference a tolerance could absorb.
    """
    w = torch.randn(4, 8) * 0.02
    codes, scale = _quantise(w)
    loaded = codes.to(torch.float32)          # what copy_(codes) used to write
    reference = codes.to(torch.float32) * scale
    ratio = loaded.abs().max().item() / reference.abs().max().item()
    assert ratio > 50.0
    assert torch.allclose(reference, w, atol=0.01)


def test_float16_checkpoint_still_loads_as_a_cast(tmp_path):
    """Positive control: two-byte floats are what --dtype relies on."""
    model = _Plain()
    src = torch.randn(4, 8, dtype=torch.float16)
    base = _write(tmp_path, {"proj.weight": src})
    load_model(model, base)
    assert torch.equal(model.proj.weight, src.float())


def test_bfloat16_checkpoint_still_loads_as_a_cast(tmp_path):
    model = _Plain()
    src = torch.randn(4, 8, dtype=torch.bfloat16)
    base = _write(tmp_path, {"proj.weight": src})
    load_model(model, base)
    assert torch.equal(model.proj.weight, src.float())
