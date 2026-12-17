"""Pure helpers for the accuracy certificate's batch-shape matrix.

``benchmarks/check_accuracy.py`` cannot be imported by tests: it calls
``parse_args()`` at import time (it is a script, and ``scripts/run_gate.py``
invokes it as one).  The red/green semantics of the certificate therefore live
here, model-free, so ``tests/test_accuracy_certificate_batch_shape.py`` can pin
them without loading a model, building an engine or touching ``torch``.

Two of the three ideas in this module are ordinary scoring:

``first_mismatch`` / ``score_lanes``
    the batch-1 verdict the certificate has always issued, unchanged in meaning
    (``total`` = number of cases, ``exact`` = cases whose tokens all match,
    ``token_agreement`` = matched positions over ``max(len(expected), len(actual))``
    per case, ``invalid`` = token ids outside the vocabulary), plus a ``tail``
    count of tokens produced past a lane's frozen expectation so an accidental
    ``max_tokens`` widening is visible in the payload instead of silent.

``compare_mirror_lanes``
    a lane-by-lane comparison of an N-deep decode batch against N batch-1
    references, which is what makes a *within-batch* fault observable at all.

The third is a witness, not an assertion:

``mirror_witness``
    the dense decode mirror is only live when the planner accepts the batch
    (``mini_vllm/engine/model_runner.py``: more sequences than rows, ragged
    lengths, or a context past the mirror stride each fall back to the paged
    gather), and ``ModelRunner._mirror_step`` advances only when a plan is
    committed.  A certificate that merely *states* the mirror was live goes
    vacuous the moment a guard changes, so the caller measures the step counter
    around the batch and this helper fails closed: a limb that cannot prove it
    read the mirror is a certificate failure, never a skip.
"""

from __future__ import annotations


def first_mismatch(expected: list[int], actual: list[int]) -> int | None:
    for index, (want, got) in enumerate(zip(expected, actual)):
        if want != got:
            return index
    if len(expected) != len(actual):
        return min(len(expected), len(actual))
    return None


def score_lanes(
    ids: list[str],
    prompts: list[str],
    expected: list[list[int]],
    actuals: list[list[int]],
    vocab_size: int,
) -> dict:
    """Score one batch shape that has frozen expected token ids.

    ``actuals[i]`` is lane ``i``'s generated tokens; only the first
    ``len(expected[i])`` are compared (``first_mismatch`` semantics) and any
    token past that is counted in ``tail`` rather than scored -- the certificate
    passes ``max_tokens=len(expected)`` per lane, so ``tail`` is zero by
    construction and a non-zero value means a budget changed.
    """
    if not (len(ids) == len(prompts) == len(expected) == len(actuals)):
        raise ValueError("ids, prompts, expected and actuals must be the same length")
    cases = []
    total_tokens = 0
    matched_tokens = 0
    tail = 0
    invalid: list[dict] = []
    exact = 0
    for case_id, prompt, want, actual in zip(ids, prompts, expected, actuals):
        want = list(want)
        actual = list(actual)
        mismatch = first_mismatch(want, actual)
        is_exact = mismatch is None
        exact += int(is_exact)
        total_tokens += max(len(want), len(actual))
        matched_tokens += sum(1 for a, b in zip(want, actual) if a == b)
        tail += max(0, len(actual) - len(want))
        bad = [tok for tok in actual if not (0 <= tok < vocab_size)]
        if bad:
            invalid.append({"id": case_id, "tokens": bad})
        cases.append(
            {
                "id": case_id,
                "prompt": prompt,
                "expected_token_ids": want,
                "actual_token_ids": actual,
                "exact": is_exact,
                "first_mismatch": mismatch,
            }
        )
    return {
        "cases": cases,
        "exact": exact,
        "total": len(cases),
        "matched": matched_tokens,
        "denom": total_tokens,
        "tail": tail,
        "invalid": invalid,
    }


def compare_mirror_lanes(refs: list[list[int]], probe: list[list[int]], ids: list[str]) -> dict:
    """Compare each lane of an N-deep batch with its own batch-1 reference.

    ``refs[i]`` came from decoding prompt ``i`` alone; ``probe[i]`` came from the
    same prompt in an N-deep batch.  A mirror that serves lane ``i`` the KV of
    any other lane shows up here as a mismatch in lanes ``0..i`` and, crucially,
    the report names the case and the lane, which a batch-total verdict cannot.
    """
    if not (len(refs) == len(probe) == len(ids)):
        raise ValueError("refs, probe and ids must be the same length")
    lanes = []
    first_bad = None
    for lane, (ref, got, case_id) in enumerate(zip(refs, probe, ids)):
        mismatch = first_mismatch(list(ref), list(got))
        lanes.append(
            {
                "case": case_id,
                "lane": lane,
                "exact": mismatch is None,
                "first_mismatch": mismatch,
            }
        )
        if mismatch is not None and first_bad is None:
            first_bad = f"{case_id} lane {lane} at {mismatch}"
    return {"lanes": lanes, "passed": first_bad is None, "first_bad": first_bad}


def mirror_witness(
    rows: int,
    stride: int,
    batch: int,
    prompt_len: int,
    max_new: int,
    steps_before: int,
    steps_after: int,
) -> dict:
    """Decide whether a batch provably read the dense decode mirror.

    ``steps_before``/``steps_after`` are ``ModelRunner._mirror_step`` read around
    the batch call.  ``planned_steps`` counts the committed mirror plans: the
    prefill step samples the first of the ``max_new`` tokens and each of the
    remaining ``max_new - 1`` comes from a decode step, so a live batch advances
    the counter exactly ``max_new`` times (measured: 1 prefill + 15 decode = 16
    for a 16-token budget at batch 8).  Any shortfall means a guard refused some
    (or all) of the batch, and the witness fails closed with a reason instead of
    reporting a green limb that was really a second paged-gather test.
    """
    planned_steps = int(steps_after) - int(steps_before)
    reason = None
    if rows < 2 or batch < 2 or rows < batch:
        reason = "mirror_rows_too_few"
    elif stride < prompt_len + max_new:
        reason = "mirror_window_too_small"
    elif planned_steps < max_new:
        reason = "mirror_not_planned"
    return {
        "mirror_live": reason is None,
        "reason": reason,
        "planned_steps": planned_steps,
        "rows": rows,
        "stride": stride,
        "batch": batch,
        "prompt_len": prompt_len,
        "max_new": max_new,
    }
