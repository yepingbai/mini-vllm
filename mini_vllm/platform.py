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


def prefill_threads(configured: int | None = None) -> int:
    """Intra-op thread count to use while a *prefill* step runs.

    A prefill step is a compute-bound GEMM phase and keeps scaling past the
    decode count, while decode is bandwidth-bound and is *hurt* by extra
    workers (they only add barrier contention to a step already waiting on
    DRAM).  One startup-wide count therefore cannot serve both phases, so the
    configured count stays the decode count and this returns the wider prefill
    count: one thread per physical core, capped at 16, overridable with
    ``MINI_VLLM_PREFILL_THREADS``.  Measured on the gate host (16 physical
    cores / 32 logical): prefill_512 ttft 1323.6 -> 852.4 ms (1.55x).
    """
    env = os.environ.get("MINI_VLLM_PREFILL_THREADS")
    if env:
        try:
            return max(1, int(env))
        except ValueError:
            raise ValueError(f"MINI_VLLM_PREFILL_THREADS={env!r} is not an integer") from None
    if configured is not None and configured <= 0:
        return 1
    physical = (os.cpu_count() or 8) // 2
    return max(1, min(16, physical))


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


def _mem_available_bytes() -> int:
    """Host-wide free memory from ``/proc/meminfo`` (cgroup-blind)."""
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


def _cgroup_v2_root() -> str:
    """Mount point of the cgroup v2 hierarchy (overridable for tests)."""
    return os.environ.get("MINI_VLLM_CGROUP_ROOT", "/sys/fs/cgroup")


def _cgroup_self_path() -> str:
    """This process's own cgroup path, from the v2 line of ``/proc/self/cgroup``.

    Returns ``""`` when the host is not on a cgroup v2 (unified) hierarchy, in
    which case callers fall back to host-wide free memory.
    """
    try:
        with open("/proc/self/cgroup", "r", encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split(":", 2)
                if len(parts) == 3 and parts[0] == "0" and parts[1] == "":
                    return parts[2] or "/"
    except OSError:
        pass
    return ""


def _cgroup_int(directory: str, name: str):
    """Read a single integer cgroup file; ``None`` for missing, unreadable or ``max``."""
    try:
        with open(os.path.join(directory, name), "r", encoding="utf-8") as f:
            raw = f.read().strip()
    except OSError:
        return None
    if raw == "max":
        return None
    try:
        return max(0, int(raw))
    except ValueError:
        return None


def cgroup_memory_headroom_bytes():
    """Bytes still available under the tightest enclosing cgroup v2 memory limit.

    Returns ``None`` when no numeric limit applies (unlimited container/host, or
    no cgroup v2 at all). The process's own cgroup and every ancestor are
    inspected because a limit is frequently set only on an ancestor scope, and
    the tightest ``memory.max - memory.current`` wins. The result is clamped at
    ``0``: a limit below current usage means "no headroom", never a negative
    budget (a negative budget would invert the KV-cache arithmetic downstream).
    """
    rel = _cgroup_self_path()
    if not rel:
        return None
    root = _cgroup_v2_root()
    parts = [p for p in rel.split("/") if p]
    tightest = None
    for depth in range(len(parts), -1, -1):
        directory = os.path.join(root, *parts[:depth]) if depth else root
        limit = _cgroup_int(directory, "memory.max")
        if limit is None:
            continue
        usage = _cgroup_int(directory, "memory.current")
        # An unreadable ``memory.current`` is NOT "zero bytes in use". ``or 0``
        # collapsed absent, unreadable, malformed and "max" into zero usage, so
        # headroom became the whole ``memory.max`` and the KV cache was sized
        # against a budget the process had already spent -- the kernel then kills
        # it instead of the caller seeing the named "not enough memory" error.
        # Usage we cannot prove is usage we must assume: fail closed.
        headroom = 0 if usage is None else limit - usage
        if tightest is None or headroom < tightest:
            tightest = headroom
    if tightest is None:
        return None
    return max(0, tightest)


def available_memory_bytes() -> int:
    """Best-effort amount of memory we may still use.

    On CPU hosts this is ``min(MemAvailable, cgroup headroom)``: ``MemAvailable``
    is host-wide and therefore blind to a container or systemd-scope limit, so a
    job inside ``MemoryMax=1G`` would otherwise size its KV cache against ~45 GiB
    and be OOM-killed instead of failing fast with a usable error.
    """
    if is_cuda():
        free, _ = torch.cuda.mem_get_info()
        return int(free)
    mem_available = _mem_available_bytes()
    headroom = cgroup_memory_headroom_bytes()
    if headroom is None:
        return mem_available
    return max(0, min(mem_available, headroom))


@functools.lru_cache(maxsize=1)
def cuda_device_count() -> int:
    return torch.cuda.device_count() if torch.cuda.is_available() else 0
