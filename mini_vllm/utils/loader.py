"""Checkpoint loading from safetensors, with tensor-parallel sharding hooks."""

import logging
import os
from glob import glob

from safetensors import safe_open
from torch import nn

logger = logging.getLogger(__name__)


def default_weight_loader(param: nn.Parameter, loaded_weight) -> None:
    param.data.copy_(loaded_weight)


def _fused_names(packed_modules_mapping: dict) -> dict[str, set]:
    """Invert the mapping: fused module name -> every shard id it must receive."""
    expected: dict[str, set] = {}
    for fused_name, shard_id in packed_modules_mapping.values():
        expected.setdefault(fused_name, set()).add(shard_id)
    return expected


def _plan_one(model, weight_name: str, file: str, packed_modules_mapping: dict,
              fused: dict[str, set]):
    """Decide what ``weight_name`` should do, without touching any parameter.

    Returns ``("packed", param_name, shard_id)``, ``("plain", param_name, None)``
    or ``None`` when the tensor is reported and skipped.

    The owning module component (the second-to-last dotted component) must equal
    a mapping key *exactly*: substring matching is wrong twice over, because
    ``"up_proj" in "gate_up_proj"`` is true for an already-fused checkpoint and
    the ``str.replace`` rewrite then yields ``gate_gate_up_proj``.
    """
    parts = weight_name.split(".")
    owner = parts[-2] if len(parts) >= 2 else ""
    base = os.path.basename(file)

    if owner in packed_modules_mapping:
        fused_name, shard_id = packed_modules_mapping[owner]
        parts[-2] = fused_name
        return "packed", ".".join(parts), shard_id

    if owner in fused:
        raise ValueError(
            f"{weight_name!r} in {base} stores the already-fused projection "
            f"{owner!r}, but this checkpoint format is loaded per shard "
            f"({sorted(fused[owner], key=str)}). Re-shard it, or load it with the "
            f"framework that wrote it, before starting the engine."
        )

    try:
        param = model.get_parameter(weight_name)
    except AttributeError:
        logger.warning(
            "checkpoint tensor %r in %s matches no parameter of %s; skipping it",
            weight_name, base, type(model).__name__,
        )
        return None
    return "plain", weight_name, None


def load_model(model: nn.Module, path: str) -> None:
    """Copy every safetensors tensor into ``model``.

    Packed projections (qkv / gate_up) are matched through
    ``model.packed_modules_mapping`` and sharded by the module's own
    ``weight_loader``.  The whole checkpoint is planned, and validated, before
    a single byte is copied: a fused parameter is complete only once every shard
    its layer declares has arrived, because the first shard alone leaves the
    remaining rows as ``torch.empty`` garbage.  The check walks the *model's*
    fused parameters, so a projection whose shards are all absent is refused
    just like one that is half present.  Tensors that name no parameter of the
    model at all (a stale rotary cache, an unused bias) are only reported, so
    unusual checkpoints still load.
    """
    files = sorted(glob(os.path.join(path, "*.safetensors")))
    if not files:
        raise FileNotFoundError(f"no *.safetensors found in {path}")

    packed_modules_mapping = getattr(model, "packed_modules_mapping", {})
    fused = _fused_names(packed_modules_mapping)

    # Phase 1: read only the key names and decide every destination up front.
    plan: list[tuple[str, str, str, object]] = []
    arrived: dict[str, set] = {}
    skipped: list[str] = []
    for file in files:
        with safe_open(file, "pt", "cpu") as f:
            for weight_name in f.keys():
                target = _plan_one(model, weight_name, file, packed_modules_mapping, fused)
                if target is None:
                    skipped.append(f"{os.path.basename(file)}:{weight_name}")
                    continue
                kind, param_name, shard_id = target
                plan.append((kind, file, weight_name, param_name, shard_id))
                if kind == "packed":
                    arrived.setdefault(param_name, set()).add(shard_id)

    # Iterate the model's fused parameters, not ``arrived``: a projection that
    # received *no* shard at all never enters ``arrived``, so driving the check
    # from the observed side would silently let it through as a warning-level
    # "missing" parameter with ``torch.empty`` rows.  The mapping is the
    # authority on which shards must exist, so zero shards is the same failure
    # as one of two.
    incomplete = [
        (param_name, want, arrived.get(param_name, set()))
        for param_name, _ in model.named_parameters()
        if (want := fused.get(param_name.split(".")[-2]))
        and arrived.get(param_name, set()) != want
    ]
    if incomplete:
        details = "; ".join(
            f"{name} received {sorted(map(str, got))} but needs {sorted(map(str, want))}"
            for name, want, got in sorted(incomplete)
        )
        raise ValueError(
            f"incomplete checkpoint in {path}: packed projection(s) did not arrive in full: "
            f"{details}. Refusing to load, because the untouched rows would keep "
            f"uninitialized torch.empty() data."
        )

    # Phase 2: nothing can fail on a known-good plan, so apply it.  One open per
    # file, so a 300-tensor checkpoint is still mapped a handful of times.
    loaded: set[str] = set()
    by_file: dict[str, list] = {}
    for entry in plan:
        by_file.setdefault(entry[1], []).append(entry)
    for file, entries in by_file.items():
        with safe_open(file, "pt", "cpu") as f:
            for kind, _, weight_name, param_name, shard_id in entries:
                tensor = f.get_tensor(weight_name)
                param = model.get_parameter(param_name)
                if kind == "packed":
                    param.weight_loader(param, tensor, shard_id)
                else:
                    weight_loader = getattr(param, "weight_loader", default_weight_loader)
                    weight_loader(param, tensor)
                loaded.add(param_name)

    loaded_ptrs = {model.get_parameter(name).data_ptr() for name in loaded}
    missing = [name for name, _ in model.named_parameters() if name not in loaded]
    tied = [name for name in missing if model.get_parameter(name).data_ptr() in loaded_ptrs]
    unloaded = [name for name in missing if name not in tied]
    if unloaded:
        shown = ", ".join(unloaded[:8]) + (" ..." if len(unloaded) > 8 else "")
        raise ValueError(
            f"incomplete checkpoint in {path}: {len(unloaded)} parameter(s) never arrived "
            f"and would keep uninitialized torch.empty() data: {shown}. No loaded parameter "
            f"shares their storage, so this is not a tied weight: the checkpoint is missing "
            f"shards, stale, or exported for a different model. Refusing to load."
        )
    if tied:
        logger.warning(
            "checkpoint left %d parameter(s) unset, all storage-shared aliases of loaded "
            "parameters (tied weights are expected): %s",
            len(tied),
            tied[:8],
        )
