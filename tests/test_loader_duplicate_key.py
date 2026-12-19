"""One destination slot, one write: a duplicate key must repeat its value.

``load_model`` already refuses two *names* that reach one storage through a tied
alias.  The same rule has a second, unguarded shape: a split checkpoint that
lists the *same* key in two shard files.  ``plan`` then holds two entries for one
``(parameter, shard)`` slot, both loaders ``copy_`` into it, and safetensors file
order decides which copy survives -- the other tensor is discarded at exit code
0.  A hand-merged or re-sharded export that duplicates one projection, or
``lm_head.weight`` in the tied topology, hits exactly this.

``load_model`` therefore records the filled destination *slots* keyed on
``(data_ptr, shard_id)`` instead of ``data_ptr`` alone.  Two names sharing one
storage are still the pointer-keyed tied-alias rule; the same name arriving from
two shard files is now one slot filled twice, which is refused with both file
names, the key and the mismatch magnitude.  The legal packed load
(``q``/``k``/``v`` of ``qkv_proj`` are distinct shard ids in one storage) maps to
distinct slots and is unaffected.
"""

import json
import os
import shutil

import pytest
import torch
from safetensors import safe_open
from safetensors.torch import save_file
from transformers import AutoConfig

from mini_vllm.models.qwen3 import Qwen3ForCausalLM
from mini_vllm.utils.loader import load_model

from tests.tiny_model import build_tiny_model

DUP = "model.layers.0.mlp.down_proj.weight"
DUP_PACKED = "model.layers.0.self_attn.q_proj.weight"
FIRST = "model-00001-of-00002.safetensors"
SECOND = "model-00002-of-00002.safetensors"


def _tensors(dest: str) -> tuple[str, dict]:
    """Build a tiny Qwen3 checkpoint and read every tensor back out of it."""
    src = build_tiny_model(os.path.join(dest, "src"))
    with safe_open(os.path.join(src, "model.safetensors"), "pt", "cpu") as f:
        tensors = {key: f.get_tensor(key) for key in f.keys()}
    return src, tensors


def _split_checkpoint(dest: str, duplicate: str | None = None, delta=None) -> tuple[str, dict]:
    """Two shard files; ``duplicate`` is listed in both, the second copy offset."""
    src, tensors = _tensors(dest)
    out = os.path.join(dest, "ckpt")
    os.makedirs(out, exist_ok=True)
    shutil.copy(os.path.join(src, "config.json"), os.path.join(out, "config.json"))
    keys = sorted(k for k in tensors if k != duplicate)
    half = len(keys) // 2
    first = {k: tensors[k] for k in keys[:half]}
    second = {k: tensors[k] for k in keys[half:]}
    if duplicate is not None:
        first[duplicate] = tensors[duplicate]
        second[duplicate] = (
            tensors[duplicate].clone() if delta is None
            else tensors[duplicate] + delta
        )
    save_file(first, os.path.join(out, FIRST))
    save_file(second, os.path.join(out, SECOND))
    return out, tensors


def _model(path: str) -> Qwen3ForCausalLM:
    return Qwen3ForCausalLM(AutoConfig.from_pretrained(path))


def test_duplicate_key_with_a_different_value_is_refused(tmp_path):
    path, tensors = _split_checkpoint(str(tmp_path), duplicate=DUP, delta=9.0)
    model = _model(path)
    with pytest.raises(ValueError) as excinfo:
        load_model(model, path)

    message = str(excinfo.value)
    assert DUP in message, message
    assert FIRST in message, f"the first shard is not named: {message}"
    assert SECOND in message, f"the duplicate shard is not named: {message}"
    assert "mismatch at the largest element: 9" in message, message
    # Nothing may be written once the ambiguity is detected: if the first copy
    # had been applied and the second had won, this is the value a silent load
    # would have left behind.
    assert not torch.equal(model.model.layers[0].mlp.down_proj.weight,
                           tensors[DUP] + 9.0)


def test_duplicate_packed_key_with_a_different_value_is_refused(tmp_path):
    """The same rule must cover a packed shard, not only a plain parameter."""
    path, _ = _split_checkpoint(str(tmp_path), duplicate=DUP_PACKED, delta=1.0)
    model = _model(path)
    with pytest.raises(ValueError) as excinfo:
        load_model(model, path)
    message = str(excinfo.value)
    assert DUP_PACKED in message, message
    assert FIRST in message and SECOND in message, message


def test_duplicate_key_with_the_same_value_still_loads(tmp_path):
    path, tensors = _split_checkpoint(str(tmp_path), duplicate=DUP)
    model = _model(path)
    load_model(model, path)
    assert torch.equal(model.model.layers[0].mlp.down_proj.weight, tensors[DUP])


def test_legitimate_two_shard_checkpoint_still_loads(tmp_path):
    """GREEN: an ordinary split checkpoint has no duplicate and must be untouched."""
    path, tensors = _split_checkpoint(str(tmp_path))
    model = _model(path)
    load_model(model, path)
    for name, param in model.named_parameters():
        if name in tensors:
            assert torch.equal(param, tensors[name]), name
    # The packed projections arrived from two different files, one shard each.
    qkv = model.model.layers[0].self_attn.qkv_proj.weight
    assert torch.equal(qkv[:64], tensors["model.layers.0.self_attn.q_proj.weight"])
    assert torch.equal(qkv[64:96], tensors["model.layers.0.self_attn.k_proj.weight"])
    assert torch.equal(qkv[96:], tensors["model.layers.0.self_attn.v_proj.weight"])


def test_single_file_checkpoint_still_loads(tmp_path):
    """GREEN: the common one-file topology, including the shipped tied weights."""
    src, tensors = _tensors(str(tmp_path))
    model = _model(src)
    load_model(model, src)
    for name, param in model.named_parameters():
        if name in tensors:
            assert torch.equal(param, tensors[name]), name
