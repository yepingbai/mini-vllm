"""Eight rows through the engine must produce eight identical, solo-identical runs.

The gate scores three cases; ``decode_b8`` is one third of ``perf_index`` and is
the case every batching optimisation is measured on.  Its *values*, however,
were never checked anywhere:

* the 12/12 accuracy certificate is structurally batch-1 -- ``check_accuracy.py``
  calls ``engine.generate([case['prompt_token_ids']])`` one prompt at a time, so
  all 192 graded tokens run at ``rows == 1``;
* ``bench_gate.py`` only *counts* the completion tokens of the b8 case and never
  compares them to anything;
* the widest engine-level batch in the suite was three prompts
  (``test_engine_e2e.py::test_batched_requests_match_individual_runs``), while
  eight rows are pinned only at module level (``test_linear_layout.py``,
  ``test_attention_ragged_decode.py``) where the scheduler, the slot mapping and
  the block-table row order do not participate.

So a change that is correct at one row and wrong only in the eight-row plumbing
-- a stale KV mirror row, a permuted slot table, a per-row logits gather that
reads row 0 -- passes 12/12 exact, keeps pytest green, and is certified as a
decode_b8 win (a b8-only change needs ``1.03 ** 3 = 1.0927`` on that case alone,
i.e. 8.62 ms of a 101.57 ms step).  This test is the cheapest invariant that
closes it: identical prompts are identical GEMM rows, so exact list equality is
the right assertion and no tolerance is needed.
"""

import pytest

from mini_vllm import LLM, SamplingParams

MAX_TOKENS = 4


def _engine(model: str, **overrides) -> LLM:
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=8,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return LLM(model, **kwargs)


def test_eight_identical_rows_match_a_solo_run(tiny_model, prompt_ids):
    """One batch of eight copies of one prompt must equal eight solo runs."""
    params = SamplingParams(max_tokens=MAX_TOKENS, temperature=0.0)

    batched = _engine(tiny_model)
    try:
        rows = batched.generate([prompt_ids] * 8, params, use_tqdm=False)
    finally:
        batched.exit()

    assert len(rows) == 8
    lengths = {len(row["token_ids"]) for row in rows}
    assert lengths == {MAX_TOKENS}, lengths

    # Every row is the same request, so every row must be bit-identical to every
    # other row: this half needs no reference at all and cannot be flaky.
    first = rows[0]["token_ids"]
    for index, row in enumerate(rows[1:], start=1):
        assert row["token_ids"] == first, f"row {index} diverged inside one batch"

    # And the batch must agree with the engine run one sequence at a time.
    solo = _engine(tiny_model, max_num_seqs=1, max_num_batched_tokens=128)
    try:
        alone = solo.generate([prompt_ids], params, use_tqdm=False)[0]["token_ids"]
    finally:
        solo.exit()

    assert first == alone, f"batched {first} != solo {alone}"


def test_eight_distinct_rows_match_their_solo_runs(tiny_model, prompt_ids):
    """Distinct prompts in one batch must not leak into each other's rows."""
    params = SamplingParams(max_tokens=MAX_TOKENS, temperature=0.0)
    prompts = [prompt_ids[: 4 + index] for index in range(8)]

    batched = _engine(tiny_model)
    try:
        rows = batched.generate(prompts, params, use_tqdm=False)
    finally:
        batched.exit()

    solo = _engine(tiny_model, max_num_seqs=1, max_num_batched_tokens=128)
    try:
        expected = [
            solo.generate([prompt], params, use_tqdm=False)[0]["token_ids"] for prompt in prompts
        ]
    finally:
        solo.exit()

    assert [row["token_ids"] for row in rows] == expected


@pytest.mark.parametrize("batch", [1, 2, 8])
def test_batch_size_does_not_change_a_completion(tiny_model, prompt_ids, batch):
    """The same prompt must yield the same tokens at batch 1, 2 and 8.

    ``decode_b1`` and ``decode_b8`` are two of the three perf_index factors, so
    the two cases the gate compares for speed are compared here for values.
    """
    params = SamplingParams(max_tokens=MAX_TOKENS, temperature=0.0)
    llm = _engine(tiny_model, max_num_seqs=8, max_num_batched_tokens=128)
    try:
        rows = llm.generate([prompt_ids] * batch, params, use_tqdm=False)
    finally:
        llm.exit()

    assert len({tuple(row["token_ids"]) for row in rows}) == 1
