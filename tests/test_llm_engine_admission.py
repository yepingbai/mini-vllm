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


# --------------------------------------------------------------------------
# A prompt token id the embedding table does not have is the one prompt defect
# that cannot be caught where it surfaces: ``F.embedding`` raises inside
# ``step``'s forward, i.e. after ``Scheduler.schedule`` already moved the
# sequence to ``running`` and charged it a KV block.  The exception escapes with
# the sequence stranded, and every later ``generate`` -- including one with a
# perfectly healthy prompt -- re-raises on that same row and leaks one more
# block.  ``F.embedding``'s legal set is exactly ``[0, vocab_size)``, so the two
# extremes of the prompt decide it, and ``add_request`` is the last place that
# is still upstream of the scheduler.
# --------------------------------------------------------------------------

# ``build_llm`` builds the 128-row toy embedding table, so 128 is the first id
# that has no row and 127 is the last one that does.
VOCAB_SIZE = 128
OUT_OF_VOCAB = [
    [-1],
    [VOCAB_SIZE],
    [2**31 - 1],
    [10**6],
    [10, 10**6, 11],  # a bad id in the middle, not at the front
    [2**63],
]


@pytest.mark.parametrize("bad_prompt", OUT_OF_VOCAB, ids=repr)
def test_out_of_vocabulary_prompt_is_refused_and_leaves_the_engine_clean(
    tiny_model, prompt_ids, bad_prompt
):
    """Red on the unpatched tree: the engine is wedged, not the request refused.

    The failure is not "one request fails" but "the engine never serves again":
    the sequence stays in ``running`` with its block charged and the next
    healthy ``generate`` re-raises the same ``IndexError``.
    """
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="outside the model vocabulary"):
            llm.generate([bad_prompt], PARAMS, use_tqdm=False)

        # Nothing may be stranded and no block may stay checked out.
        assert llm.scheduler.is_finished()
        stats = llm.stats()
        assert stats["waiting"] == 0
        assert stats["running"] == 0
        assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"]

        # And the engine must still serve a healthy request, bit-identically.
        result = llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]
        assert result["text"]
    finally:
        llm.exit()


def test_vocabulary_guard_runs_after_the_length_guard(tiny_model):
    """An over-long prompt must keep its own message, not the id one.

    ``len()`` is O(1) and a 2048-token list can be refused without being
    scanned, so the cheap check has to stay first.
    """
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="max_model_len is 128"):
            llm.generate([[10**6] + [3] * MAX_MODEL_LEN], PARAMS, use_tqdm=False)
        assert llm.scheduler.is_finished()
    finally:
        llm.exit()


def test_vocabulary_bound_is_inclusive_and_comes_from_the_config(tiny_model):
    """``vocab_size - 1`` is legal, ``vocab_size`` is not, and the bound is the
    config's -- not the tokenizer's length."""
    llm = build_llm(tiny_model)
    try:
        bound = llm.config.vocab_size
        assert llm.generate([[bound - 1]], PARAMS, use_tqdm=False)[0]["token_ids"]

        with pytest.raises(ValueError, match=rf"\[0, {bound}\)"):
            llm.generate([[bound]], PARAMS, use_tqdm=False)
        assert llm.scheduler.is_finished()
    finally:
        llm.exit()


def test_empty_prompt_still_reports_its_own_error(tiny_model):
    """``min()`` must not replace the empty-prompt message."""
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match="at least one token"):
            llm.generate([[]], PARAMS, use_tqdm=False)
        assert llm.scheduler.is_finished()
    finally:
        llm.exit()
