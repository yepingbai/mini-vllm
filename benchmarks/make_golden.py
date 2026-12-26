"""Build the frozen golden dataset used by the accuracy and performance gates.

The dataset is intentionally small and fixed: 12 greedy prompts for exact-output
checking, plus three token-ID workloads for the performance gate.  Token IDs (not
just text) are stored so a tokenizer update cannot silently move the goalposts.

Run this only when intentionally re-baselining (TL approval required)::

    python benchmarks/make_golden.py --repo . \
        --model /data/home/lucasbai/models/Qwen3-0.6B \
        --out benchmarks/golden/golden.json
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

REPO_ROOT = Path(__file__).resolve().parent.parent

ACCURACY_PROMPTS = [
    "The capital of France is",
    "def fibonacci(n):\n    if n <= 1:\n        return n\n    return",
    "2 + 2 =",
    "用一句话解释什么是 KV cache：",
    "机器学习的核心是",
    "Write a haiku about autumn:\n",
    "The quick brown fox jumps over the",
    "SELECT name FROM users WHERE age >",
    "春眠不觉晓，",
    "Explain paged attention in one sentence:",
    "1, 1, 2, 3, 5, 8,",
    "The opposite of hot is",
]

#: Fixed decode lengths for the gate. 16 keeps a cycle inside ~15 s/case while
#: still averaging over enough steps to expose per-step overhead.
ACCURACY_MAX_NEW = 16
PERF_OUT = 16


def sha256_file(path: Path, chunk_mb: int = 8) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_mb * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def git_commit(repo: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):  # pragma: no cover
        return "unknown"


def tokenize(tokenizer, text: str) -> list[int]:
    return list(tokenizer.encode(text, add_special_tokens=False))


def build_perf_cases(tokenizer) -> dict:
    """Eight distinct 128-token chunks + one 512-token prefill prompt.

    Using distinct chunks avoids prefix-cache sharing inside decode_b8; the same
    prompt repeated eight times would turn decode into a prefix-cache benchmark.
    """
    corpus = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    ids = tokenize(tokenizer, corpus)
    if len(ids) < 8 * 128 + 512:
        raise SystemExit(f"README is too short to build perf prompts: {len(ids)} tokens")
    chunks = [ids[i * 128 : (i + 1) * 128] for i in range(8)]
    return {
        "decode_b1": {"prompt_token_ids": chunks[0]},
        "decode_b8": {"prompt_token_ids": chunks},
        "prefill_512": {"prompt_token_ids": ids[0:512]},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=str(REPO_ROOT))
    parser.add_argument("--model", default=os.environ.get("MINI_VLLM_BENCH_MODEL", ""))
    parser.add_argument("--out", default=str(REPO_ROOT / "benchmarks/golden/golden.json"))
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    if not args.model:
        raise SystemExit("--model or MINI_VLLM_BENCH_MODEL is required")
    model = Path(args.model)
    out = Path(args.out)
    if out.exists() and not args.force:
        raise SystemExit(f"{out} exists; pass --force to re-baseline")

    os.environ.setdefault("OMP_NUM_THREADS", str(args.threads))
    os.environ.setdefault("MKL_NUM_THREADS", str(args.threads))

    repo = Path(args.repo).resolve()
    sys.path.insert(0, str(repo))
    import torch
    from transformers import AutoTokenizer

    from mini_vllm import LLMEngine, SamplingParams

    torch.set_num_threads(args.threads)
    tokenizer = AutoTokenizer.from_pretrained(model, use_fast=True)
    perf_cases = build_perf_cases(tokenizer)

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
    cases = []
    try:
        for index, prompt in enumerate(ACCURACY_PROMPTS, 1):
            token_ids = tokenize(tokenizer, prompt)
            result = engine.generate(
                [token_ids],
                SamplingParams(temperature=0.0, max_tokens=ACCURACY_MAX_NEW, ignore_eos=True),
                use_tqdm=False,
            )[0]
            cases.append(
                {
                    "id": f"acc-{index:02d}",
                    "prompt": prompt,
                    "prompt_token_ids": token_ids,
                    "expected_token_ids": result["token_ids"],
                }
            )
            print(f"[{index:02d}/{len(ACCURACY_PROMPTS)}] {prompt!r} -> {result['token_ids']}")
    finally:
        engine.exit()

    model_file = model / "model.safetensors"
    payload = {
        "schema_version": 1,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "model": {
            "path": str(model),
            "model_sha256": sha256_file(model_file),
            "config_sha256": sha256_file(model / "config.json"),
            "tokenizer_sha256": sha256_file(model / "tokenizer.json"),
        },
        "generation": {
            "dtype": "float32",
            "temperature": 0.0,
            "ignore_eos": True,
            "max_new_tokens": ACCURACY_MAX_NEW,
            "git_commit": git_commit(repo),
        },
        "accuracy_cases": cases,
        "perf_cases": perf_cases,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
