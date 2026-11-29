"""Offline batch generation with the synchronous engine.

    python examples/offline_generate.py --model /path/to/Qwen3-0.6B
    python examples/offline_generate.py --model ./tiny --device cpu --dtype float32 \
        --prompt "Hello" --prompt "Write a haiku about paged attention"
"""

import argparse
import sys
import time


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="local path to a HF checkpoint")
    parser.add_argument("--prompt", action="append", default=None, help="repeat for a batch")
    parser.add_argument("--max-tokens", type=int, default=128)
    parser.add_argument("--temperature", type=float, default=0.6)
    parser.add_argument("--top-p", type=float, default=1.0)
    parser.add_argument("--top-k", type=int, default=-1)
    parser.add_argument("--repetition-penalty", type=float, default=1.0)
    parser.add_argument("--ignore-eos", action="store_true")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--dtype", default="auto")
    parser.add_argument("--max-model-len", type=int, default=None)
    parser.add_argument("--max-num-batched-tokens", type=int, default=16384)
    parser.add_argument("--kvcache-block-size", type=int, default=256)
    args = parser.parse_args()

    from mini_vllm import LLM, SamplingParams

    prompts = args.prompt or [
        "Paged attention splits the KV cache into fixed-size blocks.",
        "Write a haiku about GPUs.",
    ]

    t0 = time.perf_counter()
    llm = LLM(
        args.model,
        device=args.device,
        dtype=args.dtype,
        max_model_len=args.max_model_len,
        max_num_batched_tokens=args.max_num_batched_tokens,
        kvcache_block_size=args.kvcache_block_size,
        enforce_eager=True,
    )
    print(f"engine ready in {time.perf_counter() - t0:.2f}s")

    params = SamplingParams(
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        top_p=args.top_p,
        top_k=args.top_k,
        repetition_penalty=args.repetition_penalty,
        ignore_eos=args.ignore_eos,
    )
    t0 = time.perf_counter()
    outputs = llm.generate(prompts, params)
    elapsed = time.perf_counter() - t0

    for prompt, output in zip(prompts, outputs):
        print("=" * 72)
        print(f"prompt: {prompt}")
        print(output["text"])
        print(f"[finish_reason={output['finish_reason']}, {len(output['token_ids'])} tokens]")

    generated = sum(len(o["token_ids"]) for o in outputs)
    print(f"\n{generated} tokens in {elapsed:.2f}s ({generated / max(elapsed, 1e-9):.1f} tok/s)")
    llm.exit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
