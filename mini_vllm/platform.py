"""Runtime platform helpers: device selection, attention backend, memory probes."""

import functools
import os

import torch

_FLASH_ATTN = None
_TRITON = None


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
