"""Loader must refuse partial/fused/unknown checkpoint tensors, not guess."""

import pytest
import torch
from safetensors.torch import save_file
from torch import nn

from mini_vllm.layers.linear import MergedColumnParallelLinear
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


def _load(tmp_path, tensors, name="model.safetensors"):
    save_file(tensors, str(tmp_path / name))
    model = _Toy()
    load_model(model, str(tmp_path))
    return model


def test_already_fused_key_is_a_named_error_and_writes_nothing(tmp_path):
    with pytest.raises(ValueError, match=r"gate_up_proj.*model\.safetensors"):
        _load(tmp_path, {"mlp.gate_up_proj.weight": torch.zeros(16, 8)})
    model = _Toy()
    assert torch.isnan(model.mlp.gate_up_proj.weight).all()


def test_unknown_key_is_skipped_with_a_warning(tmp_path, caplog):
    with caplog.at_level("WARNING"):
        _load(tmp_path, {"rotary_emb.inv_freq": torch.zeros(4)})
    assert "rotary_emb.inv_freq" in caplog.text


def test_partial_fused_shard_is_refused(tmp_path):
    with pytest.raises(ValueError, match="gate_up_proj.*received.*needs"):
        _load(tmp_path, {"mlp.gate_proj.weight": torch.zeros(8, 8)})


def test_complete_fused_shards_still_load(tmp_path):
    gate, up = torch.zeros(8, 8), torch.ones(8, 8)
    model = _load(tmp_path, {"mlp.gate_proj.weight": gate, "mlp.up_proj.weight": up})
    w = model.mlp.gate_up_proj.weight
    assert torch.isfinite(w).all() and torch.equal(w[:8], gate) and torch.equal(w[8:], up)
