"""available_memory_bytes() must honour cgroup v2 memory.max, not just MemAvailable.

MemAvailable in /proc/meminfo is host-wide: inside a container or a systemd
scope with MemoryMax=1G it still reports the whole machine (~45 GiB here), so
the KV-cache budget was sized ~45x too large and the process was OOM-killed
instead of failing with "not enough memory". These tests pin the fix without
depending on a live systemd scope: the cgroup root is a tmpdir and the
process's own cgroup path is injected through the ``_cgroup_self_path`` seam.
"""

import os

import pytest

from mini_vllm import platform as platform_mod

MiB = 1024**2


def _mem_available() -> int:
    with open("/proc/meminfo", "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    pytest.skip("/proc/meminfo has no MemAvailable on this host")


def _make_cgroup(tmp_path, path, *, limit, current=0, ancestors=None):
    """Build a fake cgroup v2 tree and point the module at it.

    ``ancestors`` maps a parent-relative path -> (limit, current); ``None`` for
    limit writes "max" (unlimited), and a missing file is simply not created.
    """
    entries = {path: (limit, current)}
    entries.update(ancestors or {})
    for rel, (lim, cur) in entries.items():
        directory = tmp_path / rel.strip("/")
        directory.mkdir(parents=True, exist_ok=True)
        if lim is not None:
            (directory / "memory.max").write_text(f"{lim}\n", encoding="utf-8")
        if cur is not None:
            (directory / "memory.current").write_text(f"{cur}\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def cgroup_root(tmp_path, monkeypatch):
    monkeypatch.setenv("MINI_VLLM_CGROUP_ROOT", str(tmp_path))
    return tmp_path


def test_scope_limit_caps_host_wide_memavailable(cgroup_root, monkeypatch):
    """MemoryMax=1G with 256 MiB used -> ~768 MiB, not the host's ~45 GiB."""
    _make_cgroup(cgroup_root, "/user.slice/run-x.scope", limit=1024 * MiB, current=256 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/run-x.scope")

    value = platform_mod.available_memory_bytes()
    assert value == min(_mem_available(), 768 * MiB)
    assert value <= 1024 * MiB


def test_tightest_ancestor_limit_wins(cgroup_root, monkeypatch):
    """A limit set only on an ancestor is still honoured, and the tightest wins."""
    _make_cgroup(
        cgroup_root,
        "/user.slice/app.slice/child.scope",
        limit=8 * 1024 * MiB,
        current=0,
        ancestors={
            "/user.slice": (1024 * MiB, 128 * MiB),
            "/": (None, None),  # root reports "max" -> unlimited, must be ignored
        },
    )
    monkeypatch.setattr(
        platform_mod, "_cgroup_self_path", lambda: "/user.slice/app.slice/child.scope"
    )

    assert platform_mod.available_memory_bytes() == min(_mem_available(), 896 * MiB)


def test_unlimited_host_is_bit_identical_to_memavailable(cgroup_root, monkeypatch):
    """``max`` everywhere -> exactly the old MemAvailable value, bit for bit."""
    _make_cgroup(cgroup_root, "/user.slice/run-y.scope", limit=None, current=123 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/run-y.scope")
    # MemAvailable moves by hundreds of KiB between two reads on a busy box; pin it
    # so "bit identical" is a statement about the fallback, not about the clock.
    monkeypatch.setattr(platform_mod, "_mem_available_bytes", lambda: HOST_AVAILABLE)

    assert platform_mod.available_memory_bytes() == HOST_AVAILABLE


def test_absent_cgroup_v2_falls_back_to_memavailable(cgroup_root, monkeypatch):
    """No v2 line in /proc/self/cgroup (v1/container) -> graceful fallback, no crash."""
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")

    assert platform_mod.available_memory_bytes() == _mem_available()


def test_missing_memory_max_falls_back_to_memavailable(cgroup_root, monkeypatch):
    """Unreadable/missing memory.max must not be read as a zero limit."""
    _make_cgroup(cgroup_root, "/user.slice/no-limit.scope", limit=None, current=0)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/no-limit.scope")

    assert platform_mod.available_memory_bytes() == _mem_available()


def test_limit_below_usage_clamps_to_zero_not_negative(cgroup_root, monkeypatch):
    """Already over the limit -> 0 headroom (clamp), never a negative budget."""
    _make_cgroup(cgroup_root, "/user.slice/over.scope", limit=256 * MiB, current=512 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/over.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 0
    assert platform_mod.available_memory_bytes() == 0


def test_headroom_is_none_when_no_limit_applies(tmp_path, monkeypatch):
    """Pure helper contract: ``None`` (not 0) means "no cgroup limit"."""
    monkeypatch.setenv("MINI_VLLM_CGROUP_ROOT", str(tmp_path))
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")
    assert platform_mod.cgroup_memory_headroom_bytes() is None


# --- cgroup v1 / hybrid: the v2 reader alone silently misses these hosts -------

HOST_AVAILABLE = 45 * 1024 * MiB  # fixed so the assertions do not race MemAvailable
_V1_UNLIMITED = 9223372036854771712  # what v1 actually writes instead of "max"


def _make_cgroup_v1(tmp_path, path, *, limit, current=0, ancestors=None):
    """Build a fake cgroup v1 memory tree (memory.limit_in_bytes / .usage_in_bytes)."""
    entries = {path: (limit, current)}
    entries.update(ancestors or {})
    for rel, (lim, cur) in entries.items():
        directory = tmp_path / rel.strip("/")
        directory.mkdir(parents=True, exist_ok=True)
        if lim is not None:
            (directory / "memory.limit_in_bytes").write_text(f"{lim}\n", encoding="utf-8")
        if cur is not None:
            (directory / "memory.usage_in_bytes").write_text(f"{cur}\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def cgroup_v1_root(tmp_path, monkeypatch):
    monkeypatch.setenv("MINI_VLLM_CGROUP_V1_ROOT", str(tmp_path))
    # MemAvailable is live and moves by hundreds of KiB between two reads, so pin
    # it: these tests are about the cgroup reader, not about /proc/meminfo.
    monkeypatch.setattr(platform_mod, "_mem_available_bytes", lambda: HOST_AVAILABLE)
    return tmp_path


def test_v1_only_host_limit_caps_host_wide_memavailable(cgroup_v1_root, monkeypatch):
    """No ``0::`` line at all (v1 host): ``memory.limit_in_bytes=1G`` must win.

    On the pristine code this returns host-wide MemAvailable (45 GiB here), i.e.
    a 1 GiB container sizes its KV pool ~60x too large and is OOM-killed.
    """
    _make_cgroup_v1(cgroup_v1_root, "/docker/abc", limit=1024 * MiB, current=256 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")  # no v2 line
    monkeypatch.setattr(platform_mod, "_cgroup_v1_self_path", lambda: "/docker/abc")

    assert platform_mod.available_memory_bytes() == 768 * MiB


def test_hybrid_host_memory_controller_on_v1_is_honoured(cgroup_v1_root, monkeypatch):
    """v2 line exists but carries no ``memory.max`` (controller stays on v1)."""
    monkeypatch.setenv("MINI_VLLM_CGROUP_ROOT", str(cgroup_v1_root / "unused-v2"))
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/app.scope")
    _make_cgroup_v1(cgroup_v1_root, "/user.slice/app.scope", limit=2048 * MiB, current=0)
    monkeypatch.setattr(platform_mod, "_cgroup_v1_self_path", lambda: "/user.slice/app.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 2048 * MiB
    assert platform_mod.available_memory_bytes() == 2048 * MiB


def test_v1_unlimited_sentinel_is_not_a_limit(cgroup_v1_root, monkeypatch):
    """v1 writes ~2**63-4096 for "unlimited"; it must read as "no limit", not 8 EiB."""
    _make_cgroup_v1(cgroup_v1_root, "/docker/abc", limit=_V1_UNLIMITED, current=512 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")
    monkeypatch.setattr(platform_mod, "_cgroup_v1_self_path", lambda: "/docker/abc")

    assert platform_mod.cgroup_v1_memory_headroom_bytes() is None
    assert platform_mod.available_memory_bytes() == HOST_AVAILABLE


def test_tightest_v1_ancestor_wins_and_both_versions_are_compared(cgroup_v1_root, monkeypatch):
    """A v1 limit on an ancestor and a wider v2 limit: the tighter one wins."""
    v2_root = cgroup_v1_root / "v2"
    (v2_root / "a" / "b").mkdir(parents=True)
    (v2_root / "a" / "b" / "memory.max").write_text(f"{16 * 1024 * MiB}\n")
    (v2_root / "a" / "b" / "memory.current").write_text("0\n")
    monkeypatch.setenv("MINI_VLLM_CGROUP_ROOT", str(v2_root))
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/a/b")

    _make_cgroup_v1(
        cgroup_v1_root, "/a/b", limit=4096 * MiB, current=0,
        ancestors={"/a": (1024 * MiB, 0)},
    )
    monkeypatch.setattr(platform_mod, "_cgroup_v1_self_path", lambda: "/a/b")

    assert platform_mod.cgroup_memory_headroom_bytes() == 1024 * MiB


def test_absent_v1_controller_is_none_not_zero(cgroup_v1_root, monkeypatch):
    """No ``memory`` field in /proc/self/cgroup -> None, and no crash."""
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")
    monkeypatch.setattr(platform_mod, "_cgroup_v1_self_path", lambda: "")

    assert platform_mod.cgroup_v1_memory_headroom_bytes() is None
    assert platform_mod.available_memory_bytes() == HOST_AVAILABLE
