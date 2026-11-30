"""Pin the merged q/k RMSNorm+RoPE decode path against the split path.

``Qwen3Attention.forward`` normalises and rotates q and k as one ``[T, NH+NKV,
D]`` block when a step carries few tokens, which is only sound if that produces
exactly the same bytes as the two-call split path.  The golden accuracy suite
cannot pin this: it is an end-to-end argmax detector, and the tiny-fixture
model it uses has all-ones q/k norm weights, so a weight-mixup there is
invisible.  These tests compare the two paths directly, with distinct non-ones
norm weights.
"""

import torch
from torch import nn
from torch.utils._python_dispatch import TorchDispatchMode

import mini_vllm.models.qwen3 as qwen3
from mini_vllm.models.qwen3 import Qwen3Attention

HEAD_DIM, NUM_HEADS, NUM_KV_HEADS, HIDDEN = 16, 4, 2, 64


class _Capture(nn.Module):
    """Stand-in for ``Attention``: records q/k/v and returns q as the output."""

    def forward(self, q, k, v):
        self.last = (q, k, v)
        return q


def _attention(use_qk_norm: bool = True) -> Qwen3Attention:
    torch.manual_seed(0)
    module = Qwen3Attention(
        hidden_size=HIDDEN,
        num_heads=NUM_HEADS,
        num_kv_heads=NUM_KV_HEADS,
        head_dim=HEAD_DIM,
        backend="naive",
        use_qk_norm=use_qk_norm,
    )
    with torch.no_grad():
        module.qkv_proj.weight.normal_(0, 0.02)
        module.o_proj.weight.normal_(0, 0.02)
        if use_qk_norm:
            # Distinct, non-ones weights: an all-ones fixture cannot tell a
            # mixed-up q/k norm from a correct one.
            module.q_norm.weight.normal_(1.0, 0.1)
            module.k_norm.weight.normal_(1.0, 0.1)
    module.eval()
    module.attn = _Capture()
    return module


def _run(module: Qwen3Attention, hidden: torch.Tensor, merged: bool):
    """Run one forward with the merged path forced on or off."""
    saved = qwen3._MERGED_QK_NORM_MAX_TOKENS
    qwen3._MERGED_QK_NORM_MAX_TOKENS = 8 if merged else -1
    try:
        with torch.no_grad():
            out = module(torch.arange(hidden.shape[0]), hidden)
    finally:
        qwen3._MERGED_QK_NORM_MAX_TOKENS = saved
    return out, tuple(t.clone() for t in module.attn.last)


def test_merged_decode_path_is_bit_exact():
    """Merged q/k norm+RoPE must equal the split path byte for byte."""
    module = _attention()
    for num_tokens in (1, 2, 8):
        hidden = torch.randn(num_tokens, HIDDEN)
        out_merged, (q_m, k_m, v_m) = _run(module, hidden, merged=True)
        out_split, (q_s, k_s, v_s) = _run(module, hidden, merged=False)
        assert torch.equal(out_merged, out_split), f"output differs at T={num_tokens}"
        assert torch.equal(q_m, q_s), f"q differs at T={num_tokens}"
        assert torch.equal(k_m, k_s), f"k differs at T={num_tokens}"
        assert torch.equal(v_m, v_s), f"v differs at T={num_tokens}"


def test_merged_path_holds_without_qk_norm():
    """The merged path also serves Llama-style models that skip qk-norm."""
    module = _attention(use_qk_norm=False)
    hidden = torch.randn(4, HIDDEN)
    out_merged, (q_m, k_m, _) = _run(module, hidden, merged=True)
    out_split, (q_s, k_s, _) = _run(module, hidden, merged=False)
    assert torch.equal(out_merged, out_split)
    assert torch.equal(q_m, q_s) and torch.equal(k_m, k_s)


class _CountDispatches(TorchDispatchMode):
    def __init__(self):
        self.count = 0

    def __torch_dispatch__(self, func, types, args=(), kwargs=None):
        self.count += 1
        return func(*args, **(kwargs or {}))


def _dispatch_count(module: Qwen3Attention, hidden: torch.Tensor) -> int:
    with torch.no_grad():
        module(torch.arange(hidden.shape[0]), hidden)  # warm the weight cache
        with _CountDispatches() as counter:
            module(torch.arange(hidden.shape[0]), hidden)
    return counter.count


def test_token_ceiling_keeps_prefill_on_the_split_path():
    """Above the ceiling the merged path must not run.

    The merge is a decode-path optimisation: it trades per-step dispatches for
    a strided read that loses on long prefill turns.  Values are identical
    either way, so the guard can only be pinned by dispatch count -- which is
    also the quantity the merge exists to reduce.
    """
    module = _attention()
    decode = torch.randn(8, HIDDEN)
    prefill = torch.randn(16, HIDDEN)
    decode_merged = _dispatch_count(module, decode)
    prefill_guarded = _dispatch_count(module, prefill)

    saved = qwen3._MERGED_QK_NORM_MAX_TOKENS
    try:
        qwen3._MERGED_QK_NORM_MAX_TOKENS = -1
        decode_split = _dispatch_count(module, decode)
        prefill_split = _dispatch_count(module, prefill)
        qwen3._MERGED_QK_NORM_MAX_TOKENS = 16
        prefill_forced = _dispatch_count(module, prefill)
    finally:
        qwen3._MERGED_QK_NORM_MAX_TOKENS = saved

    assert decode_merged < decode_split, "decode turn should merge q/k norm+RoPE"
    assert prefill_guarded == prefill_split, "prefill turn must stay on the split path"
    assert prefill_forced < prefill_split, "sanity: forcing the merge does change the count"


def test_combined_weight_cache_follows_the_parameters():
    """A weight change after the first forward must rebuild the merged weight."""
    module = _attention()
    hidden = torch.randn(1, HIDDEN)
    with torch.no_grad():
        before = module(torch.arange(1), hidden).clone()
        first = module._combined_qk_norm_weight().clone()
    assert torch.equal(first, module._combined_qk_norm_weight()), "cache should hit"
    with torch.no_grad():
        module.q_norm.weight.mul_(1.5)
        after = module(torch.arange(1), hidden)
        rebuilt = module._combined_qk_norm_weight()
    assert not torch.equal(first, rebuilt), "cache must rebuild on weight change"
    assert not torch.equal(before, after), "output must follow the new weight"
