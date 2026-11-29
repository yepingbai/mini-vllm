import pytest
import torch
from transformers import AutoConfig, AutoModelForCausalLM

from mini_vllm import LLM, SamplingParams
from mini_vllm.models import MODEL_REGISTRY, get_model_class


def hf_greedy(model_path, token_ids, max_tokens):
    model = AutoModelForCausalLM.from_pretrained(model_path, dtype=torch.float32).eval()
    ids = torch.tensor([token_ids])
    generated = []
    with torch.no_grad():
        for _ in range(max_tokens):
            next_id = int(model(ids).logits[0, -1].argmax())
            generated.append(next_id)
            ids = torch.cat([ids, torch.tensor([[next_id]])], dim=1)
    return generated


def run_engine(model_path, prompt_ids, max_tokens=5):
    llm = LLM(
        model_path,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        num_kvcache_blocks=64,
        kvcache_block_size=4,
        max_num_batched_tokens=128,
        enforce_eager=True,
    )
    try:
        return llm.generate([prompt_ids], SamplingParams(max_tokens=max_tokens, temperature=0.0), use_tqdm=False)[0]
    finally:
        llm.exit()


def test_registry_knows_the_llama_family():
    for arch in ("Qwen3ForCausalLM", "LlamaForCausalLM", "Qwen2ForCausalLM", "MistralForCausalLM"):
        assert arch in MODEL_REGISTRY


def test_get_model_class_reads_architectures(tiny_llama):
    config = AutoConfig.from_pretrained(tiny_llama)
    assert get_model_class(config) is MODEL_REGISTRY["LlamaForCausalLM"]


def test_get_model_class_rejects_unknown_architectures(tiny_llama):
    config = AutoConfig.from_pretrained(tiny_llama)
    config.architectures = ["SomeFutureModel"]
    with pytest.raises(ValueError, match="unsupported architecture"):
        get_model_class(config)


def test_qwen3_checkpoint_has_qk_norm_and_llama_does_not(tiny_model, tiny_llama):
    from safetensors.torch import load_file
    from pathlib import Path

    def keys(path):
        files = sorted(Path(path).glob("*.safetensors"))
        merged = {}
        for file in files:
            merged.update(load_file(str(file)))
        return merged

    qwen3 = keys(tiny_model)
    llama = keys(tiny_llama)
    assert any("q_norm" in k for k in qwen3)
    assert any("k_norm" in k for k in qwen3)
    assert not any("q_norm" in k for k in llama)
    assert not any("k_norm" in k for k in llama)


def test_llama_greedy_matches_transformers(tiny_llama, prompt_ids):
    result = run_engine(tiny_llama, prompt_ids)
    assert result["token_ids"] == hf_greedy(tiny_llama, prompt_ids, 5)


def test_qwen3_greedy_matches_transformers(tiny_model, prompt_ids):
    result = run_engine(tiny_model, prompt_ids)
    assert result["token_ids"] == hf_greedy(tiny_model, prompt_ids, 5)


def test_llama_batched_generation_is_consistent(tiny_llama, prompt_ids):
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
    prompts = [prompt_ids, prompt_ids[:6], prompt_ids + [20, 21]]
    try:
        results = llm.generate(prompts, SamplingParams(max_tokens=4, temperature=0.0), use_tqdm=False)
    finally:
        llm.exit()
    assert [r["token_ids"] for r in results] == [hf_greedy(tiny_llama, ids, 4) for ids in prompts]


def max_consecutive_run(token_ids):
    best = current = 1
    for previous, token in zip(token_ids, token_ids[1:]):
        current = current + 1 if previous == token else 1
        best = max(best, current)
    return best


def test_repetition_penalty_breaks_greedy_loops(tiny_llama):
    # On this tiny random checkpoint ["w3", "w4", "w5"] makes greedy decoding
    # fall into a `w46 w46 w46 ...` loop, which the penalty has to break.
    prompt = [3, 4, 5]
    llm = LLM(
        tiny_llama,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        num_kvcache_blocks=64,
        kvcache_block_size=4,
        max_num_batched_tokens=128,
        enforce_eager=True,
    )
    try:
        plain = llm.generate(
            [prompt], SamplingParams(max_tokens=24, temperature=0.0, ignore_eos=True), use_tqdm=False
        )[0]["token_ids"]
        penalized = llm.generate(
            [prompt],
            SamplingParams(max_tokens=24, temperature=0.0, ignore_eos=True, repetition_penalty=3.0),
            use_tqdm=False,
        )[0]["token_ids"]
    finally:
        llm.exit()

    # The unpenalised greedy loop repeats a token several times in a row; the
    # penalty pushes it away from whatever it just emitted.
    assert max_consecutive_run(plain) >= 3
    assert max_consecutive_run(penalized) < max_consecutive_run(plain)


def test_linear_panel_count_switches_only_for_large_weights(monkeypatch):
    """Guard the LM-head panel path against becoming a silent no-op again.

    The first attempt compared ``weight.size(0)`` against a 64M threshold, which
    never fired for the 151,936-row head.  This pins the element-based predicate
    and the resulting ``bmm`` batch count.  The count is batch dependent: the
    head is memory-bound at ``rows == 1`` (8 panels win) and compute-bound at
    ``rows >= 2`` (4 wider panels win), so both cases are pinned here.
    """
    from mini_vllm.layers import linear as linear_mod

    batches = []
    real_bmm = torch.bmm

    def spy(a, b):
        batches.append(a.size(0))
        return real_bmm(a, b)

    monkeypatch.setattr(linear_mod.torch, "bmm", spy)
    monkeypatch.setattr(linear_mod, "_LARGE_WEIGHT_ELEMS", 10_000)

    big = torch.randn(2048, 8)  # 16384 elems -> large weight
    small = torch.randn(1024, 8)  # 8192 elems -> normal weight
    x1 = torch.randn(1, 8)
    x8 = torch.randn(8, 8)

    # (weight, rows, expected panels)
    for weight, x, expected_panels in (
        (big, x1, linear_mod._BMM_PANELS),  # large, M=1 -> memory-bound, 8 panels
        (big, x8, linear_mod._BMM_PANELS_LARGE),  # large, M=8 -> compute-bound, 4
        (small, x1, linear_mod._BMM_PANELS),
        (small, x8, linear_mod._BMM_PANELS),
    ):
        out = linear_mod._linear(x, weight)
        torch.testing.assert_close(out, torch.nn.functional.linear(x, weight))
        assert batches[-1] == expected_panels

    # M > _BMM_PANELS (prefill) keeps the plain F.linear fallback.
    batches.clear()
    x16 = torch.randn(16, 8)
    torch.testing.assert_close(linear_mod._linear(x16, big), torch.nn.functional.linear(x16, big))
    assert batches == []
