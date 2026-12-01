"""Compare a checkout against the frozen golden token IDs.

Usage::

    python benchmarks/check_accuracy.py --repo . \
        --golden benchmarks/golden/golden.json \
        --out /tmp/accuracy.json

Exit code is 0 only when the gate passes.  Default is exact for every token;
the explicit ``--allow-approx`` mode exists for separately approved numerical
work and still enforces the higher-level thresholds.

Two arms must both pass.  The sequential arm generates each golden case on its
own (batch == 1); the batched arm drives all of them through one request, so it
is the only arm that executes the b>1 attention/runner branch and the only one
that exercises mixed prompt lengths in a single chunked prefill.  Before the
batched arm existed a candidate could break batched decode -- the exact path a
b8 throughput win comes from -- and still score 12/12.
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


def first_mismatch(expected: list[int], actual: list[int]) -> int | None:
    for index, (want, got) in enumerate(zip(expected, actual)):
        if want != got:
            return index
    if len(expected) != len(actual):
        return min(len(expected), len(actual))
    return None


def compare_batched(case: dict, result: dict, vocab_size: int) -> dict:
    """Compare one batched result against its golden single-sequence tokens.

    The batched arm drives every golden prompt through one request, so the
    engine admits them together and the b>1 branch of the attention/runner is
    the one that runs.  Greedy decoding has no cross-sequence dependency, so a
    sequence must produce exactly the tokens it produced alone; the comparison
    stays strict about length (``first_mismatch`` reports the shorter length
    when one list is a prefix of the other).
    """
    expected = list(case["expected_token_ids"])
    actual = [int(tok) for tok in result["token_ids"]]
    mismatch = first_mismatch(expected, actual)
    return {
        "id": case["id"],
        "prompt": case["prompt"],
        "prompt_len": len(case["prompt_token_ids"]),
        "expected_token_ids": expected,
        "actual_token_ids": actual,
        "exact": mismatch is None,
        "first_mismatch": mismatch,
        "invalid_token_ids": [tok for tok in actual if not (0 <= tok < vocab_size)],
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
    engine = LLMEngine(
        str(model),
        device="cpu",
        dtype="float32",
        max_model_len=2048,
        max_num_seqs=16,
        max_num_batched_tokens=2048,
        kvcache_block_size=32,
        num_kvcache_blocks=256,
        enforce_eager=True,
    )

    started = time.perf_counter()
    cases = []
    total_tokens = 0
    matched_tokens = 0
    exact = 0
    invalid = []
    try:
        for case in golden["accuracy_cases"]:
            result = engine.generate(
                [case["prompt_token_ids"]],
                SamplingParams(
                    temperature=0.0,
                    max_tokens=len(case["expected_token_ids"]),
                    ignore_eos=True,
                ),
                use_tqdm=False,
            )[0]
            actual = list(result["token_ids"])
            expected = list(case["expected_token_ids"])
            mismatch = first_mismatch(expected, actual)
            is_exact = mismatch is None
            exact += int(is_exact)
            total_tokens += max(len(expected), len(actual))
            matched_tokens += sum(1 for want, got in zip(expected, actual) if want == got)
            bad = [tok for tok in actual if not (0 <= tok < vocab_size)]
            if bad:
                invalid.append({"id": case["id"], "tokens": bad})
            cases.append(
                {
                    "id": case["id"],
                    "prompt": case["prompt"],
                    "expected_token_ids": expected,
                    "actual_token_ids": actual,
                    "exact": is_exact,
                    "first_mismatch": mismatch,
                }
            )
            print(f"{case['id']}: {'exact' if is_exact else f'MISMATCH at {mismatch}'}")

        # Batched-invariance arm.  Every case above is generated one at a time,
        # so the whole gate only ever runs batch == 1: the b>1 gather/mirror
        # branch of the attention path (and the runner's mirror setup) is never
        # executed, even though b8 throughput is what the perf gate buys.  Run
        # the same cases as ONE batched request and require identical tokens.
        # The prompt lengths are deliberately mixed (4..17), so this also
        # exercises chunked-prefill padding that 12 single-sequence runs cannot
        # reach.  A candidate that speeds up b8 by breaking b>1 attention passes
        # the sequential arm 12/12 and fails here.
        batched_prompts = [list(case["prompt_token_ids"]) for case in golden["accuracy_cases"]]
        batched_max_new = max(len(case["expected_token_ids"]) for case in golden["accuracy_cases"])
        batched_results = engine.generate(
            batched_prompts,
            SamplingParams(
                temperature=0.0,
                max_tokens=batched_max_new,
                ignore_eos=True,
            ),
            use_tqdm=False,
        )
        batched_cases = [
            compare_batched(case, result, vocab_size)
            for case, result in zip(golden["accuracy_cases"], batched_results)
        ]
        for row in batched_cases:
            verdict = "exact" if row["exact"] else f"MISMATCH at {row['first_mismatch']}"
            print(f"{row['id']} (batched): {verdict}")
    finally:
        engine.exit()

    total = len(cases)
    agreement = matched_tokens / total_tokens if total_tokens else 0.0
    batched_total = len(batched_cases)
    batched_exact = sum(1 for row in batched_cases if row["exact"])
    batched_matched = sum(
        1
        for row in batched_cases
        for want, got in zip(row["expected_token_ids"], row["actual_token_ids"])
        if want == got
    )
    batched_tokens = sum(
        max(len(row["expected_token_ids"]), len(row["actual_token_ids"])) for row in batched_cases
    )
    batched_agreement = batched_matched / batched_tokens if batched_tokens else 0.0
    batched_invalid = [{"id": row["id"], "tokens": row["invalid_token_ids"]} for row in batched_cases if row["invalid_token_ids"]]
    if ARGS.allow_approx:
        sequential_passed = exact >= ARGS.min_exact and agreement >= ARGS.min_token_agreement and not invalid
        batched_passed = batched_exact >= ARGS.min_exact and batched_agreement >= ARGS.min_token_agreement and not batched_invalid
    else:
        sequential_passed = exact == total and agreement == 1.0 and not invalid
        batched_passed = batched_exact == batched_total and batched_agreement == 1.0 and not batched_invalid
    passed = sequential_passed and batched_passed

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
        "exact": exact,
        "total": total,
        "token_agreement": agreement,
        "invalid_token_ids": invalid,
        "passed": passed,
        "arms": ["sequential", "batched"],
        "sequential_passed": sequential_passed,
        "batched_passed": batched_passed,
        "batched": {
            "batch_size": batched_total,
            "max_new_tokens": batched_max_new,
            "exact": batched_exact,
            "total": batched_total,
            "token_agreement": batched_agreement,
            "invalid_token_ids": batched_invalid,
            "passed": batched_passed,
            "cases": batched_cases,
        },
        "cases": cases,
    }
    out = Path(ARGS.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(
        f"{'PASS' if passed else 'FAIL'}: exact={exact}/{total}, "
        f"token_agreement={agreement:.4f}, invalid={len(invalid)}, "
        f"batched={batched_exact}/{batched_total} -> {out}"
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
