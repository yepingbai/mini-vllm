"""``prelease_publish.py --check`` must compare the trend report and its figures.

``benchmarks/results/PERF_TREND.md`` and ``figs/perf_{trend,abs}.svg`` have one
writer (``benchmarks/make_trend.py``).  ``make_dashboard.py`` used to rewrite
the two SVGs with a different renderer, and ``--check`` rendered the dashboard
with ``--no-figs`` and never looked at the trend outputs at all -- so a figure
the publisher never produced was reported "up to date".  These tests pin the
repaired contract through the real CLI entry point: an intact copy exits 0 and
says so; a single corrupted figure makes ``--check`` exit non-zero, name the
file, and report both sizes.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def trend_copy(tmp_path, monkeypatch):
    """Point the trend check at a throwaway copy of the committed outputs.

    The dashboard, live boards and registry are out of scope here and already
    covered by ``tests/test_prelease_check.py``; stub their checks out so the
    exit code depends only on the trend artifacts.
    """
    results = REPO / "benchmarks" / "results"
    (tmp_path / "figs").mkdir()
    shutil.copyfile(results / "PERF_TREND.md", tmp_path / "PERF_TREND.md")
    for name in pp.FIG_FILES:
        shutil.copyfile(results / "figs" / name, tmp_path / "figs" / name)

    monkeypatch.setattr(pp, "PERF_TREND", tmp_path / "PERF_TREND.md")
    monkeypatch.setattr(pp, "FIG_DIR", tmp_path / "figs")
    monkeypatch.setattr(pp, "stale_derived_paths", lambda provenances: pp.stale_trend_paths())
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--check"])
    return tmp_path


def test_an_intact_tree_reports_the_trend_outputs_up_to_date(trend_copy, capsys):
    assert pp.main() == 0
    out = capsys.readouterr().out
    assert "up to date" in out
    assert "stale:" not in out


def test_a_corrupted_trend_figure_is_named_and_fails(trend_copy, capsys):
    (trend_copy / "figs" / "perf_trend.svg").write_text("x")

    assert pp.main() != 0
    out = capsys.readouterr().out
    assert "benchmarks/results/figs/perf_trend.svg" in out
    assert "committed 1 B" in out
    assert "STALE" in out
