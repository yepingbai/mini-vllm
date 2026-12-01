"""Stop conditions must win over the length cap when they coincide.

`Scheduler.postprocess` appends the sampled token *before* asking
`_finish_reason`, so on the last allowed token `num_completion_tokens` already
equals the cap while the token itself is an EOS or a `stop_token_id`.  If the
length test is evaluated first, that token is reported as ``"length"``: an
OpenAI-compatible client reads truncation and typically retries with a larger
``max_tokens``, duplicating an answer the model had already finished.  The
token was emitted and is part of the completion, so the reason must be
``"stop"``; ``usage.completion_tokens`` still exposes that the cap was hit.

The converse must not change: `min_tokens` keeps its window (a stop inside it
is suppressed) and both hard caps still override that window, so the cap can
never be swallowed by the stop block.
"""

from types import SimpleNamespace

from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence
from mini_vllm.sampling_params import SamplingParams


def make_scheduler(**overrides):
    values = dict(
        max_num_seqs=4,
        max_num_batched_tokens=16,
        max_model_len=128,
        eos=1,
        kvcache_block_size=4,
        num_kvcache_blocks=32,
        enable_prefix_caching=False,
    )
    values.update(overrides)
    config = SimpleNamespace(**values)
    Sequence.set_block_size(config.kvcache_block_size)
    return Scheduler(config), config


def drive(prompt, params, draws, **overrides):
    """Run one prefill plus one decode step per remaining draw.

    A completed prefill already emits the first completion token, so
    ``draws[0]`` is that token and the rest are decode steps.  Building the
    `Sequence` directly (not via ``tests/test_scheduler.py``'s ``add``) keeps
    ``ignore_eos`` at its caller-chosen value, which is what makes the EOS leg
    reachable at all.
    """
    scheduler, _ = make_scheduler(**overrides)
    seq = Sequence(prompt, params)
    scheduler.add(seq)

    scheduled, is_prefill = scheduler.schedule()
    assert scheduled == [seq] and is_prefill is True
    full_prefill = seq.num_scheduled_tokens == seq.num_tokens
    outputs = scheduler.postprocess([seq], [draws[0]], is_prefill=full_prefill)
    assert outputs[0].finish_reason == seq.finish_reason

    trace = [(seq.num_completion_tokens, seq.finish_reason)]
    for token_id in draws[1:]:
        if seq.is_finished:
            break
        scheduled, is_prefill = scheduler.schedule()
        assert scheduled == [seq] and is_prefill is False
        output = scheduler.postprocess([seq], [token_id], is_prefill=False)[0]
        trace.append((seq.num_completion_tokens, seq.finish_reason))
        if output.finished:
            break
    return seq, outputs, trace


def test_eos_on_last_allowed_token_reports_stop():
    # Prefill emits 7 (token 1/3), decode emits 9 (2/3), decode emits EOS (3/3).
    # The model ended the answer on the very token the cap allows; reporting
    # "length" would invite a client to retry and duplicate the answer.
    seq, _, trace = drive([1, 2, 3], SamplingParams(max_tokens=3), [7, 9, 1])

    assert trace == [(1, None), (2, None), (3, "stop")]
    assert seq.num_completion_tokens == 3
    assert seq.finish_reason == "stop"
    assert seq.completion_token_ids == [7, 9, 1]


def test_stop_token_id_on_last_allowed_token_reports_stop():
    # Independent of the model's eos: an explicit stop_token_id at the cap.
    seq, _, trace = drive(
        [1, 2, 3],
        SamplingParams(max_tokens=3, ignore_eos=True, stop_token_ids=[7]),
        [9, 9, 7],
    )

    assert trace == [(1, None), (2, None), (3, "stop")]
    assert seq.finish_reason == "stop"
    assert seq.completion_token_ids == [9, 9, 7]


def test_min_tokens_window_still_suppresses_a_stop():
    # EOS arrives as the first completion token, inside min_tokens=3: the stop
    # must be ignored and the sequence must still run to its 8-token cap.
    seq, _, trace = drive(
        [1, 2, 3],
        SamplingParams(max_tokens=8, min_tokens=3),
        [1] + [9] * 7,
    )

    assert seq.finish_reason == "length"
    assert seq.num_completion_tokens == 8
    assert trace[-1] == (8, "length")
    assert all(reason is None for _, reason in trace[:-1])


def test_plain_length_cap_is_unchanged():
    # No stop token anywhere: the cap still reports "length".
    seq, _, trace = drive([1, 2, 3], SamplingParams(max_tokens=3), [7, 9, 9])

    assert trace == [(1, None), (2, None), (3, "length")]
    assert seq.finish_reason == "length"


def test_ignore_eos_still_generates_to_the_cap():
    # ignore_eos disables only the eos branch, not the length semantics.
    seq, _, _ = drive([1, 2, 3], SamplingParams(max_tokens=3, ignore_eos=True), [7, 1, 1])

    assert seq.num_completion_tokens == 3
    assert seq.finish_reason == "length"


def test_model_len_cap_still_ends_a_min_tokens_window():
    # 510-token prompt, max_model_len 512: after the prefill token there is room
    # for exactly one more, and the model-length cap must win even though the
    # stop block is now evaluated first and min_tokens is unsatisfied.
    prompt = list(range(3, 513))
    seq, _, trace = drive(
        prompt,
        SamplingParams(max_tokens=8, min_tokens=3),
        [1, 100],
        max_model_len=512,
        max_num_batched_tokens=512,
        num_kvcache_blocks=256,
    )

    assert seq.num_prompt_tokens == 510
    assert seq.num_completion_tokens == 2
    assert seq.finish_reason == "length"
    assert trace[-1] == (2, "length")
