"""A checkpoint tensor that is not a float at all must be refused, not cast.

``param.data.copy_`` casts as well as copies.  The shape guard already refuses
a tensor that cannot *be* the weight's value; dtype kind is the same failure
class one step further in: an int8 quantisation code (meaningless without its
scale) with exactly the destination's shape is copied straight in, so a
gigabyte of ``[-127, 127]`` codes lands in a float32 parameter at exit code 0
and every logit is multiplied by roughly 600.  Nothing warns.

Float-family casts stay accepted -- ``--dtype float16|bfloat16`` depends on
them -- so the rule is narrower than "dtypes must match": only a
*non-floating-point* source into a *floating-point* parameter is refused.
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


def test_int8_codes_are_refused(tmp_path):
    """The quantisation codes must not become the weights."""
    model = _Plain()
    base = _write(tmp_path, {"proj.weight": torch.arange(32, dtype=torch.int8).reshape(4, 8)})
    with pytest.raises(ValueError, match="not a floating-point weight"):
        load_model(model, base)
    assert torch.isnan(model.proj.weight).all(), "a refused tensor must not be written"


def test_bool_mask_is_refused(tmp_path):
    model = _Plain()
    base = _write(tmp_path, {"proj.weight": torch.zeros(4, 8, dtype=torch.bool)})
    with pytest.raises(ValueError, match="not a floating-point weight"):
        load_model(model, base)
    assert torch.isnan(model.proj.weight).all()


def test_float16_checkpoint_still_loads_as_a_cast(tmp_path):
    """Positive control: float-family casts are what --dtype relies on."""
    model = _Plain()
    src = torch.randn(4, 8, dtype=torch.float16)
    base = _write(tmp_path, {"proj.weight": src})
    load_model(model, base)
    assert torch.equal(model.proj.weight, src.float())
