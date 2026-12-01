import pytest
import torch
from transformers import AutoModelForCausalLM

from mini_vllm import LLM, SamplingParams


def build_llm(tiny_model, **overrides):
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return LLM(tiny_model, **kwargs)


def generate(llm, prompt_ids, params):
    """Single-prompt helper around the batched ``LLM.generate``."""
    return llm.generate([prompt_ids], params, use_tqdm=False)[0]


def hf_greedy(tiny_model, token_ids, max_tokens):
    model = AutoModelForCausalLM.from_pretrained(tiny_model, torch_dtype=torch.float32).eval()
    ids = torch.tensor([token_ids])
    generated = []
    with torch.no_grad():
        for _ in range(max_tokens):
            out = model(ids)
            next_id = int(out.logits[0, -1].argmax())
            generated.append(next_id)
            ids = torch.cat([ids, torch.tensor([[next_id]])], dim=1)
    return generated


def test_greedy_generation_matches_transformers(tiny_model, prompt_ids):
    llm = build_llm(tiny_model)
    try:
        result = generate(llm, prompt_ids, SamplingParams(max_tokens=8, temperature=0.0))
    finally:
        llm.exit()

    expected = hf_greedy(tiny_model, prompt_ids, 8)
    assert result["token_ids"] == expected
    assert result["finish_reason"] in ("length", "stop")


def test_greedy_text_decodes_expected_tokens(tiny_model, prompt_ids, tokenizer):
    llm = build_llm(tiny_model)
    try:
        result = generate(llm, prompt_ids, SamplingParams(max_tokens=4, temperature=0.0))
    finally:
        llm.exit()

    assert result["text"] == tokenizer.decode(result["token_ids"], skip_special_tokens=True)
    assert result["prompt_token_ids"] == prompt_ids


def test_batched_requests_match_individual_runs(tiny_model, prompt_ids):
    prompts = [prompt_ids, prompt_ids[:5], prompt_ids + [20, 21, 22]]

    llm = build_llm(tiny_model, max_num_batched_tokens=256)
    try:
        batched = llm.generate(prompts, SamplingParams(max_tokens=4, temperature=0.0), use_tqdm=False)
    finally:
        llm.exit()

    expected = [hf_greedy(tiny_model, ids, 4) for ids in prompts]
    assert [r["token_ids"] for r in batched] == expected


def test_shared_prefix_gets_identical_continuation(tiny_model, prompt_ids):
    # The second prompt is a strict prefix of the first, so prefix caching will
    # share blocks; both must still produce the same continuation.
    llm = build_llm(tiny_model)
    try:
        long_run = generate(llm, prompt_ids, SamplingParams(max_tokens=6, temperature=0.0))
        short_run = generate(llm, prompt_ids[:8], SamplingParams(max_tokens=6, temperature=0.0))
        again = generate(llm, prompt_ids, SamplingParams(max_tokens=6, temperature=0.0))
    finally:
        llm.exit()

    assert long_run["token_ids"] == again["token_ids"]
    assert short_run["token_ids"] == hf_greedy(tiny_model, prompt_ids[:8], 6)


def test_prefix_cache_fills_and_reuses(tiny_model, prompt_ids):
    llm = build_llm(tiny_model, enable_prefix_caching=True)
    try:
        first = generate(llm, prompt_ids, SamplingParams(max_tokens=2, temperature=0.0))
        hashes = len(llm.scheduler.block_manager.hash_to_block_id)
        second = generate(llm, prompt_ids, SamplingParams(max_tokens=2, temperature=0.0))
    finally:
        llm.exit()

    assert hashes > 0
    assert first["token_ids"] == second["token_ids"]
    # All blocks are released after both requests finish.
    stats = llm.stats()
    assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"]


def test_chunked_prefill_matches_unchunked(tiny_model, prompt_ids):
    big = prompt_ids + [21, 22, 23, 24, 25, 26]
    reference = build_llm(tiny_model, max_num_batched_tokens=256)
    try:
        expected = generate(reference, big, SamplingParams(max_tokens=4, temperature=0.0))
    finally:
        reference.exit()

    # A 5-token budget forces the 18-token prompt through several chunks.
    chunked = build_llm(tiny_model, max_num_batched_tokens=5)
    try:
        result = generate(chunked, big, SamplingParams(max_tokens=4, temperature=0.0))
    finally:
        chunked.exit()

    assert result["token_ids"] == expected["token_ids"]
    assert result["text"] == expected["text"]


def test_stop_string_terminates_generation(tiny_model, prompt_ids):
    llm = build_llm(tiny_model)
    try:
        greedy = generate(llm, prompt_ids, SamplingParams(max_tokens=8, temperature=0.0))
    finally:
        llm.exit()

    # Pick a stop string that the greedy continuation actually contains.
    stop = greedy["text"][:4]
    llm = build_llm(tiny_model)
    try:
        result = generate(llm, prompt_ids, SamplingParams(max_tokens=8, temperature=0.0, stop=[stop]))
    finally:
        llm.exit()

    assert result["finish_reason"] == "stop"
    assert stop not in result["text"]
    assert result["token_ids"] != greedy["token_ids"]


def test_max_tokens_is_respected(tiny_model, prompt_ids):
    llm = build_llm(tiny_model)
    try:
        result = generate(llm, prompt_ids, SamplingParams(max_tokens=3, temperature=0.0))
    finally:
        llm.exit()

    assert len(result["token_ids"]) == 3
    assert result["finish_reason"] == "length"


def test_ignore_eos_generates_full_length(tiny_model):
    llm = build_llm(tiny_model)
    try:
        result = generate(llm, [3, 4, 5], SamplingParams(max_tokens=5, temperature=0.0, ignore_eos=True))
    finally:
        llm.exit()
    assert len(result["token_ids"]) == 5


def test_temperature_sampling_is_deterministic_with_seed(tiny_model, prompt_ids):
    outputs = []
    for _ in range(2):
        llm = build_llm(tiny_model, seed=1234)
        try:
            outputs.append(generate(llm, prompt_ids, SamplingParams(max_tokens=5, temperature=0.9, top_k=20))["token_ids"])
        finally:
            llm.exit()
    assert outputs[0] == outputs[1]


def test_abort_request_stops_generation(tiny_model, prompt_ids):
    llm = build_llm(tiny_model)
    try:
        seq = llm.add_request(prompt_ids, SamplingParams(max_tokens=64, temperature=0.0))
        llm.step()
        assert not llm.is_finished()
        llm.abort_request(seq.seq_id)
        assert llm.scheduler.is_finished()
        assert llm.stats()["num_free_kvcache_blocks"] == llm.stats()["num_kvcache_blocks"]
    finally:
        llm.exit()


def test_kv_cache_too_small_is_rejected_at_startup(tiny_model):
    # A pool that cannot hold one max_model_len sequence can never serve a
    # request: the scheduler would preempt its only sequence and deadlock.  It is
    # rejected from the configuration, before any weights are loaded.
    with pytest.raises(ValueError, match="cannot hold a single sequence"):
        LLM(
            tiny_model,
            device="cpu",
            dtype="float32",
            max_model_len=128,
            kvcache_block_size=4,
            num_kvcache_blocks=2,
        )


def test_over_long_prompt_is_rejected_by_the_engine(tiny_model):
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.add_request(list(range(128)))
        # The rejection happens before the sequence is queued.
        assert llm.scheduler.is_finished()
        # One token shorter still leaves room to generate.
        seq = llm.add_request(list(range(127)))
        assert seq.num_tokens == 127
        llm.abort_request(seq.seq_id)
        assert llm.scheduler.is_finished()
    finally:
        llm.exit()


def test_kv_cache_floor_is_exactly_ceil_max_model_len_over_block_size(tiny_model):
    from mini_vllm.config import Config

    # 128 tokens at 4-token blocks: 31 blocks is one short, 32 is the floor.
    with pytest.raises(ValueError, match="needs at least 32 blocks"):
        Config(tiny_model, max_model_len=128, kvcache_block_size=4, num_kvcache_blocks=31)
    accepted = Config(tiny_model, max_model_len=128, kvcache_block_size=4, num_kvcache_blocks=32)
    assert accepted.num_kvcache_blocks == 32
    # A non-divisible max_model_len still needs a whole trailing block.
    with pytest.raises(ValueError, match="needs at least 33 blocks"):
        Config(tiny_model, max_model_len=129, kvcache_block_size=4, num_kvcache_blocks=32)
    # The auto-size sentinels are exempt: the floor is checked after sizing.
    for sentinel in (-1, 0):
        auto = Config(tiny_model, max_model_len=128, kvcache_block_size=4, num_kvcache_blocks=sentinel)
        assert auto.num_kvcache_blocks == sentinel


def _bare_model_runner(num_kvcache_blocks, max_num_seqs=1):
    """A ModelRunner with just the attributes allocate_kv_cache() reads."""
    from types import SimpleNamespace

    from mini_vllm.engine.model_runner import ModelRunner

    runner = ModelRunner.__new__(ModelRunner)
    runner.world_size = 1
    runner.device = "cpu"
    runner.block_size = 32
    runner.config = SimpleNamespace(
        num_kvcache_blocks=num_kvcache_blocks,
        max_model_len=2048,
        dtype=torch.float32,
        gpu_memory_utilization=0.9,
        max_num_seqs=max_num_seqs,
    )
    runner.hf_config = SimpleNamespace(
        num_hidden_layers=1, num_key_value_heads=1, num_attention_heads=1, hidden_size=32
    )
    return runner


def test_zero_max_num_seqs_is_rejected(tiny_model):
    from mini_vllm.config import Config

    # Otherwise the scheduler reports the unusable pool as a KV shortage.
    with pytest.raises(ValueError, match="max_num_seqs must be positive"):
        Config(tiny_model, max_num_seqs=0)


def test_model_runner_rejects_an_illegal_explicit_pool():
    # Config already rejects this; the re-check guards a Config built elsewhere.
    runner = _bare_model_runner(num_kvcache_blocks=4)
    # Never clamps upwards and never allocates a partial cache.
    with pytest.raises(RuntimeError, match="needs at least 64 blocks"):
        runner.allocate_kv_cache()


def test_model_runner_rejects_a_pool_that_auto_sizes_below_the_floor(monkeypatch):
    import mini_vllm.engine.model_runner as model_runner

    # The auto-size path is the only production route into the re-check: nudge
    # the memory budget down until it can only afford 2 of the 64 required blocks.
    runner = _bare_model_runner(num_kvcache_blocks=-1)
    block_bytes = runner._kv_block_bytes()
    monkeypatch.setattr(model_runner, "available_memory_bytes", lambda: 4 * block_bytes)
    with pytest.raises(RuntimeError, match="needs at least 64 blocks"):
        runner.allocate_kv_cache()


def test_cpu_auto_size_honours_gpu_memory_utilization(monkeypatch):
    import mini_vllm.engine.model_runner as model_runner

    # CPU auto-size used to hardcode 0.5 * available and ignore the knob, so
    # `--gpu-memory-utilization 0.05` reserved the same pool as 0.9 (10x over).
    runner = _bare_model_runner(num_kvcache_blocks=-1, max_num_seqs=32)
    from types import SimpleNamespace

    runner.model = SimpleNamespace(modules=lambda: [])
    runner.enforce_eager = False  # skip the dense mirror; not under test here
    block_bytes = runner._kv_block_bytes()
    # 0.05 -> 100 blocks, 0.5 -> 1000 blocks; worst case (2048) never binds.
    available = 2000 * block_bytes
    monkeypatch.setattr(model_runner, "available_memory_bytes", lambda: available)

    for util, expected in ((0.05, 100), (0.2, 400), (0.5, 1000), (0.9, 1000), (1.0, 1000)):
        runner.config.num_kvcache_blocks = -1
        runner.config.gpu_memory_utilization = util
        runner.allocate_kv_cache()
        blocks = runner.config.num_kvcache_blocks
        assert blocks == expected, f"util={util} reserved {blocks} blocks, want {expected}"
        # The budget must stay inside the requested fraction of available memory.
        assert blocks * block_bytes <= util * available

    # The shipped default (0.9) must resolve to exactly the pre-change pool.
    runner.config.num_kvcache_blocks = -1
    runner.config.gpu_memory_utilization = 0.9
    runner.allocate_kv_cache()
    assert runner.config.num_kvcache_blocks == int(available * 0.5) // block_bytes


def test_repetition_penalty_changes_greedy_output(tiny_model, prompt_ids):
    plain = build_llm(tiny_model)
    try:
        baseline = generate(plain, prompt_ids, SamplingParams(max_tokens=8, temperature=0.0))
    finally:
        plain.exit()

    penalized = build_llm(tiny_model)
    try:
        result = generate(
            penalized, prompt_ids, SamplingParams(max_tokens=8, temperature=0.0, repetition_penalty=2.0)
        )
    finally:
        penalized.exit()

    assert result["token_ids"] != baseline["token_ids"]
    assert len(result["token_ids"]) == 8


def test_repetition_penalty_mixed_batch(tiny_model, prompt_ids):
    llm = build_llm(tiny_model, max_num_batched_tokens=256)
    try:
        results = llm.generate(
            [prompt_ids, prompt_ids[:6]],
            [
                SamplingParams(max_tokens=4, temperature=0.0, repetition_penalty=1.5),
                SamplingParams(max_tokens=4, temperature=0.0),
            ],
            use_tqdm=False,
        )
    finally:
        llm.exit()

    assert len(results) == 2
    assert all(len(r["token_ids"]) == 4 for r in results)


def test_real_preemption_matches_greedy(tiny_model):
    # 3 x 8-token prompts against 8 blocks of 4 tokens with max_model_len=16: the
    # pool cannot hold all three decoding sequences, so the scheduler really
    # preempts one and later re-prefills it with its completion tokens already
    # attached.  This is the only path where prepare_prefill()'s window
    # (num_cached_tokens + num_scheduled_tokens) reaches past num_prompt_tokens;
    # the scheduler's own preemption tests use fake ids and never run the model.
    prompts = [
        [3, 4, 5, 6, 7, 8, 9, 10],
        [11, 12, 13, 14, 15, 16, 17, 18],
        [19, 20, 21, 22, 23, 24, 25, 26],
    ]
    llm = build_llm(tiny_model, max_model_len=16, max_num_seqs=3, num_kvcache_blocks=8)
    try:
        results = llm.generate(
            prompts, SamplingParams(max_tokens=8, temperature=0.0, ignore_eos=True), use_tqdm=False
        )
        stats = llm.stats()
    finally:
        llm.exit()

    assert stats["preemptions"] >= 1
    expected = [hf_greedy(tiny_model, ids, 8) for ids in prompts]
    assert [r["token_ids"] for r in results] == expected
    assert [r["finish_reason"] for r in results] == ["length"] * 3


def test_gpu_memory_utilization_must_be_a_fraction(tiny_model):
    from mini_vllm.config import Config

    # It multiplies the whole KV budget and had no check at all: 0 reserved
    # nothing, -0.5 reserved a negative budget, 1.5 promised more memory than
    # exists and NaN poisoned every comparison downstream.
    for bad in (0, 0.0, -0.5, 1.5, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="gpu_memory_utilization must be in"):
            Config(tiny_model, max_model_len=128, kvcache_block_size=4, num_kvcache_blocks=32,
                   gpu_memory_utilization=bad)
    # The whole legal range stays legal, endpoints included.
    for good in (1.0, 0.9, 0.01):
        config = Config(tiny_model, max_model_len=128, kvcache_block_size=4,
                        num_kvcache_blocks=32, gpu_memory_utilization=good)
        assert config.gpu_memory_utilization == good


def test_num_kvcache_blocks_below_the_auto_sentinel_is_rejected(tiny_model):
    from mini_vllm.config import Config

    # -1 sizes from memory and 0 sizes exactly from max_model_len; -2 is neither
    # and used to reach the allocator as a negative count.
    with pytest.raises(ValueError, match="num_kvcache_blocks must be -1 or >= 0"):
        Config(tiny_model, max_model_len=128, kvcache_block_size=4, num_kvcache_blocks=-2)
    for sentinel in (-1, 0):
        auto = Config(tiny_model, max_model_len=128, kvcache_block_size=4, num_kvcache_blocks=sentinel)
        assert auto.num_kvcache_blocks == sentinel


def test_zero_blocks_sizes_the_pool_exactly_from_max_model_len(monkeypatch):
    """``0`` must be a fixed pool, not a second ``-1``.

    Documented at config.py:88-89 ("0 means size the pool exactly from
    max_model_len").  The allocator branched on ``<= 0``, so 0 fell into the
    auto-size path and the pool tracked MemAvailable: on the real 0.6B,
    183 blocks / 10248 MiB at 20.5 GiB free and 625 / 17500 MiB at 35.0 GiB,
    against a documented 160 blocks / 8960 MiB.
    """
    import mini_vllm.engine.model_runner as model_runner
    from types import SimpleNamespace

    runner = _bare_model_runner(num_kvcache_blocks=0)
    runner.model = SimpleNamespace(modules=lambda: [])
    runner.enforce_eager = False  # skip the dense mirror; not under test here
    block_bytes = runner._kv_block_bytes()
    min_blocks = (runner.config.max_model_len + runner.block_size - 1) // runner.block_size

    # Free memory must not move a 0-pool: 100 blocks offered, 1e6 blocks offered.
    for available in (100 * block_bytes, 10**6 * block_bytes):
        monkeypatch.setattr(model_runner, "available_memory_bytes", lambda a=available: a)
        runner.config.num_kvcache_blocks = 0
        runner.allocate_kv_cache()
        assert runner.config.num_kvcache_blocks == min_blocks

    # ... while -1 still auto-sizes from that same budget (bounded by the
    # worst-case batch, which for one sequence is exactly min_blocks).
    monkeypatch.setattr(model_runner, "available_memory_bytes", lambda: 4000 * block_bytes)
    runner.config.num_kvcache_blocks = -1
    runner.allocate_kv_cache()
    worst_case = min_blocks * runner.config.max_num_seqs
    assert runner.config.num_kvcache_blocks == min(
        worst_case, int(4000 * block_bytes * 0.5) // block_bytes
    )
