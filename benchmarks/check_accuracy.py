"""Compare a checkout against the frozen golden token IDs.

Usage::

    python benchmarks/check_accuracy.py --repo . \
        --golden benchmarks/golden/golden.json \
        --out /tmp/accuracy.json

Exit code is 0 only when the gate passes.  Default is exact for every token;
the explicit ``--allow-approx`` mode exists for separately approved numerical
work and still enforces the higher-level thresholds.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--model", default=os.environ.get("MINI_VLLM_BENCH_MODEL", ""))
    parser.add_argument("--golden", default=str(Path(__file__).resolve().parent / "golden" / "golden.json"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--allow-approx", action="store_true", help="approved numerical mode only")
    parser.add_argument("--min-token-agreement", type=float, default=0.98)
    parser.add_argument("--min-exact", type=int, default=10)
    return parser.parse_args()


ARGS = parse_args()
if not ARGS.model:
    raise SystemExit("--model or MINI_VLLM_BENCH_MODEL is required")
os.environ["OMP_NUM_THREADS"] = str(ARGS.threads)
os.environ["MKL_NUM_THREADS"] = str(ARGS.threads)

REPO = Path(ARGS.repo).resolve()
sys.path.insert(0, str(REPO))

import torch  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

from mini_vllm import LLMEngine, SamplingParams  # noqa: E402

from benchmarks.accuracy_lanes import (  # noqa: E402
    compare_mirror_lanes,
    first_mismatch,
    mirror_witness,
    score_lanes,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git(*args: str) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO), *args],
            capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):  # pragma: no cover
        return ""


def generate_batch(engine, prompts: list[list[int]], budgets: list[int]) -> list[list[int]]:
    """The certificate's single ``engine.generate(`` call site.

    One SamplingParams per prompt (``max_tokens`` is that lane's frozen
    expectation) and one ``generate`` per batch shape: this is what lets L1 and
    L4 be real batches instead of twelve sequential batch-1 calls.
    """
    results = engine.generate(
        [list(prompt) for prompt in prompts],
        [
            SamplingParams(temperature=0.0, max_tokens=int(budget), ignore_eos=True)
            for budget in budgets
        ],
        use_tqdm=False,
    )
    return [list(result["token_ids"]) for result in results]


def mirror_geometry(engine) -> dict:
    """Observe the dense decode mirror's geometry and plan counter, in process."""
    runner = engine.model_runner
    mirror = runner.kv_mirror
    return {
        "available": mirror is not None,
        # ``kv_mirror`` is [2, layers, rows, stride, heads, dim] (K and V
        # stacked), so the row count is dim 2, not dim 0.
        "rows": 0 if mirror is None else int(mirror.shape[2]),
        "stride": int(runner.mirror_stride),
        "mirror_seqs": int(runner.mirror_seqs),
        "step": int(runner._mirror_step),
    }


def main() -> None:
    golden = json.loads(Path(ARGS.golden).read_text())
    model = Path(ARGS.model)
    model_file = model / "model.safetensors"

    # A different model/checkpoint invalidates the golden data; fail closed.
    expected_model = golden.get("model", {}).get("model_sha256")
    actual_model = sha256_file(model_file)
    if expected_model and expected_model != actual_model:
        raise SystemExit("model hash mismatch: golden belongs to a different checkpoint")
    expected_tok = golden.get("model", {}).get("tokenizer_sha256")
    if expected_tok and expected_tok != sha256_file(model / "tokenizer.json"):
        raise SystemExit("tokenizer hash mismatch: golden belongs to a different tokenizer")

    torch.set_num_threads(ARGS.threads)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    torch.set_grad_enabled(False)

    tokenizer = AutoTokenizer.from_pretrained(str(model), use_fast=True)
    vocab_size = len(tokenizer)
    # The engine configuration is explicit and recorded, not inherited from
    # ``mini_vllm/config.py`` and then forgotten.  ``benchmarks/bench_gate.py:219-230``
    # builds the timed server from the same eight keys, so a key that drifts here
    # (or a default that flips upstream) is visible in the payload and caught by
    # ``tests/test_accuracy_engine_config_parity.py``.
    engine_config = {
        "device": "cpu",
        "dtype": "float32",
        "max_model_len": 2048,
        "max_num_seqs": 16,
        "max_num_batched_tokens": 2048,
        "kvcache_block_size": 32,
        "num_kvcache_blocks": 256,
        "enforce_eager": True,
        # Explicit False, never inherited: ``mini_vllm/config.py:47`` defaults
        # this to True, while every timed case runs cache-off (``scripts/run_gate.py``
        # appends ``--no-prefix-cache`` to the ``BenchServer`` command and the
        # comparison records ``config.prefix_cache: false``).  Left implicit, the
        # 12/12 certificate described an engine the perf gate never timed.
        "enable_prefix_caching": False,
    }
    engine = LLMEngine(str(model), **engine_config)

    started = time.perf_counter()

    # The certificate is a shape matrix, not a twelve-call batch-1 loop.
    # ``perf_index`` is the cube root of three case ratios and the two decode
    # limbs are timed at different depths: ``decode_b1`` is one lane,
    # ``decode_b8`` is eight.  The old loop issued one ``generate()`` per golden
    # case -- twelve batch-1 calls -- so the eight-deep decode path (the dense
    # mirror's slice read in ``mini_vllm/layers/attention.py``) was never
    # certified at all, and a lane-local fault there could still earn 12/12 and
    # fold to ``perf_index`` 1.03.
    #
    # L1  one batch-12 call over the twelve frozen prompts (ragged: the first
    #     end-to-end exercise of the masked/paged-gather decode branch)
    # L2  three batch-1 anchors -- the batch-1 ``_cache_view`` branch keeps a
    #     certificate, and each anchor is also compared with its L1 row
    # L3  eight batch-1 references over the timed ``decode_b8`` prompts
    # L4  one batch-8 call over those same eight prompts, compared lane by lane
    #     against L3 -- the only shape in which decode is mirror-live here
    #     (8 == mirror_seqs, uniform 128-token prompts, 128 + 16 <= stride 160)
    acc_cases = golden["accuracy_cases"]
    case_ids = [case["id"] for case in acc_cases]
    case_prompts = [list(case["prompt_token_ids"]) for case in acc_cases]
    case_expected = [list(case["expected_token_ids"]) for case in acc_cases]
    case_budgets = [len(expected) for expected in case_expected]
    MIRROR_PROMPTS = [list(prompt) for prompt in golden["perf_cases"]["decode_b8"]["prompt_token_ids"]]
    MIRROR_BATCH = len(MIRROR_PROMPTS)
    MIRROR_MAX_NEW = max(case_budgets)
    MIRROR_IDS = [f"b8-{index + 1:02d}" for index in range(MIRROR_BATCH)]
    ANCHOR_INDICES = (0, 3, 1)

    generate_calls = 0
    try:
        frozen_actual = generate_batch(engine, case_prompts, case_budgets)
        generate_calls += 1
        scored = score_lanes(
            case_ids,
            [case["prompt"] for case in acc_cases],
            case_expected,
            frozen_actual,
            vocab_size,
        )

        anchors = []
        for index in ANCHOR_INDICES:
            actual = generate_batch(engine, [case_prompts[index]], [case_budgets[index]])
            generate_calls += 1
            mismatch = first_mismatch(case_expected[index], actual[0])
            anchors.append(
                {
                    "id": case_ids[index],
                    "batch_size": 1,
                    "exact": mismatch is None,
                    "first_mismatch": mismatch,
                    "same_as_batch12": first_mismatch(frozen_actual[index], actual[0]) is None,
                    "unchecked_tail_tokens": max(0, len(actual[0]) - case_budgets[index]),
                }
            )

        mirror_refs = []
        for prompt in MIRROR_PROMPTS:
            mirror_refs.append(generate_batch(engine, [prompt], [MIRROR_MAX_NEW])[0])
            generate_calls += 1

        geometry_before = mirror_geometry(engine)
        mirror_actual = generate_batch(
            engine, MIRROR_PROMPTS, [MIRROR_MAX_NEW] * MIRROR_BATCH
        )
        generate_calls += 1
        geometry_after = mirror_geometry(engine)

        lane_check = compare_mirror_lanes(mirror_refs, mirror_actual, MIRROR_IDS)
        witness = mirror_witness(
            rows=geometry_after["rows"],
            stride=geometry_after["stride"],
            batch=MIRROR_BATCH,
            prompt_len=len(MIRROR_PROMPTS[0]),
            max_new=MIRROR_MAX_NEW,
            steps_before=geometry_before["step"],
            steps_after=geometry_after["step"],
        )
        mirror_live = bool(witness["mirror_live"])
        mirror_passed = bool(mirror_live and lane_check["passed"])

        for row in scored["cases"]:
            print(f"{row['id']}: {'exact' if row['exact'] else 'MISMATCH at ' + str(row['first_mismatch'])}")
        for anchor in anchors:
            print(
                f"{anchor['id']} [batch-1 anchor]: "
                f"{'exact' if anchor['exact'] else 'MISMATCH at ' + str(anchor['first_mismatch'])}"
                f"{'' if anchor['same_as_batch12'] else ', differs from the batch-12 row'}"
            )
        for lane in lane_check["lanes"]:
            print(
                f"{lane['case']} [batch-8 lane {lane['lane']}]: "
                f"{'exact' if lane['exact'] else 'MISMATCH at ' + str(lane['first_mismatch'])}"
            )
        if not mirror_passed:
            print(
                "mirror: FAIL "
                f"({witness['reason'] or lane_check['first_bad']}, "
                f"planned_steps={witness['planned_steps']} "
                f"expected>={MIRROR_MAX_NEW})"
            )
        else:
            print(
                f"mirror: live rows={witness['rows']} stride={witness['stride']} "
                f"planned_steps={witness['planned_steps']}"
            )
    finally:
        engine.exit()

    total = scored["total"]
    exact = scored["exact"]
    cases = scored["cases"]
    invalid = scored["invalid"]
    agreement = scored["matched"] / scored["denom"] if scored["denom"] else 0.0
    anchors_ok = all(anchor["exact"] and anchor["same_as_batch12"] for anchor in anchors)
    unchecked_tail = (
        scored["tail"]
        + sum(anchor["unchecked_tail_tokens"] for anchor in anchors)
        + sum(max(0, len(tokens) - MIRROR_MAX_NEW) for tokens in mirror_refs)
        + sum(max(0, len(tokens) - MIRROR_MAX_NEW) for tokens in mirror_actual)
    )
    if ARGS.allow_approx:
        passed = exact >= ARGS.min_exact and agreement >= ARGS.min_token_agreement and not invalid
    else:
        core = exact == total and agreement == 1.0 and not invalid
        # A batch that read the mirror is certified lane by lane; a batch that
        # could not prove it read the mirror fails closed instead of passing as a
        # second paged-gather test (``mirror_witness`` -> ``mirror_not_live``).
        passed = bool(core and anchors_ok and mirror_passed and unchecked_tail == 0)

    batch_plan = {
        "max_batch_size": len(case_prompts),
        "generate_calls": generate_calls,
        "unchecked_tail_tokens": unchecked_tail,
        "timed_path_untouched": True,
        "batches": [
            {
                "name": "frozen12",
                "batch_size": len(case_prompts),
                "generate_calls": 1,
                "prompt_lengths": [len(prompt) for prompt in case_prompts],
                "mirror_live": False,
                "unchecked_tail_tokens": scored["tail"],
            },
            {
                "name": "batch1_anchors",
                "batch_size": 1,
                "generate_calls": len(ANCHOR_INDICES),
                "prompt_lengths": [len(case_prompts[index]) for index in ANCHOR_INDICES],
                "mirror_live": False,
                "unchecked_tail_tokens": sum(
                    anchor["unchecked_tail_tokens"] for anchor in anchors
                ),
            },
            {
                "name": "mirror8_refs",
                "batch_size": 1,
                "generate_calls": MIRROR_BATCH,
                "prompt_lengths": [len(prompt) for prompt in MIRROR_PROMPTS],
                "mirror_live": False,
                "unchecked_tail_tokens": sum(
                    max(0, len(tokens) - MIRROR_MAX_NEW) for tokens in mirror_refs
                ),
            },
            {
                "name": "mirror8",
                "batch_size": MIRROR_BATCH,
                "generate_calls": 1,
                "prompt_lengths": [len(prompt) for prompt in MIRROR_PROMPTS],
                "mirror_live": mirror_live,
                "unchecked_tail_tokens": sum(
                    max(0, len(tokens) - MIRROR_MAX_NEW) for tokens in mirror_actual
                ),
            },
        ],
    }
    mirror_check = {
        "rows": witness["rows"],
        "stride": witness["stride"],
        "batch": MIRROR_BATCH,
        "prompt_tokens": len(MIRROR_PROMPTS[0]),
        "max_tokens": MIRROR_MAX_NEW,
        "steps_before": geometry_before["step"],
        "steps_after": geometry_after["step"],
        "planned_steps": witness["planned_steps"],
        "expected_steps": MIRROR_MAX_NEW,
        "mirror_live": mirror_live,
        "reason": witness["reason"],
        "lanes": lane_check["lanes"],
        "first_bad": lane_check["first_bad"],
        "passed": mirror_passed,
    }

    payload = {
        "schema_version": 1,
        "kind": "accuracy",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "duration_s": time.perf_counter() - started,
        "repo": str(REPO),
        "git_commit": git("rev-parse", "HEAD"),
        "git_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain")),
        "model": str(model),
        "model_sha256": actual_model,
        "golden_sha256": sha256_file(Path(ARGS.golden)),
        "mode": "approx" if ARGS.allow_approx else "exact",
        # What the verdict was measured on.  Until this key existed the payload
        # named the model and both hashes but never the engine, so a certificate
        # for a cache-ON engine could sit in the archive beside a cache-OFF timed
        # run and nothing could tell them apart.
        "engine_config": dict(engine_config),
        # The batch shape the verdict was measured at.  A batch-1 certificate
        # said nothing about the eight-deep decode the b8 limb is timed on.
        "batch_size": len(case_prompts),
        "generate_calls": generate_calls,
        "unchecked_tail_tokens": unchecked_tail,
        "timed_path_untouched": True,
        "batch_plan": batch_plan,
        "anchors": anchors,
        "mirror_check": mirror_check,
        "exact": exact,
        "total": total,
        "token_agreement": agreement,
        "invalid_token_ids": invalid,
        "passed": passed,
        "cases": cases,
    }
    out = Path(ARGS.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(
        f"{'PASS' if passed else 'FAIL'}: exact={exact}/{total}, "
        f"token_agreement={agreement:.4f}, invalid={len(invalid)}, "
        f"batch_size={len(case_prompts)}, generate_calls={generate_calls}, "
        f"mirror='{'live' if mirror_live else 'not-live'}', "
        f"unchecked_tail_tokens={unchecked_tail} -> {out}"
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
