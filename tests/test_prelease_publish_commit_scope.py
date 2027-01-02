"""``--commit`` must stage artifacts and nothing else.

``prelease_publish.py --commit`` runs ``git add -A benchmarks``.  The subtree is
not all artifacts: it also holds the renderers (``make_trend.py``,
``make_live_dashboard.py``, ``bench_gate.py``, ``make_figs.py``), the golden data
and the harness itself.  Run 209999's publish commit therefore carried a
half-written edit to ``benchmarks/make_trend.py`` -- under a message that says
"publish artifacts", so nothing about it invites review, and the next regenerate
silently changes the trend numbers.

The tool knows exactly which paths it renders (``benchmarks/results/``,
``benchmarks/ledger/``, ``benchmarks/figs/`` and ``benchmarks/PERF_TREND.md``), so
the fix is to read ``git status --porcelain`` before staging and refuse when
anything outside that set is dirty.  ``--commit`` stays a local operation; the
refusal is exit 3 and happens before the first ``git add``.
"""

from __future__ import annotations

import sys

import pytest

from scripts import prelease_publish as pp


# --------------------------------------------------------------------------- #
# T1 -- the owned set is exactly the rendered artifacts
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "path",
    [
        "benchmarks/results/gates/202002/no_gate.json",
        "benchmarks/results/versions/v010/manifest.json",
        "benchmarks/results/dashboard/live.html",
        "benchmarks/ledger/202002.json",
        "benchmarks/figs/trend.png",
        "benchmarks/PERF_TREND.md",
    ],
)
def test_a_rendered_artifact_is_owned(path):
    assert pp.is_derived_artifact(path)
    assert pp.commit_sweep_violations(f" M {path}\n") == []


@pytest.mark.parametrize(
    "path",
    [
        # The file that was actually swept by run 209999's publish commit.
        "benchmarks/make_trend.py",
        "benchmarks/make_live_dashboard.py",
        "benchmarks/bench_gate.py",
        "benchmarks/golden/golden.json",
        "mini_vllm/config.py",
        "docs/TEAM_PROTOCOL.md",
        "tests/test_token_id_tokenizer_bound.py",
    ],
)
def test_a_source_file_is_not_owned(path):
    assert pp.commit_sweep_violations(f" M {path}\n") == [path]


# --------------------------------------------------------------------------- #
# T2 -- porcelain parsing: renames, quotes, untracked, mixed trees
# --------------------------------------------------------------------------- #
def test_a_rename_is_judged_on_both_sides():
    # The old side is the one `git add -A benchmarks` would delete from history.
    assert pp.commit_sweep_violations("R  benchmarks/make_figs.py -> benchmarks/results/figs/x.py\n") == [
        "benchmarks/make_figs.py"
    ]
    assert pp.commit_sweep_violations("R  benchmarks/results/a.json -> benchmarks/results/b.json\n") == []


def test_a_quoted_path_with_a_space_is_unquoted():
    assert pp.commit_sweep_violations(' M "benchmarks/results/dashboard/live cycles.html"\n') == []
    assert pp.commit_sweep_violations(' M "benchmarks/my script.py"\n') == ["benchmarks/my script.py"]


def test_untracked_and_staged_entries_are_both_checked():
    porcelain = (
        "?? benchmarks/ledger/202002.json\n"
        "M  benchmarks/results/gate_registry.json\n"
        "?? benchmarks/scratch_notes.py\n"
    )
    assert pp.commit_sweep_violations(porcelain) == ["benchmarks/scratch_notes.py"]


def test_a_clean_tree_and_junk_lines_are_ignored():
    assert pp.commit_sweep_violations("") == []
    assert pp.commit_sweep_violations("garbage\n M\n") == []


# --------------------------------------------------------------------------- #
# T3 -- the refusal lands before the first git write
# --------------------------------------------------------------------------- #
def test_main_refuses_before_staging_a_foreign_path(monkeypatch, capsys):
    calls: list[tuple[str, ...]] = []

    def fake_git(*args, **kwargs):
        calls.append(args)
        if args[:2] == ("rev-parse", "--abbrev-ref"):
            return "prerelease"
        if args[:2] == ("status", "--porcelain"):
            return " M benchmarks/make_trend.py\n M benchmarks/results/gates/0/no_gate.json\n"
        if args[:1] in {("add",), ("commit",)}:
            raise AssertionError(f"git {args} ran before the refusal")
        # The renderers legitimately run before the commit block; they are read
        # only for this test and their absence of output does not matter.
        return ""

    monkeypatch.setattr(pp, "git", fake_git)
    monkeypatch.setattr(pp, "read_ledger", lambda: [])
    monkeypatch.setattr(
        sys,
        "argv",
        ["prelease_publish.py", "--commit", "--no-trend", "--no-dashboard", "--no-registry"],
    )

    assert pp.main() == 3
    out = capsys.readouterr().out
    assert "benchmarks/make_trend.py" in out
    assert "refusing to sweep" in out
    # No `git add` / `git commit` was attempted, so the half-written source file
    # is still in the working tree where its author left it.
    assert not [c for c in calls if c[:1] in {("add",), ("commit",)}]
