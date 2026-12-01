"""Batch admission in ``LLMEngine.generate()`` must be all-or-nothing.

``generate()`` builds a per-call detokenizer table, but the ``Sequence`` objects
it enqueues outlive the call.  If admission fails part-way -- ``add_request``
raises ``ValueError`` for a prompt with ``len(prompt) >= max_model_len``
(llm_engine.py:78-81) -- the sequences admitted before the failure stay in
``scheduler.waiting``.  The next ``generate()`` call then steps those orphans,
has no ``IncrementalDetokenizer`` for them, and dies at llm_engine.py:180 with
``KeyError``; because nothing ever dequeues them, every later call dies the same
way.  One over-long prompt in a batch therefore kills the engine for every
subsequent caller until the process is restarted.

The patch rolls the already-admitted sequences back through the existing
``Scheduler.abort()`` before re-raising.  Rejecting the batch is still the
behaviour (the oversized prompt must raise); what changes is that the failure
leaves no trace.
"""

import pytest

from mini_vllm import LLM, SamplingParams

# ``build_llm`` pins max_model_len=128, so 128 tokens is exactly one too long for
# the engine's own guard (llm_engine.py:78-81) and needs no tokenizer round-trip.
MAX_MODEL_LEN = 128
OVER_LONG = list(range(MAX_MODEL_LEN))

PARAMS = SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True)


def build_llm(tiny_model, **overrides):
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=MAX_MODEL_LEN,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return LLM(tiny_model, **kwargs)


def _baseline(llm, prompt_ids):
    """Greedy result for one prompt on this engine, before anything goes wrong."""
    return llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]


def test_rejected_batch_does_not_wedge_the_next_generate(tiny_model, prompt_ids):
    """The acceptance test: after a rejected batch the engine still serves work.

    Red on the unpatched tree -- the retry raises
    ``KeyError`` at llm_engine.py:180 instead of returning text.
    """
    llm = build_llm(tiny_model)
    try:
        expected = _baseline(llm, prompt_ids)

        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.generate([prompt_ids, OVER_LONG], PARAMS, use_tqdm=False)

        # On the unpatched tree this raises KeyError at llm_engine.py:180: the
        # orphan queued by the rejected batch is stepped by this call, which has
        # no detokenizer for it.
        result = llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]
        assert result["token_ids"] == expected["token_ids"]
        assert result["text"] == expected["text"]
        assert result["text"], "the engine returned empty text after a rejected batch"

        # The rejected batch must leave no orphan behind.
        assert llm.scheduler.is_finished(), (
            f"rejected batch left {len(llm.scheduler.waiting)} seq(s) queued"
        )
    finally:
        llm.exit()


def test_rejected_batch_leaves_no_orphan_sequences(tiny_model, prompt_ids):
    """No sequence may stay queued and no KV block may stay checked out."""
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.generate([prompt_ids, prompt_ids, OVER_LONG], PARAMS, use_tqdm=False)

        assert list(llm.scheduler.waiting) == [], "aborted sequences are still waiting"
        assert list(llm.scheduler.running) == [], "aborted sequences are still running"
        assert llm.scheduler.is_finished()

        stats = llm.stats()
        assert stats["waiting"] == 0
        assert stats["running"] == 0
        assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"], (
            "the rejected batch leaked KV blocks"
        )
    finally:
        llm.exit()


def test_rejection_of_the_first_request_admits_nothing(tiny_model, prompt_ids):
    """A batch rejected on its first request has nothing to roll back."""
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.generate([OVER_LONG, prompt_ids], PARAMS, use_tqdm=False)
        assert llm.scheduler.is_finished()
        assert llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]["token_ids"]
    finally:
        llm.exit()


def test_single_prompt_rejection_is_unchanged(tiny_model, prompt_ids):
    """A one-prompt batch behaves exactly as before the patch."""
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.generate([OVER_LONG], PARAMS, use_tqdm=False)

        assert llm.scheduler.is_finished()
        stats = llm.stats()
        assert stats["waiting"] == 0
        assert stats["running"] == 0
        assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"]

        # One token shorter is still admissible.
        accepted = llm.generate([list(range(MAX_MODEL_LEN - 1))], PARAMS, use_tqdm=False)[0]
        assert accepted["token_ids"]
    finally:
        llm.exit()


def test_rollback_never_masks_the_admission_error(tiny_model, prompt_ids, monkeypatch):
    """If abort() itself fails, the caller still sees the original ValueError."""
    llm = build_llm(tiny_model)
    try:
        calls = []

        def boom(seq):
            calls.append(seq.seq_id)
            raise RuntimeError("rollback exploded")

        monkeypatch.setattr(llm.scheduler, "abort", boom)

        # ValueError, not RuntimeError: the rollback failure is swallowed.
        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.generate([prompt_ids, OVER_LONG], PARAMS, use_tqdm=False)
        assert len(calls) == 1, (
            f"expected one rollback attempt for the one admitted seq, got {calls}"
        )
    finally:
        llm.exit()
