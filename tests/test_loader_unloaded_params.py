"""A checkpoint that never delivered a parameter must be refused, not warned about.

``load_model`` already refuses a packed projection that received only some of
its shards, because the untouched rows keep ``torch.empty()`` data.  A plain
parameter that received nothing at all used to be downgraded to a warning, so a
truncated download or a stale export booted and served garbage with no error.
The one legitimate case is a tied weight: ``lm_head.weight`` that shares
storage with ``embed.weight`` never arrives on its own, and is distinguished
here by pointer identity rather than by name.
"""

import pytest
import torch
from safetensors.torch import save_file
from torch import nn

from mini_vllm.utils.loader import load_model


class _TwoLinear(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.a = nn.Linear(4, 4, bias=False)
        self.b = nn.Linear(4, 4, bias=False)
        self.packed_modules_mapping = {}


class _Tied(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.embed = nn.Embedding(4, 4)
        self.lm_head = nn.Linear(4, 4, bias=False)
        self.lm_head.weight = self.embed.weight
        self.packed_modules_mapping = {}


def _write(tmp_path, tensors):
    directory = tmp_path / "ckpt"
    directory.mkdir()
    save_file(tensors, str(directory / "model.safetensors"))
    return str(directory)


def test_missing_plain_parameter_is_refused(tmp_path):
    model = _TwoLinear()
    with torch.no_grad():
        model.b.weight.fill_(float("nan"))
    path = _write(tmp_path, {"a.weight": torch.ones(4, 4)})

    with pytest.raises(ValueError) as excinfo:
        load_model(model, path)

    message = str(excinfo.value)
    assert "b.weight" in message
    assert "incomplete checkpoint" in message
    # The refusal happens before anything can be served, and it names the file set.
    assert path in message
    assert torch.isnan(model.b.weight).all()


def test_missing_tied_alias_still_loads(tmp_path):
    model = _Tied()
    path = _write(tmp_path, {"embed.weight": torch.arange(16, dtype=torch.float32).reshape(4, 4)})

    load_model(model, path)

    assert torch.equal(model.embed.weight, torch.arange(16, dtype=torch.float32).reshape(4, 4))
    assert model.lm_head.weight.data_ptr() == model.embed.weight.data_ptr()


def test_complete_checkpoint_loads_every_parameter(tmp_path):
    model = _TwoLinear()
    path = _write(tmp_path, {"a.weight": torch.ones(4, 4), "b.weight": torch.full((4, 4), 2.0)})

    load_model(model, path)

    assert torch.equal(model.a.weight, torch.ones(4, 4))
    assert torch.equal(model.b.weight, torch.full((4, 4), 2.0))


def test_tensor_naming_no_parameter_is_still_skipped(tmp_path):
    model = _TwoLinear()
    path = _write(
        tmp_path,
        {
            "a.weight": torch.ones(4, 4),
            "b.weight": torch.ones(4, 4),
            "model.layers.0.self_attn.rotary_emb.inv_freq": torch.zeros(2),
        },
    )

    load_model(model, path)

    assert torch.equal(model.a.weight, torch.ones(4, 4))
    assert torch.equal(model.b.weight, torch.ones(4, 4))
