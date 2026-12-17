"""``generate()`` must not co-step -- and then destroy -- a request it never admitted.

``LLMEngine`` exposes two entry points over one scheduler: the batch API
``generate()`` and the low-level ``add_request()``/``step()`` loop that
``AsyncLLMEngine`` (``async_engine.py:340``), ``benchmarks/bench_gate.py:145-166``
and ``benchmarks/bench_cpu.py:368-395`` drive.  ``generate()``'s step loop is
written as if it owns the whole scheduler:

  * ``detokenizers[seq.seq_id]`` (``llm_engine.py:242``) is looked up for *every*
    output the scheduler emits, and the table only holds the batch's own
    sequences, so a resident sequence adopted by another caller dies with a bare
    ``KeyError: <int>`` that names nothing;
  * the ``except BaseException`` rollback (``llm_engine.py:269``) aborts *every*
    sequence in ``waiting``/``running``, not just the ones this call admitted, so
    a failure in someone else's step retires requests it never owned.

Measured on HEAD with one 12-token prompt admitted through ``add_request``
(``max_tokens=8``) and ``generate()`` called next: ``generate()`` raised
``KeyError: 8`` and the admitted request came back ``FINISHED`` with
``finish_reason='abort'`` after 1 completion token -- 7 tokens of its budget and
its answer gone.

The contract this pins: ``generate()`` either owns the scheduler or refuses; it
must never serve, retire or truncate a sequence admitted by another caller.
"""

import pytest

from mini_vllm import LLM, SamplingParams
from mini_vllm.engine.sequence import SequenceStatus

PARAMS = SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True)
FOREIGN = SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True)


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


def test_generate_refuses_a_scheduler_that_holds_another_callers_request(tiny_model, prompt_ids):
    """A busy scheduler is a precondition failure, not a bare ``KeyError``."""
    llm = build_llm(tiny_model)
    try:
        llm.add_request(prompt_ids, FOREIGN)
        with pytest.raises(RuntimeError, match="idle|unfinished|already"):
            llm.generate([prompt_ids], PARAMS, use_tqdm=False)
    finally:
        llm.exit()


def test_a_refused_generate_leaves_the_resident_request_alive(tiny_model, prompt_ids):
    """The batch API must not retire a sequence it never admitted."""
    llm = build_llm(tiny_model)
    try:
        foreign = llm.add_request(prompt_ids, FOREIGN)
        try:
            llm.generate([prompt_ids], PARAMS, use_tqdm=False)
        except BaseException:
            pass
        assert foreign.status is not SequenceStatus.FINISHED, (
            "generate() finished a request it never admitted"
        )
        assert foreign.finish_reason is None, (
            f"generate() overwrote the foreign request's finish_reason "
            f"({foreign.finish_reason!r})"
        )
        # The other caller can still drive its own request to completion.
        while not llm.is_finished():
            llm.step()
        assert foreign.num_completion_tokens == FOREIGN.max_tokens
    finally:
        llm.exit()


def test_a_failing_generate_rolls_back_only_its_own_batch(tiny_model, prompt_ids):
    """The all-or-nothing rollback must not reach across callers."""
    llm = build_llm(tiny_model)
    try:
        foreign = llm.add_request(prompt_ids, FOREIGN)
        llm.step()  # prefill it: it is now ``running``
        assert foreign.status is SequenceStatus.RUNNING

        def boom():
            raise RuntimeError("boom")

        llm.step = boom
        with pytest.raises(RuntimeError):
            llm.generate([prompt_ids], PARAMS, use_tqdm=False)
        assert foreign.status is not SequenceStatus.FINISHED, (
            "a failing generate() aborted a request it never admitted"
        )
        assert foreign.finish_reason is None
    finally:
        llm.exit()
