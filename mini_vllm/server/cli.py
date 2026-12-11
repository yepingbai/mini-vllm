"""``mini-vllm`` command line interface.

    mini-vllm serve   --model /path/to/Qwen3-0.6B --port 8000
    mini-vllm generate --model /path/to/Qwen3-0.6B --prompt "Hello"
"""

import argparse
import logging
import sys

from mini_vllm import __version__


def _add_engine_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("engine")
    group.add_argument("--max-model-len", type=int, default=None, help="default: the model's limit")
    group.add_argument("--max-num-seqs", type=int, default=512)
    group.add_argument("--max-num-batched-tokens", type=int, default=16384)
    group.add_argument("--gpu-memory-utilization", type=float, default=0.9)
    group.add_argument("--tensor-parallel-size", type=int, default=1)
    group.add_argument("--enforce-eager", action="store_true", help="disable CUDA graphs")
    group.add_argument("--device", default="auto", help="auto | cuda | cpu")
    group.add_argument("--dtype", default="auto", help="auto | float16 | bfloat16 | float32")
    group.add_argument("--kvcache-block-size", type=int, default=256)
    group.add_argument("--num-kvcache-blocks", type=int, default=-1, help="default: derived from memory")
    group.add_argument("--no-prefix-caching", action="store_true")
    group.add_argument("--seed", type=int, default=0)


def _engine_kwargs(args) -> dict:
    return {
        "max_model_len": args.max_model_len,
        "max_num_seqs": args.max_num_seqs,
        "max_num_batched_tokens": args.max_num_batched_tokens,
        "gpu_memory_utilization": args.gpu_memory_utilization,
        "tensor_parallel_size": args.tensor_parallel_size,
        "enforce_eager": args.enforce_eager,
        "device": args.device,
        "dtype": args.dtype,
        "kvcache_block_size": args.kvcache_block_size,
        "num_kvcache_blocks": args.num_kvcache_blocks,
        "enable_prefix_caching": not args.no_prefix_caching,
        "seed": args.seed,
    }


def _port(value: str) -> int:
    """argparse ``type=`` for --port: 0 is legal (ephemeral), 1..65535 is a real TCP port."""
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid port {value!r}: expected an integer in 0..65535"
        ) from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(
            f"port must be in 0..65535 (0 = ephemeral), got {port}"
        )
    return port


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mini-vllm", description="A minimal vLLM-style engine")
    parser.add_argument("--version", action="version", version=f"mini-vllm {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve = subparsers.add_parser("serve", help="start the OpenAI-compatible API server")
    serve.add_argument("--model", required=True, help="local path to a HF checkpoint directory")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=_port, default=8000)
    serve.add_argument("--served-model-name", default=None)
    serve.add_argument("--api-key", default=None, help="if set, require 'Authorization: Bearer <key>'")
    serve.add_argument(
        "--default-max-tokens",
        type=int,
        default=256,
        help="max_tokens used when the request omits it (OpenAI defaults to 16)",
    )
    serve.add_argument("--log-level", default="info")
    _add_engine_args(serve)

    generate = subparsers.add_parser("generate", help="offline batch generation")
    generate.add_argument("--model", required=True)
    generate.add_argument("--prompt", action="append", required=True, help="repeat for a batch")
    generate.add_argument("--max-tokens", type=int, default=128)
    generate.add_argument("--temperature", type=float, default=0.6)
    generate.add_argument("--top-p", type=float, default=1.0)
    generate.add_argument("--top-k", type=int, default=-1)
    generate.add_argument("--repetition-penalty", type=float, default=1.0, help=">1 discourages repeats")
    generate.add_argument("--ignore-eos", action="store_true", help="always generate max_tokens")
    _add_engine_args(generate)
    return parser


def _serve(args) -> int:
    import uvicorn
    from transformers import AutoTokenizer

    from mini_vllm.engine.async_engine import AsyncLLMEngine
    from mini_vllm.server.api_server import create_app

    engine = AsyncLLMEngine(args.model, **_engine_kwargs(args))
    # The server keeps its own tokenizer: the engine's copy belongs to the
    # engine thread, and chat templates/tokenize calls must not race it.
    tokenizer = AutoTokenizer.from_pretrained(args.model, use_fast=True)
    served_model_name = args.served_model_name or engine.config.served_model_name
    app = create_app(
        engine,
        tokenizer,
        served_model_name=served_model_name,
        api_key=args.api_key,
        default_max_tokens=args.default_max_tokens,
    )
    logging.getLogger(__name__).info(
        "serving %s on http://%s:%d (OpenAI-compatible)", served_model_name, args.host, args.port
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)
    return 0


def _generate(args) -> int:
    from mini_vllm import LLM, SamplingParams

    llm = LLM(args.model, **_engine_kwargs(args))
    params = SamplingParams(
        temperature=args.temperature,
        top_p=args.top_p,
        top_k=args.top_k,
        repetition_penalty=args.repetition_penalty,
        ignore_eos=args.ignore_eos,
        max_tokens=args.max_tokens,
    )
    outputs = llm.generate(args.prompt, params, use_tqdm=False)
    for prompt, output in zip(args.prompt, outputs):
        print(f"### prompt: {prompt!r}")
        print(output["text"])
        print(f"--- finish_reason={output['finish_reason']} tokens={len(output['token_ids'])}\n")
    llm.exit()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, getattr(args, "log_level", "info").upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
    if args.command == "serve":
        return _serve(args)
    return _generate(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
