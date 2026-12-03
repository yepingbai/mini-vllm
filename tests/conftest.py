import os
import sys
from pathlib import Path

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


@pytest.fixture(autouse=True)
def _no_live_gate_archive(monkeypatch):
    """Keep every test off the real ``benchmarks/results/gates/`` archive.

    ``prelease_publish.unrecorded_gate_dir`` reads that directory, and the
    tests that drive its ``main()`` stub everything *except* the archive, so
    they were green only because this checkout happens to contain no orphan
    gate dir.  A full-suite run taken between a gate and ``record_ledger.py``
    -- the exact state the guard exists for -- would have flipped them.  Point
    the constant at a path that does not exist; the tests that assert on the
    guard build their own archive and re-patch it.
    """
    from scripts import prelease_publish as pp

    monkeypatch.setattr(pp, "GATES", Path("/nonexistent/dsh-tests/gates"))
