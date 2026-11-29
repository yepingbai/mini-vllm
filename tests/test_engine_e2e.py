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


def test_kv_cache_too_small_raises(tiny_model, prompt_ids):
    llm = build_llm(tiny_model, num_kvcache_blocks=2, kvcache_block_size=4, max_model_len=128)
    try:
        try:
            generate(llm, prompt_ids, SamplingParams(max_tokens=2, temperature=0.0))
        except RuntimeError as exc:
            assert "KV cache is too small" in str(exc)
        else:  # pragma: no cover - the config above must not fit
            raise AssertionError("expected a KV cache shortage")
    finally:
        llm.exit()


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
