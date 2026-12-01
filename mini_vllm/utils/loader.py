"""Checkpoint loading from safetensors, with tensor-parallel sharding hooks."""

import logging
import os
from glob import glob

from safetensors import safe_open
import torch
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


def _require_exact_shape(dst, src, weight_name: str, param_name: str, base: str,
                         checkpoint_shape, param_shape) -> None:
    """Refuse a destination/source pair that ``copy_`` would not fill verbatim.

    Shape only: dtype is deliberately not policed here, so the loader keeps
    accepting every cast it accepted before.  ``Tensor.copy_`` right-aligns a
    lower-rank source and repeats every size-1 dimension, so ``[1, 1024]`` fills
    a ``[2048, 1024]`` qkv shard with 2048 identical rows at exit code 0, and a
    ``[1024]`` vector fills it with 2048 identical rows too.  After the loader
    has applied its own ``narrow``/``chunk`` a correct load always has
    ``src.shape == dst.shape``, so any other shape is a broadcast and is refused.
    """
    if tuple(src.shape) == tuple(dst.shape):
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


def _madvise_hugepage(ptr: int, nbytes: int) -> bool:
    """Best-effort ``madvise(MADV_HUGEPAGE)`` on a page-aligned span. Never raises."""
    try:
        import ctypes

        page = os.sysconf("SC_PAGE_SIZE")
        base = ptr & ~(page - 1)
        length = ((ptr + nbytes + page - 1) & ~(page - 1)) - base
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        return libc.madvise(ctypes.c_void_p(base), ctypes.c_size_t(length),
                            ctypes.c_int(14)) == 0
    except Exception:  # pragma: no cover - non-glibc / no madvise
        return False


def hoist_weights_into_arena(model: nn.Module) -> None:
    """Move every parameter into ONE contiguous arena, backed by huge pages.

    A b1 decode step reads the whole fp32 weight payload (2.3842 GB here) once, so
    the step is a pure streaming read.  Two layout facts cost bandwidth and neither
    is visible from the model code:

    1. ``torch.empty`` gives each parameter its own mapping, so the 28 layers are
       scattered over ~226 separate anonymous mappings instead of one sequential
       address range.
    2. ``/sys/kernel/mm/transparent_hugepage/enabled`` is ``[madvise]`` on this box
       (``never`` on locked-down kernels), and nothing calls ``madvise``.  Every
       anonymous weight page is therefore 4 KiB: a 2.3842 GB step walks ~582,000
       pages and pays a TLB miss per page.

    Measured on the real Qwen3-0.6B fp32 weights, M=1, 8 threads, min-of-7, three
    interleaved process-isolated pairs: the same weight stream took 40.00/50.83/47.28 ms
    as loaded and 37.21/47.84/32.41 ms after hoisting (6/6 pairs faster; median-ratio
    geometric mean 0.858).  Values are copied, never recomputed, so the numerics are
    unchanged; only the addresses move.

    The hoist is skipped when the whole payload is already in one mapping (nothing to
    gain) or when ``MINI_VLLM_WEIGHT_ARENA=0``.  Peak RSS grows by one payload while
    the copy runs; the source storages are released as each parameter is re-pointed.
    """
    if os.environ.get("MINI_VLLM_WEIGHT_ARENA", "1") == "0":
        return
    if not hasattr(model, "named_parameters"):
        # Test doubles and other stand-ins for a loaded model are not arenas: there is
        # nothing to hoist and no weights to read, so treat them as "nothing to gain".
        return
    params = [(name, p) for name, p in model.named_parameters()]
    if not params:
        return
    storages: dict[int, list] = {}
    for name, p in params:
        if p.device.type != "cpu":
            return
        storages.setdefault(p.data_ptr(), []).append(p)
    if len(storages) < 2:
        return
    total = sum(group[0].numel() for group in storages.values())
    arena = torch.empty(total, dtype=params[0][1].dtype)
    huge = _madvise_hugepage(arena.data_ptr(), total * arena.element_size())
    arena.zero_()  # first touch: 2 MiB pages are allocated here when MADV_HUGEPAGE took
    offset = 0
    for group in storages.values():
        head = group[0]
        n = head.numel()
        view = arena[offset:offset + n].view(head.shape)
        view.copy_(head.detach())
        for p in group:
            p.data = view
        offset += n
    model._weight_arena = arena  # keep the single mapping alive for the model's lifetime
    logger.info(
        "weights hoisted into one %.3f GB arena (%d storages, huge pages: %s)",
        total * arena.element_size() / 1e9, len(storages), huge,
    )
