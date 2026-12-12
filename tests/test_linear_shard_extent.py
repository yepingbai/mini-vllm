"""A checkpoint shard *longer* than the axis it fills must be refused, not clipped.

MARKER: linear-shard-extent-pin-103610

`ColumnParallelLinear.weight_loader` and `RowParallelLinear.weight_loader` pick
their slice with `loaded_weight.narrow(tp_dim, start, shard_size)`.  `narrow`
clamps an out-of-range *start*, and only raises when the requested window runs
past the end — so a source tensor that is **too long** on the sharded axis is
accepted and silently truncated to its first `shard_size` rows/columns.  The
load succeeds, the model keeps weights from the wrong slice, and every existing
test passes: the shapes agree after narrowing, and `loader.py` only inspects the
`(dst, src)` pair once the loader has already narrowed both sides.

The three cases below were measured loading without an error before cycle
103610 (ColumnParallel weight `[8,8] -> [4,8]` keeps rows 0-3, ColumnParallel
bias `[8] -> [4]`, RowParallel weight `[4,16] -> [4,8]` keeps cols 0-7).  The
shorter direction already raised (`narrow` out of range) — this file pins the
upper bound, and pins that a legal load stays bit-exact so the guard cannot be
"fixed" by refusing everything.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers.linear import ColumnParallelLinear, RowParallelLinear  # noqa: E402

MARKER = "linear-shard-extent-pin-103610"
SEED = 103610


def _tensor(*shape: int) -> torch.Tensor:
    generator = torch.Generator().manual_seed(SEED)
    return torch.randn(*shape, generator=generator)


def _refused(layer, param, loaded: torch.Tensor) -> str:
    with pytest.raises(ValueError) as excinfo:
        layer.weight_loader(param, loaded)
    message = str(excinfo.value)
    # the message has to name both extents, otherwise the reader cannot tell a
    # truncated shard from a mis-shaped checkpoint
    assert "checkpoint" in message and "refusing" in message, message
    return message


def test_column_parallel_weight_longer_than_the_full_axis_is_refused():
    layer = ColumnParallelLinear(8, 4)  # tp=1 -> weight [4, 8], full axis 4
    assert tuple(layer.weight.shape) == (4, 8), layer.weight.shape
    message = _refused(layer, layer.weight, _tensor(8, 8))
    assert "8 " in message and " 4" in message, message
    # the parameter is untouched: no partial copy happened before the refusal
    assert tuple(layer.weight.shape) == (4, 8)


def test_column_parallel_bias_longer_than_the_full_axis_is_refused():
    layer = ColumnParallelLinear(8, 4, bias=True)  # tp=1 -> bias [4]
    assert tuple(layer.bias.shape) == (4,), layer.bias.shape
    message = _refused(layer, layer.bias, _tensor(8))
    assert "8 " in message and " 4" in message, message


def test_row_parallel_weight_longer_than_the_full_axis_is_refused():
    layer = RowParallelLinear(8, 4)  # tp=1 -> weight [4, 8], full axis 8
    assert tuple(layer.weight.shape) == (4, 8), layer.weight.shape
    message = _refused(layer, layer.weight, _tensor(4, 16))
    assert "16" in message and "8" in message, message


def test_shorter_source_already_raised_and_still_does():
    """The lower bound is not new — it is what made the upper bound look covered."""
    layer = ColumnParallelLinear(8, 4)
    with pytest.raises((ValueError, RuntimeError)):
        layer.weight_loader(layer.weight, _tensor(2, 8))


def test_legal_loads_stay_bit_exact():
    column = ColumnParallelLinear(8, 4)
    column_src = _tensor(4, 8)
    column.weight_loader(column.weight, column_src)
    assert torch.equal(column.weight.data, column_src)

    row = RowParallelLinear(8, 4)
    row_src = _tensor(4, 8)
    row.weight_loader(row.weight, row_src)
    assert torch.equal(row.weight.data, row_src)

    biased = ColumnParallelLinear(8, 4, bias=True)
    weight_src, bias_src = _tensor(4, 8), _tensor(4)
    biased.weight_loader(biased.weight, weight_src)
    biased.weight_loader(biased.bias, bias_src)
    assert torch.equal(biased.weight.data, weight_src)
    assert torch.equal(biased.bias.data, bias_src)


def test_row_parallel_bias_is_replicated_not_sharded():
    """1-D bias takes the early return: it is copied whole and must not be refused."""
    layer = RowParallelLinear(8, 4, bias=True)
    bias_src = _tensor(4)
    layer.weight_loader(layer.bias, bias_src)
    assert torch.equal(layer.bias.data, bias_src)
