"""Prompt token ids must be integers, not floats that look like them.

Admission's only prompt-token check is the min/max range test in
``LLMEngine.add_request`` (llm_engine.py:82-100), whose own comment claims the
exactness of that test: "F.embedding's legal set is exactly the contiguous
interval [0, vocab_size), so the two extremes decide it exactly, and the last
chance to do so is here."  That premise is false for non-integers.

``ModelRunner._to_device`` builds the ids with ``torch.tensor(values,
dtype=torch.int64)`` (model_runner.py:454-459), which silently truncates a
fractional id: ``generate([[1, 2.7, 3, 4]])`` is accepted and returns exactly the
completion for ``[[1, 2, 3, 4]]``.  A NaN id is worse -- ``nan < 0`` and ``nan >=
vocab_size`` are both False, so it passes the range guard, and only later, inside
``ModelRunner.prepare_prefill``, does ``torch.tensor`` raise -- after
``Scheduler.schedule`` already moved the sequence to RUNNING and charged its KV
blocks, and after ``generate()``'s all-or-nothing rollback (which wraps only the
add_request loop) has been left behind.  The sequence is then stranded in
``scheduler.running`` with no detokenizer, so every later ``generate()`` dies in
the detokenizer lookup with ``KeyError``.

The guard belongs where the sequence is created, so a malformed id is refused
before any block, slot map or scheduler queue can see it.
"""

import numpy as np
import pytest

from mini_vllm import LLM, SamplingParams
from mini_vllm.engine.sequence import Sequence

PARAMS = SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True)


def build_llm(tiny_model):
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


def test_sequence_rejects_a_fractional_token_id():
    with pytest.raises(ValueError, match="is not an integer"):
        Sequence([1, 2.7, 3])


def test_sequence_rejects_a_nan_token_id():
    with pytest.raises(ValueError, match="is not an integer"):
        Sequence([1, float("nan"), 3])


def test_sequence_rejects_a_bool_token_id():
    """``bool`` is an ``Integral``, so ``True`` used to arrive as token id 1.

    ``stop_token_ids`` (sampling_params.py:194) refuses ``bool`` explicitly and
    its comment says it is applying ``Sequence.__init__``'s doctrine; before
    this pin the two sides disagreed and the wider one was the prompt.
    """
    with pytest.raises(ValueError, match="is not an integer"):
        Sequence([True, 2, 3])
    with pytest.raises(ValueError, match="is not an integer"):
        Sequence([1, False])
    # A lone bool is the same defect, not a one-element special case.
    with pytest.raises(ValueError, match="is not an integer"):
        Sequence([True])


def test_the_engine_refuses_a_bool_prompt(tiny_model):
    llm = build_llm(tiny_model)
    ints = llm.generate([[1, 2, 3, 4]], PARAMS, use_tqdm=False)[0]
    with pytest.raises(ValueError, match="is not an integer"):
        llm.generate([[True, 2, 3, 4]], PARAMS, use_tqdm=False)
    # Refusing must not have charged a block or left a sequence behind.
    out = llm.generate([[1, 2, 3, 4]], PARAMS, use_tqdm=False)[0]
    assert out["token_ids"] == ints["token_ids"]
    assert all(type(t) is int for t in out["prompt_token_ids"])


def test_integral_ids_still_build():
    """Guard: the fix is 'integers only', not 'refuse everything'."""
    seq = Sequence([1, 2, 3])
    assert seq.token_ids == [1, 2, 3]
    numpy_seq = Sequence([np.int64(1), np.int64(2), np.int64(3)])
    assert numpy_seq.token_ids == [1, 2, 3]


def test_the_engine_refuses_a_fractional_prompt(tiny_model):
    """The completion for [1, 2.7, 3, 4] is the completion for [1, 2, 3, 4]."""
    llm = build_llm(tiny_model)
    ints = llm.generate([[1, 2, 3, 4]], PARAMS, use_tqdm=False)[0]
    with pytest.raises(ValueError, match="is not an integer"):
        llm.generate([[1, 2.7, 3, 4]], PARAMS, use_tqdm=False)
    # The healthy prompt the caller did send must be served unchanged.
    assert llm.generate([[1, 2, 3, 4]], PARAMS, use_tqdm=False)[0]["token_ids"] == ints["token_ids"]


def test_one_nan_prompt_does_not_wedge_the_engine(tiny_model):
    llm = build_llm(tiny_model)
    llm.generate([[1, 2, 3, 4]], PARAMS, use_tqdm=False)
    clean = llm.scheduler.stats()
    with pytest.raises(ValueError, match="is not an integer"):
        llm.generate([[1, float("nan"), 3, 4]], PARAMS, use_tqdm=False)
    out = llm.generate([[1, 2, 3, 4]], PARAMS, use_tqdm=False)[0]
    assert out["token_ids"]
    assert llm.scheduler.stats() == clean
