"""The request-id claim must drop before the client can observe "finished".

``AsyncLLMEngine._claim`` documents that a ``request_id`` is reserved "from
claim until the worker drops the state after the terminal output, so reusing an
id after completion is fine".  That is the whole point of the reservation: it
exists to keep two *live* requests apart, not to make an id sticky until the
worker gets around to some bookkeeping.

``_process`` and ``_finish`` used to emit the terminal ``RequestOutput`` and
``_DONE`` first and pop ``_requests``/``_seq_to_request`` afterwards.  ``_emit``
hands the item over with ``loop.call_soon_threadsafe``, so the loop thread can
wake up, deliver "finished" to the client and take a new ``generate()`` for the
same id all while the worker still owns the claim.  That reuse -- the one case
``_claim`` promises is safe -- was refused with ``ValueError: ... already in
flight``.  ``_fail``/``_fail_with`` already pop before emitting; these tests
pin the same order for the two normal terminal paths.

The observation point is the emit itself, because that is exactly when the
client's callback is allowed to run.  Probing the claim from inside the emit
rather than from a second thread keeps the test deterministic: the old code
fails it every run, with no dependence on the GIL switch interval.
"""

import asyncio

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.engine.async_engine import _ActiveRequest
from mini_vllm.engine.outputs import RequestOutput
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")

TIMEOUT = 20.0


def make_engine(tiny_model, **overrides):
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
    return AsyncLLMEngine(tiny_model, **kwargs)


async def collect(engine, prompt="w3 w4", request_id=None, **params):
    out = []
    async for chunk in engine.generate(prompt, SamplingParams(**params), request_id=request_id):
        out.append(chunk)
    return out


def probe_reuse(engine, request_id):
    """Try to take ``request_id`` the way a second ``generate()`` would.

    Returns the refusal message, or ``None`` when the id was free.  A refusal
    here is the client-visible ``ValueError`` from ``_claim``.
    """
    probe = _ActiveRequest(request_id=request_id, prompt="probe", params=SamplingParams(max_tokens=1))
    try:
        engine._claim(probe)
    except ValueError as exc:
        return str(exc)
    # Free again, so the worker's own bookkeeping is exactly as it would be.
    if engine._requests.get(request_id) is probe:
        engine._requests.pop(request_id, None)
    return None


def watch_claim_at_terminal(engine, seen):
    """Record, at every terminal emit, whether the client could reuse the id."""
    original = engine._emit

    def emit(state, item):
        if isinstance(item, RequestOutput) and item.finished:
            seen.append(probe_reuse(engine, state.request_id))
        return original(state, item)

    engine._emit = emit
    return original


def test_finished_output_is_emitted_after_the_claim_is_released(tiny_model):
    engine = make_engine(tiny_model)
    seen = []
    watch_claim_at_terminal(engine, seen)
    try:
        out = asyncio.run(asyncio.wait_for(collect(engine, max_tokens=4, request_id="dup"), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())

    assert out and out[-1].finished
    assert seen, "the terminal output was never emitted"
    assert [refusal for refusal in seen if refusal] == [], (
        "a request_id reused the moment 'finished' was delivered was refused: "
        f"{seen}; _claim promises that reuse is safe"
    )


def test_aborted_request_releases_the_claim_before_its_terminal_output(tiny_model):
    engine = make_engine(tiny_model)
    state = _ActiveRequest(request_id="aborted", prompt="w3 w4", params=SamplingParams(max_tokens=4))
    engine._claim(state)
    seen = []
    watch_claim_at_terminal(engine, seen)
    try:
        engine._finish(state, "abort")
    finally:
        asyncio.run(engine.shutdown())

    assert seen == [None], f"the abort path held the claim across its terminal output: {seen}"
    assert "aborted" not in engine._requests


def test_a_live_request_still_holds_its_id(tiny_model):
    """The fix must not turn the reservation off: a running request keeps it."""
    engine = make_engine(tiny_model)
    state = _ActiveRequest(request_id="live", prompt="w3 w4", params=SamplingParams(max_tokens=4))
    engine._claim(state)
    try:
        refused = probe_reuse(engine, "live")
        assert refused is not None and "already in flight" in refused
    finally:
        engine._requests.pop("live", None)
        asyncio.run(engine.shutdown())
