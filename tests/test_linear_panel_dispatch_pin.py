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


def test_large_weight_threshold_selects_four_panels(monkeypatch, bmm_batches):
    """The LM-head branch is chosen by an element threshold, not a row count."""
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", 10_000)

    big = _randn(*_BIG_PROXY, SEED)
    x_big = _randn(1, _BIG_PROXY[1], SEED)
    bmm_batches.clear()
    got = linear_mod._linear(x_big, big)
    assert bmm_batches == [PANELS_LARGE], bmm_batches
    assert torch.equal(got, F.linear(x_big, big))

    small = _randn(*_SMALL_PROXY, SEED)
    x_small = _randn(1, _SMALL_PROXY[1], SEED)
    bmm_batches.clear()
    got_small = linear_mod._linear(x_small, small)
    assert bmm_batches == [PANELS], bmm_batches
    assert torch.equal(got_small, F.linear(x_small, small))

    # Cycle 203613: the threshold is a *closed* bound (``numel >= _LARGE_WEIGHT_ELEMS``),
    # and every test in the suite -- the three above included -- sits strictly on one
    # side of it (10_000 vs 4_194_304 / 16_384 / 8_192 elsewhere), so no assertion ever
    # builds the equality point.  Flipping ``>=`` to ``>`` therefore moves the
    # LM-head-class path from 4 panels to 8: the values stay bit-exact (both layouts are
    # K-ordered dot products, as the sibling assertions show) but ``decode_b1`` and
    # ``decode_b8`` are scored on that path, so the measured cost changes while the whole
    # suite stays green.  Pin the edge on the existing 2 KB proxies instead of
    # materialising the 256 MB tensor the real threshold describes.
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", big.numel())
    assert big.numel() == linear_mod._LARGE_WEIGHT_ELEMS
    bmm_batches.clear()
    got_equal = linear_mod._linear(x_big, big)
    assert bmm_batches == [PANELS_LARGE], bmm_batches
    assert torch.equal(got_equal, F.linear(x_big, big))

    # One element under the threshold must NOT take the wide plan, so the edge is a
    # bound rather than a smuggled ``<=``/``<``: the same proxy at 8193 gets 8 panels.
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", small.numel() + 1)
    assert small.numel() < linear_mod._LARGE_WEIGHT_ELEMS
    bmm_batches.clear()
    got_under = linear_mod._linear(x_small, small)
    assert bmm_batches == [PANELS], bmm_batches
    assert torch.equal(got_under, F.linear(x_small, small))


def test_batch1_is_not_left_on_the_serial_gemv_path(bmm_batches):
    """The lower edge of the guard: rows == 1 must still take the panels."""
    weight = _randn(6144, 1024, SEED)
    x = _randn(1, 1024, SEED)
    bmm_batches.clear()
    linear_mod._linear(x, weight)
    assert bmm_batches == [PANELS]
