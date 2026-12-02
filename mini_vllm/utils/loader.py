"""Checkpoint loading from safetensors, with tensor-parallel sharding hooks."""

import logging
import os
from glob import glob

from safetensors import safe_open
import torch
from torch import nn

from mini_vllm.utils.parallel import get_tp_size

logger = logging.getLogger(__name__)

# Float dtypes that are a *storage* format, not a value: an fp8 tensor is a
# scaled code and is meaningless without its ``*_scale_inv`` sidecar.  They pass
# ``is_floating_point()``, so kind alone cannot reject them; ``itemsize < 2`` is
# what separates them from every dtype that can hold a weight verbatim.
_SUB_BYTE_FLOAT_KINDS = frozenset(
    d for d in (getattr(torch, name, None) for name in (
        "float8_e4m3fn", "float8_e5m2", "float8_e4m3fnuz", "float8_e5m2fnuz",
        "float8_e8m0fnu",
    )) if isinstance(d, torch.dtype) and d.itemsize < 2
)


def default_weight_loader(param: nn.Parameter, loaded_weight) -> None:
    param.data.copy_(loaded_weight)


def _fused_names(packed_modules_mapping: dict) -> dict[str, set]:
    """Invert the mapping: fused module name -> every shard id it must receive."""
    expected: dict[str, set] = {}
    for fused_name, shard_id in packed_modules_mapping.values():
        expected.setdefault(fused_name, set()).add(shard_id)
    return expected


def _refuse_shape(weight_name: str, param_name: str, base: str, src_shape, dst_shape,
                  param_shape, detail: str) -> None:
    """Name both shapes and refuse: a mismatched tensor is not the weight's value."""
    shard = ""
    if tuple(param_shape) != tuple(dst_shape):
        shard = f", a shard view of parameter {param_name!r} with shape {tuple(param_shape)}"
    raise ValueError(
        f"checkpoint tensor {weight_name!r} in {base} has shape {tuple(src_shape)}, but "
        f"the destination is shape {tuple(dst_shape)}{shard}: {detail}. Refusing to "
        f"load, because copy_ would right-align the tensor and repeat its size-1 "
        f"dimensions across the parameter, filling it with duplicated values at "
        f"exit code 0 instead of with its own value."
    )


def _require_float_kind(dst, src, weight_name: str, param_name: str, base: str,
                        param_shape) -> None:
    """Refuse a checkpoint tensor whose dtype is not a float at all.

    Shape is not the only way a tensor can fail to be the parameter's value.
    ``copy_`` also casts, so an int8 quantisation *code* (an offset/scaled
    integer, meaningless without its scale) with the exact destination shape is
    copied as the integer itself: a 622 MB head of ``[-127, 127]`` lands in a
    float32 parameter at exit code 0 and multiplies every logit by ~600.  Same
    failure class as the shape broadcast above, so it gets the same answer.
    Float-family casts stay accepted on purpose, which is what
    ``--dtype float16|bfloat16`` relies on: a two-byte-or-wider float into a
    floating-point parameter is a cast, and is allowed.

    A *sub-byte* float is not a float in this sense: fp8 is a scaled code whose
    ``*_scale_inv`` sidecars this loader never reads, so ``copy_`` would land the
    one-byte codes in a float32 parameter as if they were values -- magnitudes up
    to ~448 at exit code 0, no warning.  Kind alone cannot catch that
    (``is_floating_point()`` is True), so itemsize does.
    """
    if dst.is_floating_point() and src.dtype in _SUB_BYTE_FLOAT_KINDS:
        raise ValueError(
            f"checkpoint tensor {weight_name!r} in {base} has dtype {src.dtype}, which is a "
            f"sub-byte floating-point *storage* format, not a weight value: an fp8/fp4 "
            f"tensor is a scaled code that is only meaningful together with its "
            f"per-tensor/per-block scale (usually shipped as a '*_scale_inv' sidecar, which "
            f"this loader does not read), but parameter {param_name!r} (shape "
            f"{tuple(param_shape)}) is {dst.dtype}. Refusing to load: copy_ would interpret "
            f"the one-byte codes themselves as weights and fill the parameter with "
            f"magnitudes up to ~448 at exit code 0, with no diagnostic. A quantized "
            f"checkpoint needs its scale applied first, or an explicit dequantising loader."
        )
    if src.is_floating_point() or not dst.is_floating_point():
        return
    raise ValueError(
        f"checkpoint tensor {weight_name!r} in {base} has dtype {src.dtype}, which is not a "
        f"floating-point weight, but parameter {param_name!r} (shape {tuple(param_shape)}) is "
        f"{dst.dtype}. Refusing to load: copy_ would cast the integer codes themselves in as "
        f"the weight values. A quantized checkpoint needs its scale/zero-point applied first, "
        f"or an explicit dequantising loader."
    )


def _tp_span(world: int, dst, checkpoint_shape, param_shape) -> int | None:
    """How many checkpoint shards the parameter spans, from the *original* shapes.

    A sharded load narrows the checkpoint tensor down to the destination, so
    after the loader has run ``src.shape == dst.shape`` holds for a correct load
    and for a wrong window alike.  The shapes *before* the narrow still know the
    ratio: with ``world`` ranks each destination holds ``1/world`` of the
    parameter while the checkpoint tensor holds ``1/C`` of it, so the whole
    parameter spans ``world * dst_dim / checkpoint_dim == C`` checkpoint
    tensors.  ``C == 1`` means one unsharded checkpoint that every rank narrows
    its own window out of, and is bit-exact for every world size.  ``C == world``
    is indistinguishable from a parameter that happens to be that small, so it is
    left alone -- it is no worse than the narrow's pre-existing behaviour, which
    still refuses it on every rank above 0.  ``1 < C < world`` is the dangerous
    case: ranks ``0..C-1`` narrow a legal-looking window that belongs to another
    rank and fill it verbatim at exit code 0.  ``None`` means the shapes cannot
    answer, and silence is the right answer there.
    """
    if world <= 1 or len(checkpoint_shape) != len(param_shape):
        return None
    differing = [i for i, (c, p) in enumerate(zip(checkpoint_shape, param_shape)) if c != p]
    if len(differing) != 1:
        return None
    dim = differing[0]
    ckpt_dim, dst_dim = int(checkpoint_shape[dim]), int(dst.shape[dim])
    if ckpt_dim <= 0 or dst_dim <= 0 or (world * dst_dim) % ckpt_dim:
        return None
    return (world * dst_dim) // ckpt_dim


def _require_tp_span(dst, weight_name: str, param_name: str, base: str,
                     checkpoint_shape, param_shape) -> None:
    """Refuse a shard whose *window* is legal but belongs to another rank.

    The shape checks below cannot see this: the loader derives its shard size
    from the destination, so a C-shard checkpoint under ``world > C`` narrows to
    exactly the destination's shape on every rank and ``copy_`` fills it
    verbatim.  Ranks ``0..C-1`` then hold the real shards of a smaller world and
    ranks ``C..world-1`` hold windows past the end that the narrow clamps to --
    all at exit code 0, with a logit error around 1.3-1.6x on the ranks that do
    load.  Cross-checking the original shapes catches it.
    """
    world = get_tp_size()
    span = _tp_span(world, dst, checkpoint_shape, param_shape)
    if span is None or span in (1, world):
        return
    raise ValueError(
        f"checkpoint tensor {weight_name!r} in {base} is sharded for tensor "
        f"parallel size {span}, but this run has tensor parallel size {world}: "
        f"the checkpoint holds 1/{span} of {param_name!r} (shape "
        f"{tuple(param_shape)}) while each of the {world} ranks loads 1/{world}. "
        f"Every rank narrows a window of the parameter that belongs to some other "
        f"rank, and the narrow still lands exactly on the destination's shape, so "
        f"copy_ would fill it verbatim at exit code 0 with a legal-looking but "
        f"foreign shard. Refusing to load; re-shard the checkpoint for tp="
        f"{world}, or load it with tp={span}."
    )


def _require_exact_shape(dst, src, weight_name: str, param_name: str, base: str,
                         checkpoint_shape, param_shape) -> None:
    """Refuse a destination/source pair that ``copy_`` would not fill verbatim.

    Shape and dtype *kind*: a float-family cast (``--dtype float16``) is still
    accepted, but a non-floating-point source is refused -- an int8 quantisation
    code is not a value of a float parameter at all.  ``Tensor.copy_`` right-aligns a
    lower-rank source and repeats every size-1 dimension, so ``[1, 1024]`` fills
    a ``[2048, 1024]`` qkv shard with 2048 identical rows at exit code 0, and a
    ``[1024]`` vector fills it with 2048 identical rows too.  After the loader
    has applied its own ``narrow``/``chunk`` a correct load always has
    ``src.shape == dst.shape``, so any other shape is a broadcast and is refused.
    """
    if tuple(src.shape) == tuple(dst.shape):
        _require_float_kind(dst, src, weight_name, param_name, base, param_shape)
        # A correct narrow and a foreign window look identical by now, so the
        # pre-narrow shapes have to be consulted as well.
        _require_tp_span(dst, weight_name, param_name, base, checkpoint_shape, param_shape)
        return
    if src.dim() != dst.dim():
        detail = f"it is {src.dim()}-D but the destination is {dst.dim()}-D"
    else:
        differing = ", ".join(
            str(i) for i, (s, d) in enumerate(zip(src.shape, dst.shape)) if s != d
        )
        detail = f"the sizes differ at dimension(s) {differing}"
    if tuple(checkpoint_shape) != tuple(src.shape):
        detail += (
            f", and the loader had already narrowed the checkpoint tensor from "
            f"shape {tuple(checkpoint_shape)}"
        )
    _refuse_shape(weight_name, param_name, base, src.shape, dst.shape, param_shape, detail)


def _admit(param: nn.Parameter, param_name: str, tensor, loader, shard_id: str | None,
           weight_name: str, base: str) -> list[tuple[torch.Tensor, torch.Tensor]]:
    """Run the weight loader with ``copy_`` disarmed, then judge the pair it chose.

    Asking the loader itself for the ``(destination, source)`` pair keeps the
    shape check correct for every sharding scheme (``ColumnParallelLinear``,
    ``MergedColumnParallelLinear``, ``QKVParallelLinear``, ``RowParallelLinear``,
    ``VocabParallelEmbedding``) and for any loader added later, without
    reimplementing their offsets: a legal shard narrows to exactly the
    destination's shape, while a broadcastable tensor does not.  Nothing is
    written by this call: the stand-in ``copy_`` records the pair and returns the
    destination untouched, so a refused tensor leaves the parameter (and its
    packed shard view) untouched as well.
    """
    pairs: list[tuple[torch.Tensor, torch.Tensor]] = []
    original = torch.Tensor.copy_

    def _record(dst, src, *args, **kwargs):
        pairs.append((dst, src))
        return dst

    torch.Tensor.copy_ = _record
    try:
        if shard_id is None:
            loader(param, tensor)
        else:
            loader(param, tensor, shard_id)
    except Exception as exc:  # noqa: BLE001 - reported as a checkpoint mismatch
        raise ValueError(
            f"checkpoint tensor {weight_name!r} in {base} has shape "
            f"{tuple(tensor.shape)}, but parameter {param_name!r} has shape "
            f"{tuple(param.shape)}: the weight loader cannot map it onto the "
            f"parameter ({type(exc).__name__}: {exc}). Refusing to load, because a "
            f"tensor that does not fit its parameter is not that parameter's value."
        ) from exc
    finally:
        torch.Tensor.copy_ = original
    if not pairs:
        pairs = [(param.data, tensor)]
    for dst, src in pairs:
        _require_exact_shape(dst, src, weight_name, param_name, base,
                             tuple(tensor.shape), tuple(param.shape))
    return pairs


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
        destination = ".".join(parts)
        # Resolve the fused destination HERE, in phase 1, exactly as the plain
        # branch below does.  Returning it unchecked defers the discovery to the
        # copy loop, which by then has written every earlier tensor: a stale or
        # short export (one extra layer) warned-and-skipped its plain weights and
        # then died with ``AttributeError: ModuleList has no attribute '2'``
        # after most parameters already held checkpoint values.  A half-loaded
        # model is not an error the caller can recover from by retrying.
        try:
            model.get_parameter(destination)
        except AttributeError:
            raise ValueError(
                f"checkpoint tensor {weight_name!r} in {base} is a shard of the "
                f"packed projection {fused_name!r}, but {type(model).__name__} has "
                f"no destination parameter {destination!r} for it: the checkpoint "
                f"declares a layer/module the model does not have. Refusing to "
                f"load, rather than skipping the shard and leaving "
                f"{destination!r} as uninitialised memory."
            ) from None
        return "packed", destination, shard_id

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
    # Storage already filled in this pass, keyed by the parameter data_ptr: every
    # name that shares one storage is a tied alias, and a tied alias may only be
    # re-filled with the *same* value.
    filled: dict[int, str] = {}
    # Destination *slots* already filled, keyed by ``(data_ptr, shard_id)``: the
    # same parameter reached twice through one shard id is the same slot, so a
    # second write into it may only repeat the value it already holds.  Keying
    # the write-once record on the shard as well as the pointer is what makes a
    # duplicate checkpoint key detectable: the same key listed in two shard files
    # maps to one ``(param, shard)`` slot, while the legal packed load maps
    # ``q``/``k``/``v`` of ``qkv_proj`` to three distinct shard ids and therefore
    # three distinct slots.  ``filled`` above stays pointer-only so the tied-alias
    # rule keeps covering cross-name aliases (including a packed/plain pair).
    slots: dict[tuple[int, object], tuple[str, str]] = {}
    by_file: dict[str, list] = {}
    for entry in plan:
        by_file.setdefault(entry[1], []).append(entry)
    for file, entries in by_file.items():
        with safe_open(file, "pt", "cpu") as f:
            for kind, _, weight_name, param_name, shard_id in entries:
                tensor = f.get_tensor(weight_name)
                param = model.get_parameter(param_name)
                if kind == "packed":
                    loader, shard = param.weight_loader, shard_id
                else:
                    loader, shard = getattr(param, "weight_loader", default_weight_loader), None
                # The only place that sees both sides: a tensor that copy_ would
                # broadcast across the parameter is refused here, before a byte of
                # it is written to the parameter (or to its packed shard view).
                pairs = _admit(param, param_name, tensor, loader, shard, weight_name,
                               os.path.basename(file))
                base = os.path.basename(file)
                for dst, src in pairs:
                    owner = filled.get(param.data_ptr())
                    if owner is not None and owner != param_name:
                        same = torch.equal(dst, src.to(dst.dtype))
                        if not same:
                            raise ValueError(
                                f"checkpoint tensors for {owner!r} and {param_name!r} in "
                                f"{base} both target the same storage "
                                f"because {param_name!r} is a tied alias, but they carry "
                                f"different values (mismatch at the largest element: "
                                f"{(dst - src.to(dst.dtype)).abs().max().item():.6g}). "
                                f"Loading would let whichever key safetensors lists last "
                                f"silently overwrite the other, so one of the two "
                                f"checkpoint tensors would never take effect. Refusing to "
                                f"load; the checkpoint must agree with "
                                f"config.tie_word_embeddings."
                            )
                    slot = slots.get((param.data_ptr(), shard))
                    if slot is not None:
                        first_base, first_name = slot
                        same = torch.equal(dst, src.to(dst.dtype))
                        if not same:
                            raise ValueError(
                                f"checkpoint key {weight_name!r} appears in both "
                                f"{first_base} and {base} of {path}, and the two copies "
                                f"target one destination slot (parameter {first_name!r}, "
                                f"shard {shard!r}) with different values (mismatch at the "
                                f"largest element: "
                                f"{(dst - src.to(dst.dtype)).abs().max().item():.6g}). "
                                f"Both copies are mapped and copy_ would let whichever "
                                f"file safetensors lists last silently overwrite the "
                                f"other, so one of the two checkpoint tensors would never "
                                f"take effect at exit code 0. Refusing to load; a "
                                f"duplicate key in a split checkpoint must repeat the "
                                f"same value, or the export is ambiguous and must be "
                                f"re-sharded."
                            )
                if shard is None:
                    loader(param, tensor)
                else:
                    loader(param, tensor, shard)
                loaded.add(param_name)
                filled.setdefault(param.data_ptr(), param_name)
                for _dst, _src in pairs:
                    slots.setdefault((param.data_ptr(), shard), (base, param_name))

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
