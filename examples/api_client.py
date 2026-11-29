"""Talk to a running mini-vllm server with the plain OpenAI wire format.

Start the server first:

    mini-vllm serve --model /path/to/Qwen3-0.6B --port 8000

Then:

    python examples/api_client.py --base-url http://127.0.0.1:8000
    python examples/api_client.py --stream

The same endpoints work with the official ``openai`` client:

    from openai import OpenAI
    client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="not-needed")
    print(client.chat.completions.create(
        model="Qwen3-0.6B",
        messages=[{"role": "user", "content": "Hello"}],
    ).choices[0].message.content)
"""

import argparse
import json
import sys

import requests


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--model", default=None, help="default: first entry of /v1/models")
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--stream", action="store_true")
    parser.add_argument("--prompt", default="Paged attention in one sentence:")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    headers = {"Content-Type": "application/json"}
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"

    model = args.model
    if model is None:
        models = requests.get(f"{base}/v1/models", headers=headers, timeout=30).json()["data"]
        model = models[0]["id"]
    print(f"model: {model}\n")

    # ---- chat completion -----------------------------------------------------
    chat = requests.post(
        f"{base}/v1/chat/completions",
        headers=headers,
        json={
            "model": model,
            "messages": [{"role": "user", "content": args.prompt}],
            "max_tokens": 64,
            "temperature": 0.7,
        },
        timeout=300,
    )
    chat.raise_for_status()
    body = chat.json()
    print("chat:", body["choices"][0]["message"]["content"])
    print("usage:", body["usage"], "\n")

    # ---- text completion, streaming ------------------------------------------
    payload = {
        "model": model,
        "prompt": args.prompt,
        "max_tokens": 64,
        "temperature": 0.7,
        "stop": ["\n\n"],
    }
    if args.stream:
        payload["stream"] = True
        print("completion (streaming): ", end="", flush=True)
        text = []
        with requests.post(f"{base}/v1/completions", headers=headers, json=payload, stream=True, timeout=300) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data = line[len("data: ") :]
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                piece = chunk["choices"][0]["text"]
                if piece:
                    text.append(piece)
                    print(piece, end="", flush=True)
        print()
    else:
        completion = requests.post(f"{base}/v1/completions", headers=headers, json=payload, timeout=300).json()
        choice = completion["choices"][0]
        print("completion:", choice["text"])
        print("finish_reason:", choice["finish_reason"])

    print("\nmetrics excerpt:")
    for line in requests.get(f"{base}/metrics", timeout=30).text.splitlines():
        if line.startswith("mini_vllm_generation_tokens_total"):
            print(" ", line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
