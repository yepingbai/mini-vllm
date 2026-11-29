"""Build tiny random checkpoints plus a toy tokenizer for the tests.

The checkpoints are real transformers models saved with safetensors, so the
engine's loader and the transformers reference implementation load exactly the
same weights. Everything runs on CPU in a fraction of a second.
"""

import torch
from tokenizers import Tokenizer, models, pre_tokenizers
from transformers import (
    LlamaConfig,
    LlamaForCausalLM,
    PreTrainedTokenizerFast,
    Qwen3Config,
    Qwen3ForCausalLM,
)

VOCAB = {"<pad>": 0, "<eos>": 1, "<unk>": 2, **{f"w{i}": i for i in range(3, 128)}}

TINY_CONFIG = dict(
    vocab_size=128,
    hidden_size=64,
    intermediate_size=128,
    num_hidden_layers=2,
    num_attention_heads=4,
    num_key_value_heads=2,
    head_dim=16,
    max_position_embeddings=256,
    rms_norm_eps=1e-6,
    rope_theta=10000.0,
    tie_word_embeddings=False,
    attention_bias=False,
)


def build_tokenizer(dest: str) -> PreTrainedTokenizerFast:
    backend = Tokenizer(models.WordLevel(vocab=VOCAB, unk_token="<unk>"))
    backend.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=backend,
        unk_token="<unk>",
        eos_token="<eos>",
        pad_token="<pad>",
    )
    tokenizer.save_pretrained(dest)
    return tokenizer


def build_tiny_model(dest: str, seed: int = 0, **overrides) -> str:
    torch.manual_seed(seed)
    config = Qwen3Config(**{**TINY_CONFIG, **overrides})
    config.architectures = ["Qwen3ForCausalLM"]
    model = Qwen3ForCausalLM(config)
    model.save_pretrained(dest)
    build_tokenizer(dest)
    return dest


def build_tiny_llama(dest: str, seed: int = 0, **overrides) -> str:
    """Same geometry as the tiny Qwen3, but without qk-norm (Llama weights)."""
    torch.manual_seed(seed)
    values = {**TINY_CONFIG, **overrides}
    values.pop("attention_bias", None)  # LlamaConfig has no such flag
    config = LlamaConfig(**values)
    config.architectures = ["LlamaForCausalLM"]
    model = LlamaForCausalLM(config)
    model.save_pretrained(dest)
    build_tokenizer(dest)
    return dest


def decode_to_ids(tokenizer, text: str) -> list[int]:
    """Encode text and strip the BOS/special tokens the toy tokenizer may add."""
    return tokenizer.encode(text)


if __name__ == "__main__":  # manual smoke check
    import sys

    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/tiny-qwen3"
    if len(sys.argv) > 2 and sys.argv[2] == "llama":
        build_tiny_llama(path)
    else:
        build_tiny_model(path)
    tok = build_tokenizer(path)
    print("built", path, tok.encode("w3 w4 w5"))
