"""Layout equivalence of the small-M panel ``torch.bmm`` fast path.

MARKER: linear-layout-pin-111014

`mini_vllm.layers.linear._linear` splits a 2-D activation with 1..8 rows into
`_BMM_PANELS` column panels and runs one `torch.bmm` (4 panels for weights of at
least `_LARGE_WEIGHT_ELEMS`, which is the 622 MB LM head).  The whole 242-test
suite passed through cycle 111014 while that layout was bit-exact only at rows
1,2,3,4,8 - the only pre-existing test of the branch was `M=1, in=8,
assert_close`, so nothing pinned the shapes the gate actually runs.

These tests compare the panel branch against the slow path it replaces
(`F.linear`, which is literally the fall-through at linear.py:84-85) for the
four real 0.6B weight shapes and the LM head.  Every assertion also proves the
intended branch was taken, so a comparison cannot pass by silently falling
through.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers import linear as linear_mod  # noqa: E402

MARKER = "linear-layout-pin-111014"
SEED = 111014

# Real Qwen3-0.6B fp32 weights, as (name, out_features, in_features).
SMALL_SHAPES = (
    ("qkv", 4096, 1024),
    ("gate_up", 6144, 1024),
    ("o_proj", 1024, 2048),
    ("down", 1024, 3072),
)
HEAD_SHAPE = ("head", 151936, 1024)

# 111014 measured this split: bit-exact at 1,2,3,4,8 and one rounding step
# apart at 5,6,7.  We pin the two rows the gate runs - 1 (batch-1 decode and
# the prefill LM head) and 8 (small-batch decode) - with torch.equal, and
# bound the known-inexact middle rows.
EXACT_ROWS = (1, 8)
TOLERANCE_ROWS = (5, 6, 7)

# 1e-3 is greedy-safe: the smallest golden top-1/top-2 margin over 12 cases x 16
# steps is 4.38e-3, so margin/2 = 2.19e-3 > 1e-3 and no golden token can flip;
# measured worst case here is 1.62e-4.
TOLERANCE = 1e-3

# Weights are reused across tests; the four small ones total ~63 MB.  The
# 622 MB head is built in its own test only, so the suite never holds both.
_SMALL_WEIGHTS: dict[tuple[int, int], torch.Tensor] = {}


def _randn(rows: int, cols: int, seed: int) -> torch.Tensor:
    generator = torch.Generator().manual_seed(seed)
    return torch.randn(rows, cols, generator=generator, dtype=torch.float32)


def _small_weight(out_f: int, in_f: int) -> torch.Tensor:
    key = (out_f, in_f)
    if key not in _SMALL_WEIGHTS:
        _SMALL_WEIGHTS[key] = _randn(out_f, in_f, SEED)
    return _SMALL_WEIGHTS[key]


def _slow(x: torch.Tensor, weight: torch.Tensor) -> torch.Tensor:
    """The exact call the fall-through makes for rows > _BMM_PANELS."""
    return F.linear(x, weight, None)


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


@pytest.mark.parametrize("name,out_f,in_f", SMALL_SHAPES, ids=[s[0] for s in SMALL_SHAPES])
def test_small_weights_rows_1_and_8_are_bit_exact(name, out_f, in_f, bmm_batches):
    weight = _small_weight(out_f, in_f)
    # The split is row-class dependent: 8 panels at rows<=2, 32 at rows>=8.
    # Pinning the pair (instead of a self-referential constant) is what catches
    # a wrong count: {1: 32, 8: 32} and {1: 8, 8: 8} both fail here.
    seen = {}
    for rows in EXACT_ROWS:
        x = _randn(rows, in_f, SEED + rows)
        bmm_batches.clear()
        got = linear_mod._linear(x, weight)
        ref = _slow(x, weight)
        seen[rows] = bmm_batches[0]
        assert torch.equal(got, ref), (name, rows, (got - ref).abs().max().item())
        assert got.dtype is torch.float32
    assert seen == {1: linear_mod._BMM_PANELS, 8: linear_mod._BMM_PANELS_WIDE}, (name, seen)


@pytest.mark.parametrize("name,out_f,in_f", SMALL_SHAPES, ids=[s[0] for s in SMALL_SHAPES])
def test_small_weights_rows_5_6_7_stay_within_greedy_safe_bound(name, out_f, in_f, bmm_batches):
    # 111014: rows 5/6/7 take a different reduction order, so only bound them.
    weight = _small_weight(out_f, in_f)
    for rows in TOLERANCE_ROWS:
        x = _randn(rows, in_f, SEED + rows)
        bmm_batches.clear()
        got = linear_mod._linear(x, weight)
        ref = _slow(x, weight)
        assert bmm_batches == [linear_mod._BMM_PANELS], (name, rows, bmm_batches)
        torch.testing.assert_close(got, ref, rtol=0.0, atol=TOLERANCE, msg=f"{name} rows={rows}")


@pytest.mark.parametrize("name,out_f,in_f", SMALL_SHAPES, ids=[s[0] for s in SMALL_SHAPES])
def test_prefill_rows_512_falls_through_unchanged(name, out_f, in_f, bmm_batches):
    weight = _small_weight(out_f, in_f)
    x = _randn(512, in_f, SEED + 512)
    bmm_batches.clear()
    got = linear_mod._linear(x, weight)
    ref = _slow(x, weight)
    assert bmm_batches == [], (name, bmm_batches)
    assert got.shape == (512, out_f)
    assert torch.equal(got, ref), (name, (got - ref).abs().max().item())


def test_head_rows_1_and_8_are_bit_exact(bmm_batches):
    # The head is [151936, 1024] = 622 MB; held once with both outputs live the
    # test process peaks at ~1.2 GB RSS, which is why only the two gated rows run.
    out_f, in_f = HEAD_SHAPE[1], HEAD_SHAPE[2]
    weight = _randn(out_f, in_f, SEED)
    seen = {}
    for rows in EXACT_ROWS:
        x = _randn(rows, in_f, SEED + rows)
        bmm_batches.clear()
        got = linear_mod._linear(x, weight)
        ref = _slow(x, weight)
        seen[rows] = bmm_batches[0]
        assert torch.equal(got, ref), (rows, (got - ref).abs().max().item())
    # Head: the wide split at rows<=2, the historical 4-panel split at rows>=8.
    assert seen == {1: linear_mod._BMM_PANELS_HEAD_SMALL, 8: linear_mod._BMM_PANELS_LARGE}, seen


def test_forced_four_panel_path_on_a_small_weight(monkeypatch, bmm_batches):
    # Force the large-weight branch without materialising a 64M-element tensor:
    # lower the threshold, then use qkv [4096, 1024] = 4.19M elements.
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", 1_000_000)
    out_f, in_f = 4096, 1024
    weight = _randn(out_f, in_f, SEED)
    assert weight.numel() >= linear_mod._LARGE_WEIGHT_ELEMS
    assert weight.size(0) % linear_mod._BMM_PANELS_HEAD_SMALL == 0
    seen = {}
    for rows in EXACT_ROWS:
        x = _randn(rows, in_f, SEED + rows)
        bmm_batches.clear()
        got = linear_mod._linear(x, weight)
        ref = _slow(x, weight)
        seen[rows] = bmm_batches[0]
        assert torch.equal(got, ref), (rows, (got - ref).abs().max().item())
    assert seen == {1: linear_mod._BMM_PANELS_HEAD_SMALL, 8: linear_mod._BMM_PANELS_LARGE}, seen


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
