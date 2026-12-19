"""A tensor whose shape cannot be the parameter's must be refused, not broadcast.

``param.data.copy_`` right-aligns a lower-rank source and repeats every size-1
dimension, so a ``[1, 8]`` tensor fills a ``[16, 8]`` weight with one repeated
row and a ``[8]`` vector fills it with 16 repeated rows, both at exit code 0.
The loader's rule is therefore *shape*: after the layer's own ``weight_loader``
has picked its shard with ``narrow``/``chunk``, the source must have exactly the
destination view's shape.  Dtype is deliberately not policed, so every cast the
loader accepted before (``--dtype float16`` included) is still accepted.
"""

import pytest
import torch
from safetensors.torch import save_file
from torch import nn

from mini_vllm.layers.linear import (
    MergedColumnParallelLinear,
    QKVParallelLinear,
    RowParallelLinear,
)
from mini_vllm.utils import parallel
from mini_vllm.utils.loader import load_model

MAPPING = {"gate_proj": ("gate_up_proj", 0), "up_proj": ("gate_up_proj", 1)}


class _MLP(nn.Module):
    def __init__(self):
        super().__init__()
        self.gate_up_proj = MergedColumnParallelLinear(8, [8, 8])


class _Toy(nn.Module):
    packed_modules_mapping = MAPPING

    def __init__(self):
        super().__init__()
        self.mlp = _MLP()
        for p in self.parameters():
            p.data.fill_(float("nan"))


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


def test_broadcast_is_refused_on_the_bare_parameter(tmp_path):
    """A [1, 8] tensor would become four identical rows of a [4, 8] weight."""
    model = _Plain()
    path = _write(tmp_path, {"proj.weight": torch.zeros(1, 8)})

    with pytest.raises(ValueError) as info:
        load_model(model, path)
    message = str(info.value)
    assert "proj.weight" in message and "model.safetensors" in message
    assert "shape (1, 8)" in message
    assert "destination is shape (4, 8)" in message
    assert "sizes differ at dimension(s) 0" in message
    assert torch.isnan(model.proj.weight).all(), "nothing may be written before the refusal"


def test_broadcast_is_refused_inside_a_packed_shard_view(tmp_path):
    """The broadcast happens inside MergedColumnParallelLinear's weight_loader."""
    model = _Toy()
    path = _write(tmp_path, {
        "mlp.gate_proj.weight": torch.zeros(1, 8),
        "mlp.up_proj.weight": torch.ones(8, 8),
    })

    with pytest.raises(ValueError) as info:
        load_model(model, path)
    message = str(info.value)
    assert "mlp.gate_proj.weight" in message
    assert "shape (1, 8)" in message
    assert "destination is shape (8, 8)" in message
    assert "gate_up_proj.weight" in message and "shape (16, 8)" in message
    assert torch.isnan(model.mlp.gate_up_proj.weight).all()


def test_lower_rank_tensor_is_refused(tmp_path):
    model = _Plain()
    path = _write(tmp_path, {"proj.weight": torch.zeros(8)})

    with pytest.raises(ValueError, match=r"1-D but the destination is 2-D"):
        load_model(model, path)
    assert torch.isnan(model.proj.weight).all()


def test_the_measured_qkv_corruption_is_refused(tmp_path):
    """The reproduced case: [1, 1024] into the (2048, 1024) q shard.

    Unpatched this loads at exit code 0 and the q shard becomes 2048 identical
    rows; the golden accuracy then drops.  The refusal must name both shapes.
    """
    class _Attn(nn.Module):
        def __init__(self):
            super().__init__()
            self.qkv_proj = QKVParallelLinear(1024, 128, total_num_heads=16,
                                              total_num_kv_heads=8)

    class _Model(nn.Module):
        packed_modules_mapping = {
            "q_proj": ("qkv_proj", "q"),
            "k_proj": ("qkv_proj", "k"),
            "v_proj": ("qkv_proj", "v"),
        }

        def __init__(self):
            super().__init__()
            self.attn = _Attn()
            for p in self.parameters():
                p.data.fill_(float("nan"))

    model = _Model()
    path = _write(tmp_path, {
        "attn.q_proj.weight": torch.zeros(1, 1024),
        "attn.k_proj.weight": torch.ones(1024, 1024),
        "attn.v_proj.weight": torch.ones(1024, 1024),
    })

    with pytest.raises(ValueError) as info:
        load_model(model, path)
    message = str(info.value)
    assert "attn.q_proj.weight" in message
    assert "shape (1, 1024)" in message
    assert "destination is shape (2048, 1024)" in message
    # The q rows are the ones the bad tensor would have filled; they stay NaN.
    assert torch.isnan(model.attn.qkv_proj.weight[:2048]).all()


def test_a_legal_larger_shard_is_not_refused_at_tp2(tmp_path):
    """RowParallelLinear narrows the checkpoint tensor: a larger source is legal."""
    parallel.init_parallel_state(0, 2)
    try:
        model = nn.Module()
        model.packed_modules_mapping = {}
        model.proj = RowParallelLinear(8, 4)
        full = torch.arange(32, dtype=torch.float32).reshape(4, 8)
        path = _write(tmp_path, {"proj.weight": full})

        load_model(model, path)
        assert torch.equal(model.proj.weight.detach(), full.narrow(1, 0, 4))
    finally:
        parallel.init_parallel_state(0, 1)


def test_a_legal_packed_checkpoint_loads_byte_exactly(tmp_path):
    model = _Toy()
    model.plain = nn.Linear(8, 4, bias=False)
    gate, up, plain = torch.randn(8, 8), torch.randn(8, 8), torch.randn(4, 8)
    path = _write(tmp_path, {
        "mlp.gate_proj.weight": gate,
        "mlp.up_proj.weight": up,
        "plain.weight": plain,
    })

    load_model(model, path)

    w = model.mlp.gate_up_proj.weight.detach()
    assert torch.equal(w[:8], gate) and torch.equal(w[8:], up)
    assert torch.equal(model.plain.weight.detach(), plain)


def test_dtype_is_not_policed(tmp_path):
    """No dtype policy change: a same-shape float64 tensor still loads and casts."""
    model = _Plain(dtype=torch.float32)
    source = torch.arange(32, dtype=torch.float64).reshape(4, 8) / 4
    path = _write(tmp_path, {"proj.weight": source})

    load_model(model, path)
    assert torch.equal(model.proj.weight.detach(), source.to(torch.float32))
