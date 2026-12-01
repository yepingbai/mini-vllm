"""AsyncLLMEngine.stats() must carry the scheduler's preemption counter.

``LLMEngine.stats()`` forwards ``Scheduler.stats()`` verbatim, whose key set is
waiting / running / num_kvcache_blocks / num_free_kvcache_blocks /
kv_cache_usage / preemptions.  ``AsyncLLMEngine`` caches that dict and used to
copy only five of the six keys, so ``preemptions`` never reached the public
async dict: a served workload that is thrashing the KV pool -- the exact failure
mode ``benchmarks/make_report.py`` renders as 抢占 and tells operators to watch
-- reported no preemptions at all through the only facade the HTTP server uses,
and code written against the synchronous contract got a KeyError instead of a
number.  The sync engine is the ground truth here, so the test asserts key-set
parity against it rather than against a hardcoded list.
"""

import asyncio

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")


def make_engine(tiny_model, **overrides):
    # Same geometry as test_engine_e2e.py::test_real_preemption_matches_greedy:
    # 3 x 8-token prompts against 8 blocks of 4 tokens with max_model_len=16
    # cannot all decode at once, so the scheduler really preempts and re-prefills.
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=16,
        max_num_seqs=3,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=8,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return AsyncLLMEngine(tiny_model, **kwargs)


async def collect(engine, prompt, params):
    return [chunk async for chunk in engine.generate(prompt, params)]


def test_async_stats_reports_preemptions(tiny_model):
    prompts = [
        [3, 4, 5, 6, 7, 8, 9, 10],
        [11, 12, 13, 14, 15, 16, 17, 18],
        [19, 20, 21, 22, 23, 24, 25, 26],
    ]
    engine = make_engine(tiny_model)
    try:
        params = SamplingParams(max_tokens=8, temperature=0.0, ignore_eos=True)

        async def run():
            return await asyncio.gather(*(collect(engine, p, params) for p in prompts))

        outputs = asyncio.run(run())
        stats = engine.stats()
        sync_stats = engine.engine.stats()
        asyncio.run(engine.shutdown())
    finally:
        if not engine._shutdown.is_set():
            asyncio.run(engine.shutdown())

    assert all(len(out) >= 1 for out in outputs)
    assert sync_stats["preemptions"] >= 1, "the workload must really preempt"
    # The documented key set of the synchronous engine must survive the cache.
    # Key-set parity, not a hardcoded list: a future counter added to
    # Scheduler.stats() must not be dropped here again.
    assert set(sync_stats) <= set(stats)
    assert stats["preemptions"] == sync_stats["preemptions"]
