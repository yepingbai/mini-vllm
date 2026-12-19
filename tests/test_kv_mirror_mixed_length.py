"""The decode mirror must never be read on a ragged (mixed-length) batch.

Cycle 130141 root-caused the long-standing ``test_llama_batched_generation_is_
consistent`` "flake": it is not load-dependent.  With three prompts of length
16/6/18 the mirrored decode returned ``[15,0,0,0]`` for the first prompt while
the paged gather returned the HF reference ``[15,21,80,44]``; with
``MINI_VLLM_KV_MIRROR_MB=0`` the same engine was bit-exact.  The dense read is
masked by ``context_lens``, but rows shorter than the longest still hold
another generation's tokens past their own length, and the batched SDPA does
not exclude them.  The fix is a planner guard: ragged batches use the gather.
"""

import torch

from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.engine.sequence import Sequence
from mini_vllm.llm import LLM
from mini_vllm.sampling_params import SamplingParams

H, D, BS, NB = 8, 8, 32, 128
STRIDE, ROWS = 160, 8


def _runner() -> ModelRunner:
    runner = ModelRunner.__new__(ModelRunner)
    runner.block_size = BS
    runner.kv_cache = torch.zeros(2, 2, NB, BS, H, D)
    runner.kv_mirror = torch.zeros(2, 2, ROWS, STRIDE, H, D)
    runner.mirror_stride, runner.mirror_seqs = STRIDE, ROWS
    runner._mirror_plan = None
    runner._mirror_row_of = {}
    runner._mirror_row_seq = [None] * ROWS
    runner._mirror_filled = [0] * ROWS
    runner._mirror_last_use = [0] * ROWS
    runner._mirror_step = 0
    return runner


def _decode_seq(length: int, block_offset: int) -> Sequence:
    seq = Sequence([1] * length)
    seq.block_table = list(range(block_offset, block_offset + (length + BS - 1) // BS))
    return seq


def test_uniform_decode_batch_still_uses_the_mirror():
    """The guard must not disable the fast path it exists to protect."""
    runner = _runner()
    seqs = [_decode_seq(32, i * 1) for i in range(ROWS)]
    runner.plan_kv_mirror(seqs, False)
    assert runner._mirror_plan is not None and len(runner._mirror_plan) == ROWS


def test_ragged_decode_batch_falls_back_to_the_gather():
    runner = _runner()
    seqs = [_decode_seq(32, i) for i in range(ROWS - 1)] + [_decode_seq(31, ROWS - 1)]
    runner.plan_kv_mirror(seqs, False)
    assert runner._mirror_plan is None, "ragged decode fell into the dense mirror read"


def test_prefill_is_not_affected_by_the_ragged_guard():
    """Prefill is per-sequence with its own mask, so it keeps the mirror."""
    runner = _runner()
    seqs = [_decode_seq(32, i) for i in range(ROWS - 1)] + [_decode_seq(31, ROWS - 1)]
    for seq in seqs:
        seq.num_cached_tokens = 0
        seq.num_scheduled_tokens = len(seq)
    runner.plan_kv_mirror(seqs, True)
    assert runner._mirror_plan is not None


def test_mixed_length_batch_is_bit_identical_to_the_gather(tiny_llama, monkeypatch):
    """The measured regression: mirror live vs mirror off, same batch."""
    prompts = [[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18],
               [3, 4, 5, 6, 7, 8],
               [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 21]]
    params = SamplingParams(max_tokens=4, temperature=0.0)

    def run():
        llm = LLM(
            tiny_llama,
            device="cpu",
            dtype="float32",
            max_model_len=128,
            num_kvcache_blocks=64,
            kvcache_block_size=4,
            max_num_batched_tokens=256,
            enforce_eager=True,
        )
        try:
            out = llm.generate(prompts, params, use_tqdm=False)
        finally:
            llm.exit()
        return [r["token_ids"] for r in out]

    monkeypatch.delenv("MINI_VLLM_KV_MIRROR_MB", raising=False)
    with_mirror = run()
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", "0")
    reference = run()
    assert with_mirror == reference
