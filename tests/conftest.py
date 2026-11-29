import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.tiny_model import build_tiny_llama, build_tiny_model, build_tokenizer  # noqa: E402


@pytest.fixture(scope="session")
def tiny_model(tmp_path_factory) -> str:
    """A tiny randomly-initialised Qwen3 checkpoint plus its toy tokenizer."""
    path = tmp_path_factory.mktemp("tiny-qwen3")
    build_tiny_model(str(path))
    build_tokenizer(str(path))
    return str(path)


@pytest.fixture(scope="session")
def tiny_llama(tmp_path_factory) -> str:
    """A tiny random Llama checkpoint (same geometry, no qk-norm)."""
    path = tmp_path_factory.mktemp("tiny-llama")
    build_tiny_llama(str(path))
    return str(path)


@pytest.fixture(scope="session")
def tokenizer(tiny_model):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(tiny_model)


@pytest.fixture(scope="session")
def prompt_ids(tokenizer) -> list[int]:
    return tokenizer.encode("w3 w4 w5 w6 w7 w8 w9 w10 w11 w12", add_special_tokens=False)
