"""Pin the panel-dispatch constants of ``_linear`` by value, not by attribute.

MARKER: linear-panel-dispatch-pin-125347

Cycle 125347 found that every existing assertion about the panel path compares
the observed ``torch.bmm`` batch size against the *module attribute* itself
(``tests/test_linear_layout.py`` asserts ``bmm_batches == [linear_mod._BMM_PANELS]``
and ``tests/test_models.py`` does the same with a monkeypatched threshold), so
mutating the constant moves the expectation with it.  Measured: ``_BMM_PANELS``
set to 4 or 16 is still bit-exact on all four 0.6B shapes at rows=1, so no
value comparison can ever kill that mutation -- the whole 281-test suite passes.

Those three integers are the tuned configuration the perf evidence in
``linear.py``'s docstring is keyed to (8 panels for the decode GEMMs, 4 for the
622 MB head, 64M elements as the large-weight threshold).  ``decode_b1`` and
``decode_b8`` are two of the three ``perf_index`` factors and ``prefill_512``'s
LM head rides the same branch, so a silent change of these numbers moves the
measured path while the suite stays green.  These tests therefore assert the
literals, and prove which branch each shape takes.

The upper edge of the guard (``rows <= _BMM_PANELS``, i.e. 9 rows falling
through) was also untested: only rows 1/5/6/7/8 and 512 existed.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers import linear as linear_mod  # noqa: E402

MARKER = "linear-panel-dispatch-pin-125347"
SEED = 125347

# Literal values, deliberately NOT read from linear_mod.
PANELS = 8
PANELS_LARGE = 4
LARGE_WEIGHT_ELEMS = 64_000_000

# A small weight for the large-weight branch: [2048, 8] = 16384 elements, and
# 2048 % PANELS_LARGE == 0, so with the threshold monkeypatched low it takes
# the 4-panel path.  [512, 16] = 8192 elements stays under the patched
# threshold and keeps the 8-panel path.
_BIG_PROXY = (2048, 8)
_SMALL_PROXY = (512, 16)


def _randn(rows: int, cols: int, seed: int) -> torch.Tensor:
    generator = torch.Generator().manual_seed(seed)
    return torch.randn(rows, cols, generator=generator, dtype=torch.float32)


@pytest.fixture
def bmm_batches(monkeypatch):
    """Record the bmm batch size for every panel-branch call in one test."""
    seen: list[int] = []
    real_bmm = torch.bmm

    def spy(a, b):
        seen.append(a.size(0))
        return real_bmm(a, b)

    monkeypatch.setattr(linear_mod.torch, "bmm", spy)
    return seen


def test_dispatch_constants_are_pinned_by_value():
    assert linear_mod._BMM_PANELS == PANELS
    assert linear_mod._BMM_PANELS_LARGE == PANELS_LARGE
    assert linear_mod._LARGE_WEIGHT_ELEMS == LARGE_WEIGHT_ELEMS


def test_decode_shapes_take_the_eight_panel_branch(bmm_batches):
    """rows 1 (batch-1 decode) and 8 (small-batch decode) -> 8 panels, bit-exact."""
    weight = _randn(4096, 1024, SEED)
    for rows in (1, 8):
        x = _randn(rows, 1024, SEED + rows)
        bmm_batches.clear()
        got = linear_mod._linear(x, weight)
        assert bmm_batches == [PANELS], (rows, bmm_batches)
        assert torch.equal(got, F.linear(x, weight))


def test_rows_above_the_guard_fall_through(bmm_batches):
    """9 rows is one past the guard: no bmm, plain F.linear."""
    weight = _randn(4096, 1024, SEED)
    x = _randn(9, 1024, SEED + 9)
    bmm_batches.clear()
    got = linear_mod._linear(x, weight)
    assert bmm_batches == []
    assert got.shape == (9, 4096)
    assert torch.equal(got, F.linear(x, weight))


def test_large_weight_selects_panels_by_rows(monkeypatch, bmm_batches):
    """The LM-head panel width is chosen by the element threshold AND the row count."""
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", 10_000)

    big = _randn(*_BIG_PROXY, SEED)
    # rows == 1 (batch-1 decode, i.e. the LM head) must take the NARROW panels:
    # the large-weight 4-panel choice was tuned on M=2/M=8 only, and at M=1 the
    # same 622 MB is better streamed by 8 narrower panels (204426: 14.42 -> 13.38
    # ms on the real head, 8 vs 4; 203302 in-step: 17.55 -> 13.26 ms).
    x_big = _randn(1, _BIG_PROXY[1], SEED)
    bmm_batches.clear()
    got = linear_mod._linear(x_big, big)
    assert bmm_batches == [PANELS], bmm_batches
    assert torch.equal(got, F.linear(x_big, big))
    assert torch.equal(got, linear_mod._linear(x_big, big))

    # rows > 1 keeps the tuned 4 wide panels (rows=8: 4 panels 21.2 ms vs
    # 8 panels 38.0 ms on the real head in 204426, i.e. the ordering inverts).
    x_big2 = _randn(2, _BIG_PROXY[1], SEED + 2)
    bmm_batches.clear()
    got2 = linear_mod._linear(x_big2, big)
    assert bmm_batches == [PANELS_LARGE], bmm_batches
    assert torch.equal(got2, F.linear(x_big2, big))

    small = _randn(*_SMALL_PROXY, SEED)
    x_small = _randn(1, _SMALL_PROXY[1], SEED)
    bmm_batches.clear()
    got_small = linear_mod._linear(x_small, small)
    assert bmm_batches == [PANELS], bmm_batches
    assert torch.equal(got_small, F.linear(x_small, small))


def test_batch1_is_not_left_on_the_serial_gemv_path(bmm_batches):
    """The lower edge of the guard: rows == 1 must still take the panels."""
    weight = _randn(6144, 1024, SEED)
    x = _randn(1, 1024, SEED)
    bmm_batches.clear()
    linear_mod._linear(x, weight)
    assert bmm_batches == [PANELS]
