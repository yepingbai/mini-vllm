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


def _assert_available(ceiling=None, *, read=_mem_available) -> int:
    """Compare ``available_memory_bytes()`` to MemAvailable without a point race.

    The old assertions read ``/proc/meminfo`` a second time and demanded bit
    equality with the value the module had read a moment earlier.  MemAvailable
    moves under load (cycle 141035 saw ~1 MiB of drift: two different cases
    failed on two attempts, then a third run passed although nothing changed),
    so those tests failed at random while the code was right.  MemAvailable is
    measured *around* the call here and the result must land inside that window;
    a zero-width window is allowed, both reads can land in the same jiffy.

    ``ceiling`` is the cgroup headroom a fixture armed.  When it sits below the
    whole window it binds, so ``available_memory_bytes()`` must return it
    exactly -- that contract stays a point assertion.  When it sits above the
    window (or no limit is armed) the function returns the live reading and the
    window is the assertion.  A window that straddles the ceiling accepts
    either edge.
    """
    before = read()
    value = platform_mod.available_memory_bytes()
    after = read()
    low, high = min(before, after), max(before, after)
    if ceiling is None or high <= ceiling:
        assert low <= value <= high, (low, value, high)
    elif ceiling <= low:
        assert value == ceiling, (value, ceiling)
    else:
        assert value == ceiling or low <= value <= high, (low, value, high)
    return value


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

    value = _assert_available(ceiling=768 * MiB)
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

    _assert_available(ceiling=896 * MiB)


def test_unlimited_host_is_bit_identical_to_memavailable(cgroup_root, monkeypatch):
    """``max`` everywhere -> the old MemAvailable value, read inside a window."""
    _make_cgroup(cgroup_root, "/user.slice/run-y.scope", limit=None, current=123 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/run-y.scope")

    _assert_available()


def test_absent_cgroup_v2_falls_back_to_memavailable(cgroup_root, monkeypatch):
    """No v2 line in /proc/self/cgroup (v1/container) -> graceful fallback, no crash."""
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")

    _assert_available()


def test_missing_memory_max_falls_back_to_memavailable(cgroup_root, monkeypatch):
    """Unreadable/missing memory.max must not be read as a zero limit."""
    _make_cgroup(cgroup_root, "/user.slice/no-limit.scope", limit=None, current=0)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/no-limit.scope")

    _assert_available()


def test_one_mib_drift_between_the_two_reads_is_not_a_failure(cgroup_root, monkeypatch):
    """Regression: the old double read demanded bit equality across a live drift.

    MemAvailable moved ~1 MiB between two consecutive reads on a loaded host,
    and the module's single read landed in the middle of that window.  Equality
    against either edge is the bug; the window is the contract.
    """
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "")
    monkeypatch.setattr(platform_mod, "_mem_available_bytes", lambda: 513 * MiB)
    edges = iter([512 * MiB, 514 * MiB])

    def read() -> int:
        return next(edges, 514 * MiB)

    # The old assertion in every fallback test was exactly this pair-wise
    # equality, and it fails against both edges (513 != 512 and 513 != 514).
    assert platform_mod.available_memory_bytes() not in (512 * MiB, 514 * MiB)
    _assert_available(read=read)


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


@pytest.mark.parametrize("current", [None, "garbage\n", "max\n"])
def test_unreadable_memory_current_fails_closed(cgroup_root, monkeypatch, current):
    """Usage we cannot read must not become "nothing is used".

    ``memory.current`` is read with the same helper as ``memory.max``, so it can
    be absent, malformed, or literally "max". ``or 0`` turned all three into zero
    usage, headroom became the entire ``memory.max``, and the KV-cache sizer
    happily allocated 36 blocks against a 512 MiB scope that had 22 MiB left --
    the process was then OOM-killed instead of raising the named
    "not enough memory for the KV cache" error. Failing closed keeps the promise
    the docstring of ``available_memory_bytes`` makes.
    """
    _make_cgroup(cgroup_root, "/user.slice/blind.scope", limit=512 * MiB, current=current)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/blind.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 0
    assert platform_mod.available_memory_bytes() == 0


def test_a_readable_memory_current_is_still_subtracted(cgroup_root, monkeypatch):
    """Positive control: the fix must not throw away a readable usage figure."""
    _make_cgroup(cgroup_root, "/user.slice/readable.scope", limit=512 * MiB, current=490 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/readable.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 22 * MiB


# --------------------------------------------------------------------------- #
# memory.high: the ceiling a scope has when it has no memory.max
# --------------------------------------------------------------------------- #


def _write_high(directory, value):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "memory.high").write_text(f"{value}\n", encoding="utf-8")


def test_memory_high_without_memory_max_is_a_ceiling(cgroup_root, monkeypatch):
    """MemoryHigh=512M and no MemoryMax -> 22 MiB left, not "no limit"."""
    _make_cgroup(cgroup_root, "/user.slice/throttled.scope", limit=None, current=490 * MiB)
    _write_high(cgroup_root / "user.slice/throttled.scope", 512 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/throttled.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 22 * MiB


def test_memory_high_caps_host_wide_memavailable(cgroup_root, monkeypatch):
    """The consumer: a throttled scope must not budget against the whole host."""
    _make_cgroup(cgroup_root, "/user.slice/throttled.scope", limit=None, current=256 * MiB)
    _write_high(cgroup_root / "user.slice/throttled.scope", 1024 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/throttled.scope")
    monkeypatch.setattr(platform_mod, "_mem_available_bytes", lambda: 45 * 1024 * MiB)

    assert platform_mod.available_memory_bytes() == 768 * MiB


def test_memory_max_wins_where_it_is_also_present(cgroup_root, monkeypatch):
    """A hard max is the ceiling; high is only consulted in its absence."""
    _make_cgroup(cgroup_root, "/user.slice/both.scope", limit=2048 * MiB, current=256 * MiB)
    _write_high(cgroup_root / "user.slice/both.scope", 512 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/both.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 1792 * MiB


def test_memory_max_below_memory_high_is_not_inflated(cgroup_root, monkeypatch):
    """The if/else direction: a loose high must not widen a tight max."""
    _make_cgroup(cgroup_root, "/user.slice/tight.scope", limit=256 * MiB, current=128 * MiB)
    _write_high(cgroup_root / "user.slice/tight.scope", 1024 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/tight.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 128 * MiB


def test_case_e_high_alone_exceeded_is_skipped(cgroup_root, monkeypatch):
    """Already over a high with no max -> throttled, not hard-refused.

    Reporting 0 headroom here would turn a live, throttled process into a hard
    startup refusal; the honest reading is "no hard limit is armed".
    """
    _make_cgroup(cgroup_root, "/user.slice/already.scope", limit=None, current=512 * MiB)
    _write_high(cgroup_root / "user.slice/already.scope", 256 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/already.scope")
    monkeypatch.setattr(platform_mod, "_mem_available_bytes", lambda: 45 * 1024 * MiB)

    assert platform_mod.cgroup_memory_headroom_bytes() is None
    assert platform_mod.available_memory_bytes() == 45 * 1024 * MiB


def test_case_e_does_not_shadow_an_ancestor_memory_max(cgroup_root, monkeypatch):
    """A skipped throttled level must defer to a real max above it."""
    _make_cgroup(
        cgroup_root,
        "/user.slice/throttled.scope",
        limit=None,
        current=128 * MiB,
        ancestors={"/user.slice": (1024 * MiB, 256 * MiB)},
    )
    _write_high(cgroup_root / "user.slice/throttled.scope", 64 * MiB)
    monkeypatch.setattr(platform_mod, "_cgroup_self_path", lambda: "/user.slice/throttled.scope")

    assert platform_mod.cgroup_memory_headroom_bytes() == 768 * MiB
