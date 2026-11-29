"""Checkpoint loading from safetensors, with tensor-parallel sharding hooks."""

import logging
import os
from glob import glob

from safetensors import safe_open
from torch import nn

logger = logging.getLogger(__name__)


def default_weight_loader(param: nn.Parameter, loaded_weight) -> None:
    param.data.copy_(loaded_weight)


def load_model(model: nn.Module, path: str) -> None:
    """Copy every safetensors tensor into ``model``.

    Packed projections (qkv / gate_up) are matched through
    ``model.packed_modules_mapping`` and sharded by the module's own
    ``weight_loader``. Tensors that stay unloaded (e.g. a tied ``lm_head``)
    are only reported, so unusual checkpoints still load.
    """
    files = sorted(glob(os.path.join(path, "*.safetensors")))
    if not files:
        raise FileNotFoundError(f"no *.safetensors found in {path}")

    packed_modules_mapping = getattr(model, "packed_modules_mapping", {})
    loaded: set[str] = set()

    for file in files:
        with safe_open(file, "pt", "cpu") as f:
            for weight_name in f.keys():
                for k in packed_modules_mapping:
                    if k in weight_name:
                        v, shard_id = packed_modules_mapping[k]
                        param_name = weight_name.replace(k, v)
                        param = model.get_parameter(param_name)
                        param.weight_loader(param, f.get_tensor(weight_name), shard_id)
                        loaded.add(param_name)
                        break
                else:
                    param = model.get_parameter(weight_name)
                    weight_loader = getattr(param, "weight_loader", default_weight_loader)
                    weight_loader(param, f.get_tensor(weight_name))
                    loaded.add(weight_name)

    missing = [name for name, _ in model.named_parameters() if name not in loaded]
    if missing:
        logger.warning(
            "checkpoint left %d parameter(s) at their initialized value (tied weights are expected): %s",
            len(missing),
            missing[:8],
        )
