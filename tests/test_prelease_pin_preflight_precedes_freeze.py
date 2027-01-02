"""The pin preflight must fire before the version freeze, not after it.

`scripts/prelease_publish.py` decides, in `main()`, whether the registry it is
about to write agrees with `MEASURED_UNSTABLE`.  That decision was taken in step
2, i.e. *after* 0g stamped `gates/<run>/pytest.json` and after step 1 ran
`version_snapshot.py --latest`, which publishes an immutable `versions/vNNN`
bundle by rename (`scripts/version_snapshot.py:775`).  A cycle whose new row
moved the derived G4 set therefore froze a version and *then* refused with rc=1:
a version number consumed by a run that declined to publish, and a bundle the
next cycle's `git add -A benchmarks` would sweep into an unrelated commit.

The fix is a relocation, not a new predicate: the same `unstable_pin_problem`
call is also evaluated in the 0d preflight block, on the registry already built
in memory there.  These tests pin the three things that relocation claims:

* a drifted pin refuses before the freeze (no `version_snapshot --latest`);
* `--check` carries the writer's verdict on the drifted shape instead of
  previewing green;
* a matching pin still lets the run through (the preflight is not always-on),
  and an archive whose registry cannot be built never reaches the pin at all.
"""

from __future__ import annotations

import sys

import pytest

from scripts import gate_registry as registry_module
from scripts import prelease_publish


def registry_of(*statuses: tuple[str, bool | None]) -> dict:
    return {
        "entries": [
            {"run_id": run_id, "structural_g4": structural_g4}
            for run_id, structural_g4 in statuses
        ],
        "summary": {"entries": len(statuses)},
    }


class Boom(AssertionError):
    """Reaching the guarded step is the failure, so it raises with its own name."""


def _result(stdout: str = "") -> object:
    return type("P", (), {"stdout": stdout, "returncode": 0})()


def install(monkeypatch, registry, calls, *, write=None):
    """Stub every writer and probe except the ones under test.

    Narrow on purpose: ``git`` answers only the branch probe, because a
    catch-all stub makes an earlier refusal fire and the test then passes
    without reaching the preflight.
    """

    def fake_git(*argv, **_kw):
        if argv[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        return ""

    def fake_py(*argv, **_kw):
        calls.append(("py",) + argv)
        return _result()

    def fake_run(*argv, **_kw):
        calls.append(("run",) + argv)
        return _result()

    def refuse_write(*_a, **_k):
        raise Boom("the registry was written")

    monkeypatch.setattr(registry_module, "build_registry", lambda *a, **k: registry)
    monkeypatch.setattr(registry_module, "write_registry", write or refuse_write)
    monkeypatch.setattr(prelease_publish, "stamp_run_tree", lambda *a, **k: (_ for _ in ()).throw(Boom("the gate record was stamped")))
    for name, value in (
        ("read_ledger", lambda: {}),
        ("unrecorded_gate_dir", lambda: None),
        ("unreadable_release_manifest", lambda: None),
        ("published_tree_problem_before_freeze", lambda: None),
        ("archive_proposal_mismatches", lambda: []),
        ("unfrozen_bundles", lambda: []),
        ("stale_registry_paths", lambda *a, **k: []),
        ("git", fake_git),
        ("run", fake_run),
        ("py", fake_py),
    ):
        monkeypatch.setattr(prelease_publish, name, value, raising=False)


def test_a_drifted_pin_refuses_before_the_freeze(monkeypatch, capsys):
    calls: list[tuple[str, ...]] = []
    install(monkeypatch, registry_of(("pinned", False), ("brand-new", False)), calls)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--no-trend", "--no-dashboard"])

    code = prelease_publish.main()

    captured = capsys.readouterr()
    assert code == 1, captured.out + captured.err
    assert "unstable pin drift" in captured.out
    assert "brand-new" in captured.out
    assert ("py", "scripts/version_snapshot.py", "--latest") not in calls
    assert "the gate record was stamped" not in captured.err
    assert "the registry was written" not in captured.err


def test_check_mode_carries_the_writer_verdict(monkeypatch, capsys):
    """The 191509 shape: pin literal stale, registry artifacts freshly rendered.

    On that tree `--check` used to return 0 while the writer refused, so the
    preview promised a publish that could not happen.
    """
    calls: list[tuple[str, ...]] = []
    install(monkeypatch, registry_of(("pinned", False), ("brand-new", False)), calls)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check", "--no-trend", "--no-dashboard"])

    code = prelease_publish.main()

    captured = capsys.readouterr()
    assert code == 1, captured.out + captured.err
    assert "unstable pin drift" in captured.out


def test_a_matching_pin_still_freezes(monkeypatch, capsys):
    """The control: the relocated preflight must not block a healthy round."""
    calls: list[tuple[str, ...]] = []
    registry = registry_of(("pinned", False))
    install(monkeypatch, registry, calls, write=lambda *a, **k: registry)
    monkeypatch.setattr(prelease_publish, "pinned_unstable_ids", lambda *a, **k: ("pinned",))
    monkeypatch.setattr(sys, "argv", [
        "prelease_publish.py", "--no-trend", "--no-dashboard", "--no-registry",
    ])

    code = prelease_publish.main()

    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err
    assert "unstable pin drift" not in captured.out
    assert ("py", "scripts/version_snapshot.py", "--latest") in calls


def test_an_unbuildable_registry_never_reaches_the_pin(monkeypatch):
    """A corrupt archive must keep its own message, not a fabricated pin verdict."""

    def refuse_pin(*_a, **_k):
        raise AssertionError("the pin was read on a registry that could not be built")

    def unbuildable(*_a, **_k):
        raise ValueError("unparseable row")

    def fake_git(*argv, **_kw):
        # Only the branch probe: a catch-all "prerelease" makes the append-only
        # ledger check fire first and the test then proves nothing (191509 trap).
        if argv[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        return ""

    monkeypatch.setattr(registry_module, "build_registry", unbuildable)
    monkeypatch.setattr(prelease_publish, "pinned_unstable_ids", refuse_pin)
    for name, value in (
        ("read_ledger", lambda: {}),
        ("unrecorded_gate_dir", lambda: None),
        ("unreadable_release_manifest", lambda: None),
        ("git", fake_git),
    ):
        monkeypatch.setattr(prelease_publish, name, value, raising=False)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check", "--no-trend", "--no-dashboard"])

    with pytest.raises(ValueError):
        prelease_publish.main()


def test_the_relocated_check_precedes_the_freeze_in_the_source():
    with open(prelease_publish.__file__, encoding="utf-8") as handle:
        text = handle.read()
    # The committed-archive scope keeps synthetic fixtures out of this branch;
    # only the real archive is asked to satisfy the pin.
    hoisted = text.index('committed_archive and "entries" in preflight:')
    check = text.index("pin_problem = unstable_pin_problem(preflight)", hoisted)
    freeze = text.index('py("scripts/version_snapshot.py", "--latest")')
    assert hoisted < check < freeze
    # The write-time belt-and-braces stays: the shipped pin test pins its order.
    assert text.index("problem = unstable_pin_problem(registry)", check) > check
