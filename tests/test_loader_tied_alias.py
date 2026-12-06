"""A tied alias may only be re-filled with the value it already holds.

``Qwen3ForCausalLM.__init__`` points ``lm_head.weight.data`` at
``model.embed_tokens.weight.data`` whenever ``tie_word_embeddings`` is true, which
is the shipped Qwen3-0.6B config.  The real checkpoint then ships *both*
``lm_head.weight`` and ``model.embed_tokens.weight``, so ``load_model`` narrows
and ``copy_``s two distinct tensors into one storage: whichever key the file
lists last wins for the logits projection *and* the embedding table, and the
other tensor is discarded at exit code 0.  For the shipped artifact the two
tensors happen to be bitwise equal, which is why nothing has ever noticed; any
derived export (merged, quantized, reference-implementation re-save) that writes
them with different values boots a model whose head is silently the embedding
table.

The loader's rule is therefore: the *second* write into one storage must be
bitwise equal to what is already there.  Equal tied pairs keep loading (that is
the shipped topology, not a special case), only a genuine disagreement is
refused.
"""

import os
import shutil

import pytest
import torch
from safetensors import safe_open
from safetensors.torch import save_file

from mini_vllm.models.qwen3 import Qwen3ForCausalLM
from mini_vllm.utils.loader import load_model

from tests.tiny_model import build_tiny_model

EMBED = "model.embed_tokens.weight"
HEAD = "lm_head.weight"


def _tied_checkpoint(dest: str, head_values=None) -> tuple[str, torch.Tensor]:
    """Save a tiny tied Qwen3 whose file carries both tied names.

    transformers drops the tied duplicate when saving, so the checkpoint is
    rebuilt by hand: every tensor from ``save_pretrained`` plus an explicit
    ``lm_head.weight``, exactly the topology the real Qwen3-0.6B safetensors has.
    """
    src = build_tiny_model(os.path.join(dest, "src"), tie_word_embeddings=True)
    tensors = {}
    with safe_open(os.path.join(src, "model.safetensors"), "pt", "cpu") as f:
        for key in f.keys():
            tensors[key] = f.get_tensor(key)
    embed = tensors[EMBED]
    tensors[HEAD] = embed.clone() if head_values is None else head_values.clone()

    out = os.path.join(dest, "ckpt")
    os.makedirs(out, exist_ok=True)
    shutil.copy(os.path.join(src, "config.json"), os.path.join(out, "config.json"))
    save_file(tensors, os.path.join(out, "model.safetensors"))
    return out, embed


def _model(path: str) -> Qwen3ForCausalLM:
    from transformers import AutoConfig

    return Qwen3ForCausalLM(AutoConfig.from_pretrained(path))


@pytest.mark.parametrize("dtype", [torch.float32])
def test_disagreeing_tied_alias_is_refused(tmp_path, dtype):
    head = torch.full((128, 64), 7.0, dtype=dtype)
    path, _embed = _tied_checkpoint(str(tmp_path), head_values=head)
    model = _model(path)
    # The alias the engine relies on, built before any checkpoint I/O.
    assert model.lm_head.weight.data_ptr() == model.model.embed_tokens.weight.data_ptr()

    with pytest.raises(ValueError) as excinfo:
        load_model(model, path)

    message = str(excinfo.value)
    assert HEAD in message and EMBED in message, message
    assert "tied alias" in message, message
    assert "model.safetensors" in message, message
    assert "7" in message, f"the mismatch magnitude is not reported: {message}"
    # The load aborts the engine (ModelRunner cannot finish), so a partially
    # narrowed storage can never serve a request; what matters is that the
    # disagreement is never *accepted*, which is what the raise above proves.


def test_equal_tied_alias_still_loads(tmp_path):
    path, embed = _tied_checkpoint(str(tmp_path))
    model = _model(path)
    load_model(model, path)
    assert torch.equal(model.model.embed_tokens.weight, embed)
    assert torch.equal(model.lm_head.weight, embed)
