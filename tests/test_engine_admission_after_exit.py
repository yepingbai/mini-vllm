"""``exit()`` is final: admission must not accept a request the engine cannot run.

``LLMEngine.exit()`` (``llm_engine.py:65-72``) does two irreversible things --
it sets ``self._exited`` and it ``del``s ``self.model_runner`` -- but the flag's
only reader is ``exit()`` itself (the ``if self._exited: return`` re-entry guard
at ``:66``).  ``add_request()`` (``:75``) never consults it, so a request
submitted after ``exit()`` is accepted in full: a ``Sequence`` is built, the
scheduler enqueues it, and the caller gets a handle that looks alive.

Measured on HEAD (tiny Qwen3, 64 blocks, ``max_tokens`` free):

* ``add_request(prompt)`` after ``exit()`` returns a WAITING sequence with
  ``finish_reason is None`` -- no exception, no warning;
* the first ``step()`` runs ``scheduler.schedule()``, which charges 3 KV blocks
  and moves the sequence to ``RUNNING``, and only then dereferences the deleted
  runner at ``llm_engine.py:151`` and raises
  ``AttributeError: 'LLM' object has no attribute 'model_runner'``;
* nothing ever returns those blocks: ``step()`` is the only path that
  deallocates, and every later ``step()`` raises the same ``AttributeError``,
  while ``generate()`` is refused forever by the idle-engine guard because the
  dead engine is no longer idle.

So the failure mode is not "the request errors" -- it is "the request is
accepted, pins capacity for the life of the process, and reports an untyped
``AttributeError`` from a line that has nothing to do with the caller's
mistake".  The contract this pins: a terminal engine refuses at the admission
boundary, with a typed error, before any ``Sequence`` exists.
"""

import pytest

from mini_vllm import LLM, SamplingParams
from mini_vllm.engine.sequence import SequenceStatus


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


def test_add_request_after_exit_is_refused(tiny_model, prompt_ids):
    """A dead engine must say no at the door, not hand back a doomed handle."""
    llm = build_llm(tiny_model)
    llm.exit()
    with pytest.raises(RuntimeError, match="exit|shut"):
        llm.add_request(prompt_ids, SamplingParams(temperature=0.0, max_tokens=4))


def test_the_refusal_is_typed_and_not_an_attribute_error(tiny_model, prompt_ids):
    """The error must name the cause; ``AttributeError`` on ``model_runner`` names nothing."""
    llm = build_llm(tiny_model)
    llm.exit()
    try:
        llm.add_request(prompt_ids, SamplingParams(temperature=0.0, max_tokens=4))
    except RuntimeError as exc:
        assert "exit" in str(exc).lower() or "shut" in str(exc).lower(), (
            f"the refusal does not say the engine is dead: {exc!r}"
        )
    except AttributeError as exc:  # pragma: no cover - the defect being pinned
        pytest.fail(f"admission on a dead engine still fails later with AttributeError: {exc!r}")
    else:  # pragma: no cover - the defect being pinned
        pytest.fail("add_request() accepted a request on an engine that has already exited")


def test_a_refused_admission_strands_nothing_and_charges_no_blocks(tiny_model, prompt_ids):
    """The whole point: no charge, no resident row, engine still terminally idle."""
    llm = build_llm(tiny_model)
    llm.exit()
    before = llm.stats()
    try:
        llm.add_request(prompt_ids, SamplingParams(temperature=0.0, max_tokens=4))
    except RuntimeError:
        pass
    after = llm.stats()
    assert after["num_free_kvcache_blocks"] == before["num_free_kvcache_blocks"], (
        "a refused admission charged KV blocks: "
        f"{before['num_free_kvcache_blocks']} -> {after['num_free_kvcache_blocks']}"
    )
    assert after["waiting"] == 0 and after["running"] == 0, (
        f"a refused admission left {after['waiting']} waiting / {after['running']} running"
    )
    assert llm.is_finished(), "a dead engine with no admitted work must report idle"


def test_a_live_engine_still_admits_and_finishes(tiny_model, prompt_ids):
    """Control: the predicate keys on lifetime, not on every admission."""
    llm = build_llm(tiny_model)
    try:
        seq = llm.add_request(prompt_ids, SamplingParams(temperature=0.0, max_tokens=3, ignore_eos=True))
        assert seq.status is SequenceStatus.WAITING
        while not llm.is_finished():
            llm.step()
        assert seq.num_completion_tokens == 3
    finally:
        llm.exit()
