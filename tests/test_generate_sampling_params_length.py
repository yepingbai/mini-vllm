"""A per-prompt ``SamplingParams`` list must match ``prompts`` in length.

``LLMEngine.generate`` zipped the two sequences together, so a short
``sampling_params`` list silently dropped the extra prompts and returned fewer
results than the caller asked for -- a batch of 2 prompts and 1 params yielded
1 result with no error.  Truncation is only acceptable when the caller passes a
single ``SamplingParams`` (broadcast) or ``None``.
"""

import pytest

from mini_vllm import LLM, SamplingParams


def _build_llm(tiny_model):
    return LLM(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )


def test_generate_rejects_sampling_params_length_mismatch(tiny_model, prompt_ids):
    llm = _build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="sampling_params"):
            llm.generate(
                [prompt_ids, prompt_ids],
                [SamplingParams(max_tokens=2, temperature=0.0)],
                use_tqdm=False,
            )
    finally:
        llm.exit()


def test_generate_broadcasts_a_single_sampling_params(tiny_model, prompt_ids):
    """The broadcast path must keep working: one params object, many prompts."""
    llm = _build_llm(tiny_model)
    try:
        results = llm.generate(
            [prompt_ids, prompt_ids],
            SamplingParams(max_tokens=2, temperature=0.0),
            use_tqdm=False,
        )
    finally:
        llm.exit()
    assert len(results) == 2
