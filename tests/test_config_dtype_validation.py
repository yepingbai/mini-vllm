"""A config must resolve to a dtype the runtime can actually build a model in.

``Config._resolve_dtype`` has two sources -- the ``dtype`` field and the
checkpoint's own ``dtype``/``torch_dtype`` metadata -- and it used to return
both without checking the result.  The string form was safe (an unknown name
fell through to ``float32`` or raised ``ValueError: unsupported dtype``), but an
explicit ``torch.dtype`` object and a checkpoint-declared one were passed
straight through:

    Config(model=..., dtype=torch.int8)          -> config.dtype is torch.int8
    config.json {"dtype": "int8"} + dtype="auto" -> config.dtype is torch.int8

The failure then lands in ``ModelRunner.__init__``
(``mini_vllm/engine/model_runner.py:107``), where ``torch.set_default_dtype``
raises ``TypeError: only floating-point types are supported as the default
type`` -- a message that never names ``dtype``, the model, or which of the two
sources asked for the value.  The fix validates once, after resolution, and
names the source in the error.

The last test pins the reason the allow-list is what it is: every dtype it
admits has to be one ``torch.set_default_dtype`` accepts, otherwise this
validation would just move the same failure one module later.
"""

import json
import os

import pytest
import torch

from mini_vllm.config import _RUNTIME_DTYPES, Config
from tests.tiny_model import build_tiny_model

#: Dtypes that reach ``torch.set_default_dtype`` and die there.
NON_FLOAT_DTYPES = (torch.int8, torch.uint8, torch.bool, torch.int32)


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    return build_tiny_model(str(tmp_path_factory.mktemp("dtype-model")))


def _config(model_dir, **overrides):
    values = dict(
        max_model_len=64,
        kvcache_block_size=16,
        max_num_seqs=1,
        num_kvcache_blocks=4,
    )
    values.update(overrides)
    return Config(model=model_dir, **values)


def _rewrite_config_json(model_dir, tmp_path, **fields):
    """A copy of the tiny checkpoint whose config.json carries ``fields``."""
    dest = tmp_path / "model"
    dest.mkdir()
    for name in os.listdir(model_dir):
        source = os.path.join(model_dir, name)
        if name == "config.json" or os.path.isdir(source):
            continue
        os.link(source, dest / name)
    with open(os.path.join(model_dir, "config.json")) as f:
        config = json.load(f)
    # ``save_pretrained`` always writes a ``dtype``; the caller decides what the
    # checkpoint declares, so drop both spellings before applying ``fields``.
    config.pop("dtype", None)
    config.pop("torch_dtype", None)
    config.update(fields)
    with open(dest / "config.json", "w") as f:
        json.dump(config, f)
    return str(dest)


@pytest.mark.parametrize("dtype", NON_FLOAT_DTYPES)
def test_explicit_non_float_dtype_is_refused_at_construction(model_dir, dtype):
    # Before the fix this built a config whose dtype reached ModelRunner's
    # ``torch.set_default_dtype`` and failed there with an unnamed TypeError.
    with pytest.raises(ValueError, match="unsupported dtype") as excinfo:
        _config(model_dir, dtype=dtype)
    message = str(excinfo.value)
    assert str(dtype) in message, message
    assert "dtype" in message, message


def test_the_refusal_says_which_source_asked_for_the_dtype(model_dir):
    with pytest.raises(ValueError) as excinfo:
        _config(model_dir, dtype=torch.bool)
    assert "from dtype" in str(excinfo.value), str(excinfo.value)


@pytest.mark.parametrize("declared", ["int8", "bool", "uint8"])
def test_checkpoint_declared_non_float_dtype_is_refused_at_construction(
    model_dir, tmp_path, declared
):
    # ``dtype="auto"`` + a checkpoint that declares an integer dtype: this is the
    # path a real (broken or quantized) checkpoint takes and it used to be the
    # least visible of the two, since the user never typed a dtype at all.
    broken = _rewrite_config_json(model_dir, tmp_path, dtype=declared)
    with pytest.raises(ValueError, match="unsupported dtype") as excinfo:
        _config(broken)
    message = str(excinfo.value)
    assert "checkpoint" in message, message
    assert str(getattr(torch, declared)) in message, message


def test_checkpoint_declared_float8_is_refused_at_construction(model_dir, tmp_path):
    # ``float8`` *is* floating point, so an ``is_floating_point`` check alone
    # would let it through; ``torch.set_default_dtype`` still refuses it.
    if not hasattr(torch, "float8_e4m3fn"):
        pytest.skip("torch has no float8 dtype")
    broken = _rewrite_config_json(model_dir, tmp_path, dtype="float8_e4m3fn")
    with pytest.raises(ValueError, match="unsupported dtype"):
        _config(broken)


@pytest.mark.parametrize("dtype", _RUNTIME_DTYPES)
def test_supported_floating_dtypes_survive_resolution(model_dir, dtype):
    assert _config(model_dir, dtype=dtype).dtype is dtype


@pytest.mark.parametrize("name", ["float32", "float16", "bfloat16", "half", "float"])
def test_string_dtype_names_still_map_as_before(model_dir, name):
    from mini_vllm.config import _STR_DTYPE_TO_TORCH

    assert _config(model_dir, dtype=name).dtype is _STR_DTYPE_TO_TORCH[name]


def test_auto_without_checkpoint_metadata_stays_float32(model_dir, tmp_path):
    plain = _rewrite_config_json(model_dir, tmp_path)
    with open(os.path.join(plain, "config.json")) as f:
        config = json.load(f)
    assert "torch_dtype" not in config and "dtype" not in config
    assert _config(plain).dtype is torch.float32


def test_every_admitted_dtype_is_one_set_default_dtype_accepts():
    # The contract the allow-list exists to keep: resolving to an admitted dtype
    # must not be able to fail in ``ModelRunner.__init__`` one line later.
    previous = torch.get_default_dtype()
    try:
        for dtype in _RUNTIME_DTYPES:
            torch.set_default_dtype(dtype)
            assert torch.get_default_dtype() is dtype
    finally:
        torch.set_default_dtype(previous)
    for dtype in NON_FLOAT_DTYPES:
        with pytest.raises(TypeError):
            torch.set_default_dtype(dtype)
    if hasattr(torch, "float8_e4m3fn"):
        with pytest.raises(TypeError):
            torch.set_default_dtype(torch.float8_e4m3fn)
