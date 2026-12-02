"""A shard window that belongs to another rank must not load at exit code 0.

The loader derives its narrow from the *destination* and narrows its own rank's
window out of one full checkpoint tensor.  Feed it a checkpoint that is already
sharded for a smaller world size and the narrow still lands exactly on the
destination's shape on the low ranks, so ``copy_`` fills them verbatim with a
legal slice of the right tensor that belongs to some other rank -- no shape
error, no dtype error, exit code 0.  Only the pre-narrow shapes can tell.
"""

import pytest
import torch
from safetensors.torch import save_file
from torch import nn

from mini_vllm.layers.linear import (
    ColumnParallelLinear,
    MergedColumnParallelLinear,
    ReplicatedLinear,
    RowParallelLinear,
)
from mini_vllm.utils import parallel
from mini_vllm.utils.loader import load_model


class _PackedMLP(nn.Module):
    packed_modules_mapping = {"gate_proj": ("gate_up_proj", 0), "up_proj": ("gate_up_proj", 1)}

    def __init__(self):
        super().__init__()
        self.mlp = nn.Module()
        self.mlp.gate_up_proj = MergedColumnParallelLinear(8, [8, 8])


def _write(tmp_path, tensors, name="model.safetensors"):
    save_file(tensors, str(tmp_path / name))
    return str(tmp_path)


def _module(**params):
    model = nn.Module()
    model.packed_modules_mapping = {}
    for name, module in params.items():
        setattr(model, name, module)
    return model


@pytest.fixture(autouse=True)
def _tp1():
    parallel.init_parallel_state(0, 1)
    yield
    parallel.init_parallel_state(0, 1)


def _at(rank, world):
    parallel.init_parallel_state(rank, world)


def test_a_column_shard_from_a_smaller_world_size_is_refused(tmp_path):
    """rank 0 is the silent case: its narrow lands inside the foreign tensor."""
    _at(0, 4)
    model = _module(proj=ColumnParallelLinear(8, 16))
    # tp=2 shards of a 16-row output: 8 rows each, while tp=4 needs 4 per rank.
    shard = torch.arange(8 * 8, dtype=torch.float32).reshape(8, 8)
    with pytest.raises(ValueError) as info:
        load_model(model, _write(tmp_path, {"proj.weight": shard}))
    message = str(info.value)
    assert "proj.weight" in message
    assert "tensor parallel size 2" in message and "tensor parallel size 4" in message
    assert "re-shard the checkpoint for tp=4" in message


def test_a_column_shard_is_refused_on_every_silent_rank(tmp_path):
    for rank in (0, 1):
        _at(rank, 4)
        model = _module(proj=ColumnParallelLinear(8, 16))
        shard = torch.arange(8 * 8, dtype=torch.float32).reshape(8, 8)
        with pytest.raises(ValueError, match=r"sharded for tensor parallel size 2"):
            load_model(model, _write(tmp_path, {"proj.weight": shard}))


def test_a_row_shard_from_a_smaller_world_size_is_refused(tmp_path):
    _at(1, 4)
    model = _module(proj=RowParallelLinear(16, 4))
    # tp=2 shards of a 16-wide input: 8 columns each, while tp=4 needs 4.
    shard = torch.arange(4 * 8, dtype=torch.float32).reshape(4, 8)
    with pytest.raises(ValueError, match=r"tensor parallel size 2.*tensor parallel size 4"):
        load_model(model, _write(tmp_path, {"proj.weight": shard}))


def test_a_shard_equal_to_the_parameter_shape_is_indistinguishable(tmp_path):
    """Documented limit: at tp=world a C=world shard *is* the parameter's shape.

    Nothing in the pair distinguishes "the full parameter, which happens to be
    this small" from "one shard of a larger parameter", so rank 0 loads its own
    correct window -- and every other rank dies inside the narrow with a named
    error, which is loud, not silent.  The guard deliberately does not guess.
    """
    full = torch.arange(16 * 8, dtype=torch.float32).reshape(16, 8)
    shard = full.narrow(0, 0, 4).contiguous()
    _at(0, 4)
    model = _module(proj=ColumnParallelLinear(8, 16))
    load_model(model, _write(tmp_path, {"proj.weight": shard}))
    assert torch.equal(model.proj.weight.detach(), shard)

    _at(1, 4)
    model = _module(proj=ColumnParallelLinear(8, 16))
    with pytest.raises(ValueError, match=r"cannot map it onto the parameter"):
        load_model(model, _write(tmp_path, {"proj.weight": shard}))


def test_an_unsharded_checkpoint_still_loads_at_tp4(tmp_path):
    """tp=1 checkpoint under tp=4 is the normal case: every rank narrows a copy."""
    _at(2, 4)
    model = _module(proj=ColumnParallelLinear(8, 16))
    full = torch.arange(16 * 8, dtype=torch.float32).reshape(16, 8)
    load_model(model, _write(tmp_path, {"proj.weight": full}))
    assert torch.equal(model.proj.weight.detach(), full.narrow(0, 2 * 4, 4))


def test_an_unsharded_row_parallel_checkpoint_still_loads_at_tp4(tmp_path):
    _at(3, 4)
    model = _module(proj=RowParallelLinear(16, 4))
    full = torch.arange(4 * 16, dtype=torch.float32).reshape(4, 16)
    load_model(model, _write(tmp_path, {"proj.weight": full}))
    assert torch.equal(model.proj.weight.detach(), full.narrow(1, 3 * 4, 4))


def test_an_unsharded_packed_checkpoint_still_loads_at_tp4(tmp_path):
    """The trap the guard must not fall into: a packed shard view is smaller than
    its fused parameter, so the span has to be read off the *destination view*,
    never off the fused parameter, or every legal packed load at tp>1 is refused.
    """
    _at(3, 4)
    model = _PackedMLP()
    gate, up = torch.arange(64, dtype=torch.float32).reshape(8, 8), torch.ones(8, 8)
    load_model(model, _write(tmp_path, {"mlp.gate_proj.weight": gate,
                                        "mlp.up_proj.weight": up}))
    w = model.mlp.gate_up_proj.weight.detach()
    assert torch.equal(w[:2], gate.chunk(4, 0)[3])
    assert torch.equal(w[2:], up.chunk(4, 0)[3])


def test_a_replicated_tensor_is_untouched_by_the_span_rule(tmp_path):
    """A tensor with no shard dimension has nothing to cross-check, and must load."""
    _at(2, 4)
    model = _module(proj=ReplicatedLinear(8, 16))
    full = torch.arange(16 * 8, dtype=torch.float32).reshape(16, 8)
    load_model(model, _write(tmp_path, {"proj.weight": full}))
    assert torch.equal(model.proj.weight.detach(), full)


def test_tp1_is_unchanged_by_the_span_rule(tmp_path):
    """At world size 1 the checkpoint is the parameter and must load verbatim."""
    model = _module(proj=ColumnParallelLinear(8, 16))
    full = torch.arange(16 * 8, dtype=torch.float32).reshape(16, 8)
    load_model(model, _write(tmp_path, {"proj.weight": full}))
    assert torch.equal(model.proj.weight.detach(), full)
