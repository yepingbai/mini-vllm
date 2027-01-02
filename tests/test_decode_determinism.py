"""Greedy decode must be repeatable across engines and within one engine.

Why this file exists: every KV-layout or allocator change rests on the claim
that a decode step reads the paged cache the same way twice. ``docs/CLOSED_DOORS.md``
rows #1/#8 make that claim explicit for ``_cache_view`` (it only returns a view
while the block table is one ascending run; ``052002`` shows the table fragments
after the first request reuses blocks). Two things can go wrong silently:

* the 12x16 accuracy golden only sees sub-argmax drift, so a layout change that
  flips a near-tied logit between runs still scores 12/12 exactly; and
* the gate compares two *different* trees, so it cannot see run-to-run
  instability inside one tree at all.

The existing suite pins sampling determinism (``test_temperature_sampling_is_
deterministic_with_seed``) but never repeated **greedy** decode, which is what
the gate runs (``temperature=0``, ``ignore_eos=True``).
"""

from mini_vllm import SamplingParams

from tests.test_engine_e2e import build_llm, generate


def test_greedy_decode_is_repeatable(tiny_model, prompt_ids):
    params = SamplingParams(max_tokens=16, temperature=0.0)
    outputs = []
    for _ in range(2):
        llm = build_llm(tiny_model)
        try:
            first = generate(llm, prompt_ids, params)["token_ids"]
            # Second run on the *same* engine: the scheduler hands the freed
            # blocks back out, so this exercises allocator reuse, which a fresh
            # engine alone does not.  It is also the case where a fragmented
            # block table would show up first.
            second = generate(llm, prompt_ids, params)["token_ids"]
        finally:
            llm.exit()
        assert first == second, "two greedy runs on one engine disagree"
        outputs.append(first)
    assert outputs[0] == outputs[1], "two fresh engines disagree"
    assert len(outputs[0]) == 16
