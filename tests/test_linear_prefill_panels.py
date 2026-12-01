"""Pin the prefill panel table in ``_linear`` (rows > _BMM_PANELS).

A 512-row prefill GEMM used to fall through to one ``F.linear``, which reaches
only ~51% of this host's AVX2 fp32 peak.  The fix reuses the decode panel split
(pure view + ``torch.bmm``, no copy) but the best panel count is shape-dependent,
so it is a table keyed on ``(out_features, in_features)``.  These tests pin both
halves of that contract: the measured shapes are bit-identical to ``F.linear``,
and an unmeasured shape keeps the old path.
"""

import torch
import torch.nn.functional as F
import pytest

from mini_vllm.layers import linear as linear_mod

SEED = 20261201
PREFILL_ROWS = 512


def _randn(*shape, seed):
    generator = torch.Generator().manual_seed(seed)
    return torch.randn(*shape, generator=generator)


@pytest.fixture
def bmm_batches(monkeypatch):
    """Record the batch size of every ``torch.bmm`` call."""
    batches = []
    real_bmm = torch.bmm

    def spy(a, b, *args, **kwargs):
        batches.append(a.size(0))
        return real_bmm(a, b, *args, **kwargs)

    monkeypatch.setattr(linear_mod.torch, "bmm", spy)
    return batches


def test_table_is_the_measured_one():
    """The literal table, so a silent edit has to change a test too."""
    assert linear_mod._PREFILL_MIN_ROWS == 12
    assert linear_mod._PREFILL_PANELS == {
        (4096, 1024): 16,
        (1024, 2048): 4,
        (1024, 3072): 4,
        (6144, 1024): 32,
    }


@pytest.mark.parametrize("shape", sorted(linear_mod._PREFILL_PANELS))
@pytest.mark.parametrize("rows", [12, 16, 512])
def test_measured_shapes_are_bit_identical(shape, rows, bmm_batches):
    out_features, in_features = shape
    panels = linear_mod._PREFILL_PANELS[shape]
    weight = _randn(out_features, in_features, seed=SEED + out_features)
    x = _randn(rows, in_features, seed=SEED + rows + in_features)
    bmm_batches.clear()

    got = linear_mod._linear(x, weight)

    assert bmm_batches == [panels], (shape, rows, bmm_batches)
    assert got.shape == (rows, out_features)
    assert torch.equal(got, F.linear(x, weight)), (shape, rows)


@pytest.mark.parametrize("rows", [9, 10, 11])
def test_rows_below_the_panel_threshold_keep_the_plain_path(rows, bmm_batches):
    """M=9..11 is where ``bmm`` rounds differently, so it stays on ``F.linear``."""
    weight = _randn(4096, 1024, seed=SEED)
    x = _randn(rows, 1024, seed=SEED + rows)
    bmm_batches.clear()

    got = linear_mod._linear(x, weight)

    assert bmm_batches == []
    assert torch.equal(got, F.linear(x, weight))


def test_unlisted_shape_keeps_the_plain_path(bmm_batches):
    weight = _randn(4096, 2048, seed=SEED)
    x = _randn(PREFILL_ROWS, 2048, seed=SEED + 1)
    bmm_batches.clear()

    got = linear_mod._linear(x, weight)

    assert bmm_batches == []
    assert torch.equal(got, F.linear(x, weight))


def test_biased_weight_keeps_the_plain_path(bmm_batches):
    """``qkv_bias=True`` configs must not enter the panel branch."""
    weight = _randn(4096, 1024, seed=SEED)
    bias = _randn(4096, seed=SEED + 2)
    x = _randn(PREFILL_ROWS, 1024, seed=SEED + 3)
    bmm_batches.clear()

    got = linear_mod._linear(x, weight, bias)

    assert bmm_batches == []
    assert torch.equal(got, F.linear(x, weight, bias))


def test_decode_path_is_unchanged(bmm_batches):
    """rows <= 8 keeps 8 panels (4 for the large LM head), not the table."""
    weight = _randn(4096, 1024, seed=SEED)
    for rows in (1, 8):
        x = _randn(rows, 1024, seed=SEED + rows)
        bmm_batches.clear()
        got = linear_mod._linear(x, weight)
        assert bmm_batches == [linear_mod._BMM_PANELS]
        assert torch.equal(got, F.linear(x, weight))

    head = _randn(151936, 1024, seed=SEED + 4)
    x = _randn(1, 1024, seed=SEED + 5)
    bmm_batches.clear()
    got = linear_mod._linear(x, head)
    assert bmm_batches == [linear_mod._BMM_PANELS_LARGE]
    assert torch.equal(got, F.linear(x, head))
