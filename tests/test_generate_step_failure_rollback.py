"""A step-time failure inside ``LLMEngine.generate()`` must not wedge the engine.

``generate()`` admits the whole batch inside a try that rolls the admitted
``Sequence`` objects back if admission fails, but the stepping loop that follows
runs outside that guard.  A failure raised by ``step()`` -- a forward or kernel
error in ``model_runner.call``, an allocation failure, anything -- therefore
propagates out of ``generate()`` while every admitted sequence is still in
``scheduler.waiting``/``scheduler.running``.  Nothing ever dequeues it.

The next call inherits the orphan: its ``while not self.is_finished()`` is
already false, so it steps the orphan, and the detokenizer table it built is
per call, so the loop dies at ``detokenizers[seq.seq_id]`` with a bare
``KeyError`` that names nothing that happened.  The orphan is still queued, so
every later call dies the same way: one transient step failure permanently
wedges the offline entry point and leaks the KV block the orphan holds.

The fix moves the stepping loop into the same all-or-nothing rollback the
admission loop already uses: abort every sequence still queued, then re-raise
the original exception.
"""

import pytest

from mini_vllm import LLM, SamplingParams

MAX_MODEL_LEN = 128
PARAMS = SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True)


def build_llm(tiny_model):
    return LLM(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=MAX_MODEL_LEN,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )


def _raiser(calls=None):
    def step():
        if calls is not None:
            calls.append(1)
        raise RuntimeError("boom")

    return step


def test_failed_step_leaves_no_admitted_sequence(tiny_model, prompt_ids):
    """A batch that dies mid-step must leave the scheduler empty and the pool free."""
    llm = build_llm(tiny_model)
    try:
        llm.step = _raiser()

        with pytest.raises(RuntimeError, match="boom"):
            llm.generate([prompt_ids], PARAMS, use_tqdm=False)

        # On the unpatched tree the admitted sequence is still waiting here.
        assert list(llm.scheduler.waiting) == [], "a failed step left a sequence waiting"
        assert list(llm.scheduler.running) == [], "a failed step left a sequence running"
        assert llm.scheduler.is_finished()

        stats = llm.scheduler.stats()
        assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"], (
            "the failed step leaked KV blocks"
        )
    finally:
        llm.exit()


def test_engine_remains_usable_after_a_failed_step(tiny_model, prompt_ids):
    """The acceptance test: after the failure the same engine still serves work."""
    llm = build_llm(tiny_model)
    try:
        real_step = llm.step
        calls: list[int] = []
        llm.step = _raiser(calls)

        with pytest.raises(RuntimeError, match="boom"):
            llm.generate([prompt_ids], PARAMS, use_tqdm=False)
        assert len(calls) == 1, "generate() should have called step() exactly once"

        llm.step = real_step
        # On the unpatched tree this raises KeyError for the stranded sequence.
        out = llm.generate([prompt_ids], PARAMS, use_tqdm=False)

        assert len(out) == 1
        assert isinstance(out[0]["text"], str)
        assert out[0]["text"], "the engine returned empty text after a failed step"
        assert llm.scheduler.is_finished()
    finally:
        llm.exit()


def test_rollback_never_masks_the_step_error(tiny_model, prompt_ids, monkeypatch):
    """If abort() itself raises, the caller must still see the original error."""
    llm = build_llm(tiny_model)
    try:
        llm.step = _raiser()
        aborts: list[int] = []

        def bad_abort(seq):
            aborts.append(seq.seq_id)
            raise RuntimeError("abort is broken too")

        monkeypatch.setattr(llm.scheduler, "abort", bad_abort)

        with pytest.raises(RuntimeError, match="^boom$"):
            llm.generate([prompt_ids], PARAMS, use_tqdm=False)

        assert aborts, "the rollback never tried to abort the admitted sequence"
    finally:
        llm.exit()
