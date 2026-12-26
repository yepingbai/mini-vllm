"""``dtype="auto"`` may not resolve to a precision narrower than fp32.

``RELEASE_STANDARD.md`` pins the default path as fp32 greedy and allows a
low-precision path only behind an explicit switch (G2 at :26, :108, :110,
:116).  Nothing enforced that at the config level: ``--dtype`` defaults to
``"auto"`` (``mini_vllm/server/cli.py:23``), ``auto`` takes whatever the
checkpoint declares (``mini_vllm/config.py:_checkpoint_dtype``), and the shipped
Qwen3-0.6B checkpoint declares ``torch_dtype: bfloat16``.  So the default engine
built every weight in bf16 with no switch flipped:

    Config(model="/data/home/lucasbai/models/Qwen3-0.6B").dtype -> torch.bfloat16

The gate never saw it because both benchmark entry points pass the literal
``float32`` (``benchmarks/check_accuracy.py:110``, ``benchmarks/bench_gate.py:350``),
which is exactly why the timed path stayed clean while a library or CLI user got
a lower-precision model.  The clamp is scoped to the ``auto`` branch: an explicit
``dtype="bfloat16"`` still resolves to bfloat16, so the documented opt-in keeps
working.
"""

import json
import os

import pytest
import torch

from mini_vllm.config import Config
from tests.tiny_model import build_tiny_model


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    return build_tiny_model(str(tmp_path_factory.mktemp("auto-dtype-model")))


def _config(model_dir, **overrides):
    values = dict(
        max_model_len=64,
        kvcache_block_size=16,
        max_num_seqs=1,
        num_kvcache_blocks=4,
    )
    values.update(overrides)
    return Config(model=model_dir, **values)


def _declaring(model_dir, tmp_path, **fields):
    """A copy of the tiny checkpoint whose config.json declares ``fields``."""
    dest = tmp_path / "model"
    dest.mkdir()
    for name in os.listdir(model_dir):
        source = os.path.join(model_dir, name)
        if name == "config.json" or os.path.isdir(source):
            continue
        os.link(source, dest / name)
    with open(os.path.join(model_dir, "config.json")) as f:
        config = json.load(f)
    config.pop("dtype", None)
    config.pop("torch_dtype", None)
    config.update(fields)
    with open(dest / "config.json", "w") as f:
        json.dump(config, f)
    return str(dest)


@pytest.mark.parametrize("declared", ["bfloat16", "float16"])
def test_auto_over_a_narrow_checkpoint_resolves_to_fp32(model_dir, tmp_path, declared):
    # Red on HEAD: the same call returns the declared 2-byte dtype, so the
    # default engine runs a path §3.3 says needs an explicit switch.
    model = _declaring(model_dir, tmp_path, dtype=declared)
    config = _config(model)
    assert config.dtype is torch.float32


def test_auto_never_resolves_narrower_than_fp32(model_dir, tmp_path):
    # Stated without naming a literal, so a future clamp to some other numeric
    # type cannot pass by accident.
    model = _declaring(model_dir, tmp_path, torch_dtype="bfloat16")
    assert _config(model).dtype.itemsize >= torch.float32.itemsize


def test_an_explicit_dtype_is_still_the_switch(model_dir, tmp_path):
    # The clamp must not become a blanket ban: §3.3's opt-in is the switch, and
    # it is spelled by the caller, not inferred from the checkpoint.
    model = _declaring(model_dir, tmp_path, torch_dtype="bfloat16")
    assert _config(model, dtype="bfloat16").dtype is torch.bfloat16
    assert _config(model, dtype="float32").dtype is torch.float32
