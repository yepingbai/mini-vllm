"""Pins the contract of ``scripts/prelease_publish.py --check``.

``--check`` is documented as "verify only, write nothing" (module docstring and
``--help``).  It used to render ``make_dashboard.py`` straight into
``benchmarks/results/dashboard`` and always return 0, so a clean tree turned
dirty on ``--check`` and a stale dashboard was never reported.  These tests pin
the three properties that make the flag honest:

* no write into the working tree;
* exit 0 when the committed artifacts match a fresh render;
* exit 1 and a ``stale: <path>`` line when they do not.

The fresh render is produced from the *ledger*, so a drifted ledger shows up as
a stale dashboard.  The provenance header (branch, short sha, subject) and the
``generated_at`` stamp legitimately differ between the commit that recorded the
dashboard and whatever is checked out later -- including a bench branch -- and
must not be mistaken for staleness.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


@pytest.fixture()
def dashboard_copy(tmp_path, monkeypatch):
    """Point the checker at a throwaway copy of the committed dashboard."""
    for name in pp.DASHBOARD_FILES:
        source = pp.DASHBOARD / name
        if not source.exists():  # pragma: no cover - artifacts are committed
            pytest.skip(f"benchmarks/results/dashboard/{name} is missing")
        (tmp_path / name).write_text(source.read_text())
    monkeypatch.setattr(pp, "DASHBOARD", tmp_path)
    return tmp_path


def test_mask_volatile_blanks_the_stamp_and_every_provenance_value():
    subject = "release: something long enough to be truncated somewhere downstream"
    text = (
        f"badge: {subject[: pp._SUBJECT_WIDTH]} | {subject} | "
        f"bench-x @ deadbeef | 2026-11-30T16:21:36+0800 | 2026-11-30T08:21:36Z"
    )
    masked = pp.mask_volatile(text, [("bench-x", "deadbeef", subject)])

    assert "2026-11-30T16:21:36+0800" not in masked
    assert "2026-11-30T08:21:36Z" not in masked
    assert "deadbeef" not in masked
    assert "bench-x" not in masked
    assert subject not in masked
    assert "| |" not in masked  # the values were replaced, not deleted
    assert masked.count("<TIMESTAMP>") == 2


def test_fresh_dashboard_is_not_reported_stale(dashboard_copy):
    # The committed artifacts are exactly what the ledger's render produces, so
    # only the (masked) provenance header may differ.
    assert pp.stale_dashboard_paths([pp.git_provenance()]) == []


def test_a_drifted_dashboard_is_reported_stale(dashboard_copy):
    path = dashboard_copy / "dashboard.json"
    data = json.loads(path.read_text())
    data.setdefault("summary", {})["cumulative_speedup"] = 9.99
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))

    stale = pp.stale_dashboard_paths([pp.git_provenance()])

    assert stale == ["benchmarks/results/dashboard/dashboard.json"]


def test_check_never_writes_into_the_working_tree(dashboard_copy):
    before = {name: (dashboard_copy / name).read_bytes() for name in pp.DASHBOARD_FILES}

    pp.stale_dashboard_paths([pp.git_provenance()])

    after = {name: (dashboard_copy / name).read_bytes() for name in pp.DASHBOARD_FILES}
    assert after == before
    assert sorted(p.name for p in dashboard_copy.iterdir()) == sorted(pp.DASHBOARD_FILES)


def test_cli_exits_zero_on_a_clean_tree_and_one_when_stale(dashboard_copy, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check"])

    assert pp.main() == 0

    path = dashboard_copy / "dashboard.json"
    data = json.loads(path.read_text())
    data["summary"]["accepted"] = -1
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))

    assert pp.main() == 1


def test_cli_leaves_the_working_tree_clean():
    """The regression that motivated the fix: --check must not dirty the tree."""
    repo = Path(__file__).resolve().parent.parent
    if not (repo / ".git").exists():  # pragma: no cover - archive copies
        pytest.skip("not a git checkout")

    def dirty() -> str:
        return subprocess.run(
            ["git", "status", "--porcelain", "--", "benchmarks/results/dashboard"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    before = dirty()
    subprocess.run(
        [sys.executable, "scripts/prelease_publish.py", "--check", "--quiet"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dirty() == before
