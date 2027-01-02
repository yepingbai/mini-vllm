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
    finally:
        engine.exit()

    total = len(cases)
    agreement = matched_tokens / total_tokens if total_tokens else 0.0
    if ARGS.allow_approx:
        passed = exact >= ARGS.min_exact and agreement >= ARGS.min_token_agreement and not invalid
    else:
        passed = exact == total and agreement == 1.0 and not invalid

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
        f"token_agreement={agreement:.4f}, invalid={len(invalid)} -> {out}"
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
