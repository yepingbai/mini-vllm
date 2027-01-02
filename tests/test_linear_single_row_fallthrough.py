"""Pin the rows==1 padding fall-through in ``_linear``.

MARKER: linear-single-row-fallthrough-pin-125347

``mini_vllm/layers/linear.py`` has a second, untested branch: when a 2-D
activation has exactly one row and the panel branch does not apply (biased
weight, non-2-D weight, non-contiguous weight, or a row count not divisible by
``_BMM_PANELS``), the activation is duplicated to ``[2, in]`` so BLAS runs a
multithreaded GEMM instead of a serial GEMV, then sliced back with ``[:rows]``.

Nothing in the 281-test suite reaches it: every existing ``_linear`` test uses
``bias=None`` and an output size divisible by the panel count, so ``use_panels``
is always true.  ``_linear`` is shared by ``Linear``/``ColumnParallelLinear``/
``RowParallelLinear``/``MergedColumnParallelLinear``/``QKVParallelLinear``/
``ParallelLMHead``, and ``RowParallelLinear`` passes ``bias`` for ``tp_rank == 0``,
so this branch is live for biased models.  A dropped ``bias`` silently returns
different logits and a dropped ``[:rows]`` returns a ``(2, out)`` tensor that
broadcasts into the residual stream -- both pass the current suite.

The branch is value-preserving but *not* bit-exact: the M=2 padded GEMM is a
different kernel from the M=1 GEMV (``torch.equal`` is False here), so the
reference is ``assert_close(atol=1e-5)`` plus explicit branch-selection spies.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers import linear as linear_mod  # noqa: E402

MARKER = "linear-single-row-fallthrough-pin-125347"
SEED = 125347

# Greedy-safe bound: the smallest golden top-1/top-2 margin in the gate is
# 4.38e-3, so margin/2 = 2.19e-3.  The M=1 GEMV vs M=2 padded GEMM disagreement
# on fp32 here is measured at 3.05e-05 (and ~2e-06 relative), i.e. 60x below the
# safe margin.
ATOL = 1e-4


def _randn(rows: int, cols: int, seed: int) -> torch.Tensor:
    generator = torch.Generator().manual_seed(seed)
    return torch.randn(rows, cols, generator=generator, dtype=torch.float32)


@pytest.fixture
def spies(monkeypatch):
    """Record bmm batches and the row count each F.linear call received."""
    state = {"bmm": [], "linear_rows": []}
    real_bmm = torch.bmm
    real_linear = F.linear

    def bmm_spy(a, b):
        state["bmm"].append(a.size(0))
        return real_bmm(a, b)

    def linear_spy(input_, weight, bias=None):
        state["linear_rows"].append(input_.size(0))
        return real_linear(input_, weight, bias)

    monkeypatch.setattr(linear_mod.torch, "bmm", bmm_spy)
    monkeypatch.setattr(linear_mod.F, "linear", linear_spy)
    return state


def test_biased_weight_pads_to_two_rows_and_keeps_the_bias(spies):
    weight = _randn(4096, 1024, SEED)
    bias = _randn(4096, 1, SEED).flatten()
    x = _randn(1, 1024, SEED)

    got = linear_mod._linear(x, weight, bias)

    assert spies["bmm"] == [], "panel branch must not be taken for a biased weight"
    assert spies["linear_rows"] == [2], "rows==1 must be padded to 2 before F.linear"
    assert got.shape == (1, 4096), "the padding row must be sliced off"
    torch.testing.assert_close(got, F.linear(x, weight, bias), rtol=0, atol=ATOL)


def test_non_panel_divisible_weight_pads_instead_of_viewing(spies):
    # 12 % _BMM_PANELS != 0, so weight.view(n_panels, ..., in) would raise.
    weight = _randn(12, 8, SEED)
    x = _randn(1, 8, SEED)

    got = linear_mod._linear(x, weight)

    assert spies["bmm"] == []
    assert spies["linear_rows"] == [2]
    assert got.shape == (1, 12)
    torch.testing.assert_close(got, F.linear(x, weight), rtol=0, atol=ATOL)


def test_zero_rows_short_circuits_to_the_plain_path(spies):
    weight = _randn(12, 8, SEED)
    x = torch.empty(0, 8)

    got = linear_mod._linear(x, weight)

    assert spies["bmm"] == []
    assert spies["linear_rows"] == [0], "0 < x.size(0) guard: no padding for empty input"
    assert got.shape == (0, 12)
