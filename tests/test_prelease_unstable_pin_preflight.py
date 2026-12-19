"""A writing publish must not ship a registry its own pin test rejects.

`tests/test_gate_registry.py` asserts, order-sensitively, that the derived
G4=false set equals the `MEASURED_UNSTABLE` literal.  `prelease_publish.py`
rewrote `GATE_REGISTRY.md`/`gate_registry.json` and reported only the *invariant*,
never that pin, so a run whose new accepted row moved the derived set exited 0
and left the mismatch for the test suite to find afterwards (incident 191509).

The preflight therefore has to (a) read the literal without importing the test,
(b) derive the set exactly as the test does, (c) refuse before the write, and
(d) refuse when the literal cannot be read at all -- a pin it cannot see is not
a pin it may assume holds.
"""

from __future__ import annotations

import sys

import pytest

from scripts import gate_registry, prelease_publish


def registry_of(*statuses: tuple[str, bool | None]) -> dict:
    """A registry whose entries carry only what the preflight reads."""
    return {
        "entries": [
            {"run_id": run_id, "structural_g4": structural_g4}
            for run_id, structural_g4 in statuses
        ],
        "summary": {"entries": len(statuses)},
    }


def test_the_pin_is_read_as_an_ordered_tuple():
    pinned = prelease_publish.pinned_unstable_ids()
    assert isinstance(pinned, tuple)
    assert len(pinned) >= 29
    assert all(isinstance(run_id, str) for run_id in pinned)


def test_the_pin_matches_the_registry_the_ledger_derives():
    """The data source is live: today's archive and the literal agree."""
    pinned = prelease_publish.pinned_unstable_ids()
    derived = [
        row["run_id"]
        for row in gate_registry.build_registry()["entries"]
        if row["structural_g4"] is False
    ]
    assert derived == list(pinned)


def test_a_matching_set_is_not_a_problem():
    registry = registry_of(("a", True), ("b", False), ("c", None))
    assert prelease_publish.unstable_pin_problem(registry, ("b",)) is None


def test_a_null_structural_g4_is_never_a_pin_member():
    """no_gate rows land as null; appending one must not trip this."""
    registry = registry_of(("b", False), ("no-gate", None))
    assert prelease_publish.unstable_pin_problem(registry, ("b",)) is None


def test_a_newly_unstable_row_is_refused_before_the_write():
    registry = registry_of(("b", False), ("new", False))
    problem = prelease_publish.unstable_pin_problem(registry, ("b",))
    assert problem is not None
    assert "derived but not pinned: new" in problem


def test_a_row_that_stopped_being_unstable_is_refused_too():
    registry = registry_of(("b", True))
    problem = prelease_publish.unstable_pin_problem(registry, ("b",))
    assert problem is not None
    assert "pinned but not derived: b" in problem


def test_a_pure_reordering_is_refused_as_order_sensitive():
    registry = registry_of(("y", False), ("x", False))
    problem = prelease_publish.unstable_pin_problem(registry, ("x", "y"))
    assert problem is not None
    assert "order-sensitive" in problem


def test_the_refusal_carries_a_pasteable_tuple():
    registry = registry_of(("y", False), ("x", False))
    problem = prelease_publish.unstable_pin_problem(registry, ())
    assert "MEASURED_UNSTABLE = (" in problem
    assert problem.index('"y",') < problem.index('"x",')


def test_an_unreadable_literal_is_a_refusal_not_a_skip(tmp_path, monkeypatch):
    """Fail closed: no literal means no evidence the pin holds."""
    empty = tmp_path / "test_gate_registry.py"
    empty.write_text("MEASURED_OTHER = ()\n", encoding="utf-8")
    assert prelease_publish.pinned_unstable_ids(empty) is None
    monkeypatch.setattr(prelease_publish, "PIN_TEST", empty)
    problem = prelease_publish.unstable_pin_problem(registry_of(("b", False)))
    assert problem is not None
    assert "cannot read MEASURED_UNSTABLE" in problem


@pytest.mark.parametrize(
    "body",
    [
        # built by concatenation, not a literal tuple
        'MEASURED_UNSTABLE = ("a") + ("b",)\n',
        # dynamic: not statically knowable
        "MEASURED_UNSTABLE = tuple(load_ids())\n",
        # a list, not the tuple the test compares against
        'MEASURED_UNSTABLE = ["a"]\n',
        # non-string member
        "MEASURED_UNSTABLE = (1, 2)\n",
        # syntax error
        "MEASURED_UNSTABLE = (\n",
    ],
)
def test_only_a_literal_tuple_of_strings_is_readable(tmp_path, body):
    candidate = tmp_path / "test_gate_registry.py"
    candidate.write_text(body, encoding="utf-8")
    assert prelease_publish.pinned_unstable_ids(candidate) is None


def test_a_missing_file_is_unreadable_not_empty(tmp_path):
    assert prelease_publish.pinned_unstable_ids(tmp_path / "absent.py") is None


def test_the_refusal_precedes_the_registry_write_in_the_source():
    """Order in the writing branch, not just the helper's verdict."""
    with open(prelease_publish.__file__, encoding="utf-8") as handle:
        text = handle.read()
    check = text.index("problem = unstable_pin_problem(registry)")
    write = text.index("registry = gate_registry.write_registry()")
    refusal = text.index("return 1", check)
    assert check < refusal < write


def test_a_writing_run_refuses_before_it_rewrites_the_registry(monkeypatch, capsys):
    """The negative control: a drifted registry must stop the writing path.

    The stubs are deliberately narrow: ``git`` answers the branch probe and
    nothing else, because a catch-all stub makes an *earlier* refusal (the
    append-only ledger check) fire and the test then passes without ever
    reaching the preflight -- the pass-on-the-wrong-reason failure this file
    exists to prevent.
    """
    from scripts import gate_registry as registry_module

    drift = registry_of(("pinned", False), ("brand-new", False))

    def fake_git(*argv, **_kw):
        if argv[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        return ""

    monkeypatch.setattr(registry_module, "build_registry", lambda *a, **k: drift)
    monkeypatch.setattr(
        registry_module,
        "write_registry",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("the registry was written")),
    )
    for name, value in (
        ("read_ledger", lambda: {}),
        ("unrecorded_gate_dir", lambda: None),
        ("unreadable_release_manifest", lambda: None),
        ("published_tree_problem_before_freeze", lambda: None),
        ("archive_proposal_mismatches", lambda: []),
        ("unfrozen_bundles", lambda: []),
        ("git", fake_git),
        ("run", lambda *a, **k: type("P", (), {"stdout": "", "returncode": 0})()),
        ("py", lambda *a, **k: type("P", (), {"stdout": "", "returncode": 0})()),
    ):
        monkeypatch.setattr(prelease_publish, name, value, raising=False)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--no-trend", "--no-dashboard"])

    code = prelease_publish.main()

    captured = capsys.readouterr()
    assert code == 1, captured.out + captured.err
    assert "unstable pin drift" in captured.out
    assert "derived but not pinned" in captured.out
    assert "brand-new" in captured.out
    assert "the registry was written" not in captured.err
