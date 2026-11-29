"""Runtime platform helpers: device selection, attention backend, memory probes."""

import ctypes
import functools
import os

import torch

_FLASH_ATTN = None
_TRITON = None

# Linux ``madvise(2)`` advice used to back a large anonymous range with 2 MiB
# pages.  The number is the same on every architecture we run (x86_64, aarch64).
_MADV_HUGEPAGE = 14
_HUGEPAGE_BYTES = 2 * 1024 * 1024
# Below a couple of huge pages the hint cannot pay for itself.
_HUGEPAGE_MIN_BYTES = 4 * _HUGEPAGE_BYTES


def resolve_device(device: str = "auto") -> str:
    """Turn ``auto`` into ``cuda``/``cpu``; explicit values are passed through."""
    if device and device.lower() != "auto":
        return device
    env = os.environ.get("MINI_VLLM_DEVICE")
    if env:
        return env
    return "cuda" if torch.cuda.is_available() else "cpu"


def is_cuda(device=None) -> bool:
    return str(device).startswith("cuda")


def flash_attn_available() -> bool:
    global _FLASH_ATTN
    if _FLASH_ATTN is None:
        try:  # pragma: no cover - depends on the machine
            import flash_attn  # noqa: F401

            _FLASH_ATTN = True
        except Exception:
            _FLASH_ATTN = False
    return _FLASH_ATTN


def triton_available() -> bool:
    global _TRITON
    if _TRITON is None:
        try:  # pragma: no cover - depends on the machine
            import triton  # noqa: F401

            _TRITON = True
        except Exception:
            _TRITON = False
    return _TRITON


def attention_backend(device=None) -> str:
    """Pick the paged-attention implementation: ``flash`` (GPU) or ``naive`` (portable)."""
    requested = os.environ.get("MINI_VLLM_ATTN", "auto").lower()
    if requested in ("flash", "naive"):
        return requested
    if requested != "auto":
        raise ValueError(f"unknown MINI_VLLM_ATTN={requested!r}")
    if is_cuda(device) and flash_attn_available():
        return "flash"
    return "naive"


def compile_enabled() -> bool:
    env = os.environ.get("MINI_VLLM_COMPILE")
    if env is not None:
        return env.lower() in ("1", "true", "yes", "on")
    # torch.compile is a win on GPU, but slow and fragile on CPU, so default off there.
    return torch.cuda.is_available()


def maybe_compile(fn=None, *, dynamic: bool = False):
    """``torch.compile`` when enabled, otherwise return the plain function."""

    def wrap(f):
        if not compile_enabled():
            return f
        try:
            return torch.compile(f, dynamic=dynamic)
        except Exception:  # pragma: no cover - torch.compile backend issues
            return f

    if fn is not None:
        return wrap(fn)
    return wrap


def available_memory_bytes() -> int:
    """Best-effort amount of memory we may still use (CPU hosts)."""
    if is_cuda():
        free, _ = torch.cuda.mem_get_info()
        return int(free)
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (ValueError, OSError):  # pragma: no cover
        return 8 * 1024**3


@functools.lru_cache(maxsize=1)
def cuda_device_count() -> int:
    return torch.cuda.device_count() if torch.cuda.is_available() else 0


# --------------------------------------------------------------------------- #
# Page backing for the big weight / KV streams
# --------------------------------------------------------------------------- #


def hugepages_enabled() -> bool:
    """``MINI_VLLM_HUGEPAGES`` (default on, ``0``/``off`` disables the hint)."""
    env = os.environ.get("MINI_VLLM_HUGEPAGES")
    if env is not None:
        return env.strip().lower() not in ("0", "false", "no", "off")
    return True


@functools.lru_cache(maxsize=1)
def _madvise():
    """Return ``libc.madvise`` or ``None`` when the platform lacks it."""
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        fn = libc.madvise
        fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        fn.restype = ctypes.c_int
        return fn
    except Exception:  # pragma: no cover - non-glibc host
        return None


def advise_huge_pages(tensor) -> bool:
    """Best-effort ``MADV_HUGEPAGE`` over a contiguous tensor's storage.

    Decode streams the whole fp32 weight set (~2.4 GB) plus the paged KV cache
    every step, and this host runs Transparent Huge Pages in ``madvise`` mode,
    so those streams would otherwise be backed by 4 KiB pages and pay a dTLB
    walk per page.  Advising the range makes the faults that follow allocate
    2 MiB pages instead; it changes no value, dtype or layout.

    Must be called **before** the storage is first touched (a copy or a fill
    faults the pages in): ``MADV_HUGEPAGE`` only affects future faults and the
    kernel will not reliably collapse a range that is already populated.
    Only whole 2 MiB pages inside the tensor are advised, so no neighbour
    allocation is ever included.

    Returns whether the hint was issued; every failure is a silent no-op.
    """
    if not hugepages_enabled():
        return False
    if tensor is None or tensor.numel() == 0:
        return False
    try:
        fn = _madvise()
        if fn is None:
            return False
        if not tensor.is_contiguous():
            return False
        nbytes = tensor.numel() * tensor.element_size()
        if nbytes < _HUGEPAGE_MIN_BYTES:
            return False
        base = tensor.data_ptr()
        start = (base + _HUGEPAGE_BYTES - 1) // _HUGEPAGE_BYTES * _HUGEPAGE_BYTES
        end = (base + nbytes) // _HUGEPAGE_BYTES * _HUGEPAGE_BYTES
        if end <= start:
            return False
        return fn(ctypes.c_void_p(start), ctypes.c_size_t(end - start), _MADV_HUGEPAGE) == 0
    except Exception:  # pragma: no cover - defensive
        return False


def advise_huge_pages_for(module) -> int:
    """Advise every distinct parameter/buffer storage of ``module``.

    Tied weights (embedding / LM head) share one storage, so duplicates are
    skipped.  Returns the number of ranges successfully advised.
    """
    if not hugepages_enabled():
        return 0
    seen: set[int] = set()
    advised = 0
    for tensor in list(module.parameters()) + list(module.buffers()):
        ptr = tensor.data_ptr()
        if ptr in seen:
            continue
        seen.add(ptr)
        if advise_huge_pages(tensor):
            advised += 1
    return advised
