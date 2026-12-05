"""A packed shard must name a destination the model actually has.

``load_model`` plans the whole checkpoint and validates it before copying.  The
*plain* branch of ``_plan_one`` resolves its parameter there and warns+skips a
tensor no parameter claims; the *packed* branch (``q_proj`` -> ``qkv_proj``)
rewrote the name and returned it **unresolved**, so a checkpoint that declares
one layer too many was only rejected inside the copy loop -- as
``AttributeError: ModuleList has no attribute '2'`` -- with every earlier
parameter already overwritten by checkpoint values (measured: 18 of 19).

A half-loaded model is not recoverable by retrying, and a caller that wraps
``load_model`` in ``except Exception`` (a fallback or a retry around engine
start) serves it.  The packed branch therefore resolves its destination in
phase 1 and raises the loader's own named ``ValueError``: key, source file,
fused projection and missing destination, with zero bytes copied.
"""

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

ORPHAN_LAYER = "model.layers.9"  # the tiny model has fewer layers than this
ORPHAN = f"{ORPHAN_LAYER}.self_attn.q_proj.weight"
ORPHAN_DEST = f"{ORPHAN_LAYER}.self_attn.qkv_proj.weight"
SHARD = "model.safetensors"


def _checkpoint(dest: str, extra: dict | None = None) -> tuple[str, dict]:
    """A tiny Qwen3 checkpoint, optionally with extra tensors bolted on."""
    src = build_tiny_model(os.path.join(dest, "src"))
    with safe_open(os.path.join(src, SHARD), "pt", "cpu") as f:
        tensors = {key: f.get_tensor(key) for key in f.keys()}
    out = os.path.join(dest, "ckpt")
    os.makedirs(out, exist_ok=True)
    shutil.copy(os.path.join(src, "config.json"), os.path.join(out, "config.json"))
    tensors.update(extra or {})
    save_file(tensors, os.path.join(out, SHARD))
    return out, tensors


def _model(path: str) -> Qwen3ForCausalLM:
    return Qwen3ForCausalLM(AutoConfig.from_pretrained(path))


def _snapshot(model) -> dict:
    return {name: param.detach().clone() for name, param in model.named_parameters()}


def test_orphan_packed_shard_is_refused_before_any_copy(tmp_path):
    orphan = torch.full((64, 64), 7.0)
    path, _ = _checkpoint(str(tmp_path), extra={ORPHAN: orphan})
    model = _model(path)
    before = _snapshot(model)

    with pytest.raises(ValueError) as excinfo:
        load_model(model, path)

    message = str(excinfo.value)
    assert ORPHAN in message, message
    assert ORPHAN_DEST in message, f"the missing destination is not named: {message}"
    assert SHARD in message, message
    assert "qkv_proj" in message, message
    # Phase 1 refused it: not one parameter may hold a checkpoint value yet.
    after = _snapshot(model)
    assert set(before) == set(after)
    for name, tensor in after.items():
        assert torch.allclose(tensor, before[name], rtol=0, atol=0, equal_nan=True), (
            f"{name} was written before the refusal"
        )


def test_orphan_is_a_value_error_not_an_attribute_error(tmp_path):
    """The failure must be the loader's error class, not ``ModuleList``'s."""
    path, _ = _checkpoint(str(tmp_path), extra={ORPHAN: torch.zeros(64, 64)})
    model = _model(path)
    try:
        load_model(model, path)
    except AttributeError as exc:  # pragma: no cover - the defect being fixed
        raise AssertionError(f"load_model leaked an AttributeError: {exc}") from exc
    except ValueError:
        return
    raise AssertionError("an orphan packed shard must be refused")


def test_a_complete_checkpoint_still_loads_and_packs(tmp_path):
    """GREEN: the ordinary checkpoint resolves every packed destination."""
    path, tensors = _checkpoint(str(tmp_path))
    model = _model(path)
    load_model(model, path)
    layer = model.model.layers[0]
    q = tensors["model.layers.0.self_attn.q_proj.weight"]
    assert torch.equal(layer.self_attn.qkv_proj.weight[: q.shape[0]], q)
    gate = tensors["model.layers.0.mlp.gate_proj.weight"]
    rows = gate.shape[0]
    gate_up = layer.mlp.gate_up_proj.weight
    assert torch.equal(gate_up[:rows], gate)
    assert torch.equal(gate_up[rows:], tensors["model.layers.0.mlp.up_proj.weight"])


def test_plain_orphan_keeps_its_warn_and_skip_behaviour(tmp_path):
    """The sibling contract is unchanged: a plain tensor no parameter claims is
    still reported and skipped, not refused."""
    path, _ = _checkpoint(
        str(tmp_path), extra={f"{ORPHAN_LAYER}.input_layernorm.weight": torch.zeros(64)}
    )
    model = _model(path)
    load_model(model, path)  # must not raise
