"""Pin the decode panel-plan cache in ``mini_vllm/layers/linear.py``.

The cache is keyed on ``(weight.data_ptr(), bias is None)`` (``linear.py:91``)
and stores ``(weight, plan)`` (``:94``).  Two facts make that key correct, and
neither is enforced anywhere else:

1. **The entry holds the weight.**  Element 0 of the tuple is never read --
   ``:93`` only tests ``entry is None`` and ``:95`` only takes ``entry[1]`` --
   so its sole job is to keep the storage alive.  While the entry lives, the
   ``data_ptr`` cannot be recycled onto another tensor, which is the only
   reason two different weights cannot collide on the same key.  This is an
   undocumented, load-bearing invariant; ``test_entry_pins_the_storage``
   asserts it directly.

2. **Nothing in the plan depends on tensor *values*.**  ``_panel_plan()``
   reads ``bias``, ``dim()``, ``is_contiguous()``, row count and ``numel()``
   only, so ``weight_loader``'s ``copy_`` (which keeps the pointer) legitimately
   reuses the plan.  ``test_copy_keeps_the_key_and_tracks_new_values`` pins
   both halves: the key survives, and the output still tracks the new values.

The key is *not* shape-complete: the same pointer with the same ``in_features``
but fewer ``out_features`` hits the stale entry and returns the old width in
silence (the accepted-token count then looks plausible while the logits are
wrong).  That case is live today, so it is pinned as a strict ``xfail``
(``test_narrowed_weight_is_a_silent_stale_hit``): it must fail now, and it must
turn into an ``XPASS`` -- a suite failure -- the moment a shape-complete key
lands, so the guard cannot be added without updating this file.

No production file is touched by this module; it exists so the cached branch
stops being dead code under test (0 of the 15 test call sites of ``_linear``
pass a cache today).
"""

import gc
import weakref

import pytest
import torch
import torch.nn.functional as F

from mini_vllm.layers.linear import (
    ReplicatedLinear,
    _BMM_PANELS,
    _linear,
    _panel_plan,
)

IN_FEATURES = 8
OUT_FEATURES = 16  # divisible by _BMM_PANELS


def _module(out_features=OUT_FEATURES, in_features=IN_FEATURES):
    torch.manual_seed(0)
    module = ReplicatedLinear(in_features, out_features)
    with torch.no_grad():
        module.weight.copy_(torch.randn(out_features, in_features))
    return module


def test_module_cache_is_populated_and_reused():
    """One decode step fills the per-module cache; the next step reuses it."""
    module = _module()
    x = torch.randn(1, IN_FEATURES)

    out = module(x)
    assert out.shape == (1, OUT_FEATURES)
    key = (module.weight.data_ptr(), True, 1)
    assert list(module._linear_cache) == [key]
    entry = module._linear_cache[key]
    assert entry[0] is module.weight
    plan_object = entry[1]

    out_again = module(x)
    assert module._linear_cache[key][1] is plan_object, "the plan must not be rebuilt per step"
    torch.testing.assert_close(out_again, out)


def test_two_weights_never_share_an_entry():
    """Distinct storages get distinct entries, each holding its own weight."""
    first = _module()
    second = _module()
    assert first.weight.data_ptr() != second.weight.data_ptr()
    x = torch.randn(1, IN_FEATURES)

    first(x)
    second(x)

    assert len(first._linear_cache) == 1 and len(second._linear_cache) == 1
    assert first._linear_cache[(first.weight.data_ptr(), True, 1)][0] is first.weight
    assert second._linear_cache[(second.weight.data_ptr(), True, 1)][0] is second.weight
    torch.testing.assert_close(first(x), F.linear(x, first.weight, None))
    torch.testing.assert_close(second(x), F.linear(x, second.weight, None))


def test_entry_pins_the_storage():
    """The cache entry keeps the weight alive after the module is dropped.

    This is the invariant the whole ``data_ptr`` key rests on: if the entry did
    not hold a strong reference, the allocator could recycle the pointer for a
    different tensor and the next lookup would hit a stale plan.
    """
    module = _module()
    x = torch.randn(1, IN_FEATURES)
    module(x)
    cache = module._linear_cache
    data_ptr = module.weight.data_ptr()
    alive = weakref.ref(module.weight)

    del module
    gc.collect()

    pinned = alive()
    assert pinned is not None, "the cache must hold the weight (linear.py:94 stores it for this reason)"
    assert pinned.data_ptr() == data_ptr
    assert cache[(data_ptr, True, 1)][0] is pinned


def test_copy_keeps_the_key_and_tracks_new_values():
    """``weight_loader``'s ``copy_`` keeps the pointer, so the plan is reused;
    the values are not part of the plan, so the output must track the new ones."""
    module = _module()
    x = torch.randn(2, IN_FEATURES)
    module(x)
    key = (module.weight.data_ptr(), True, 2)
    plan_object = module._linear_cache[key][1]

    new_weight = torch.randn(OUT_FEATURES, IN_FEATURES)
    module.weight_loader(module.weight, new_weight)
    assert module.weight.data_ptr() == key[0], "copy_ must keep the storage, or this test pins nothing"

    out = module(x)
    assert key in module._linear_cache
    assert module._linear_cache[key][1] is plan_object, "values do not enter the plan; a rebuild would be waste"
    torch.testing.assert_close(out, F.linear(x, new_weight, None))


def test_biased_weight_falls_through_but_is_still_cached():
    """A biased weight has no panel plan; the key's second field records why."""
    weight = torch.randn(OUT_FEATURES, IN_FEATURES)
    bias = torch.randn(OUT_FEATURES)
    cache = {}
    x = torch.randn(1, IN_FEATURES)

    out = _linear(x, weight, bias, cache)

    torch.testing.assert_close(out, F.linear(x, weight, bias))
    key = (weight.data_ptr(), False, 1)
    assert key in cache
    assert cache[key][1] is None, "a biased weight must not produce a panel plan"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "live hazard: the key is (data_ptr, bias is None), not shape-complete, so a "
        "narrower view of the same storage returns the old out_features in silence "
        "(1,4096 instead of 1,1024). Fails today by design; when a shape-complete key "
        "lands this becomes XPASS and this file must be updated to assert the fix."
    ),
)
def test_narrowed_weight_is_a_silent_stale_hit():
    wide = torch.randn(_BMM_PANELS * 512, IN_FEATURES)  # (4096, 8) -> panel plan applies
    narrower = wide.narrow(0, 0, _BMM_PANELS * 128)  # (1024, 8), same storage, contiguous
    assert narrower.data_ptr() == wide.data_ptr()
    cache = {}
    x = torch.randn(1, IN_FEATURES)

    wide_out = _linear(x, wide, None, cache)
    assert wide_out.shape == (1, wide.size(0))
    assert len(cache) == 1

    narrow_out = _linear(x, narrower, None, cache)

    # Correct behaviour: the plan must match the tensor actually passed in.
    assert narrow_out.shape == (1, narrower.size(0))
    torch.testing.assert_close(narrow_out, F.linear(x, narrower, None))
