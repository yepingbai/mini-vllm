"""Tests for the trend-page figure arm."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _trend_page_figures_resolve_unbound as arm  # noqa: E402


def _write(root: Path, text: str, figures=("figs/perf_trend.svg",)) -> None:
    d = root / "benchmarks" / "results"
    d.mkdir(parents=True, exist_ok=True)
    (d / "PERF_TREND.md").write_text(text, encoding="utf-8")
    for figure in figures:
        target = d / figure
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("<svg/>", encoding="utf-8")


def test_no_page_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_link_that_resolves_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "![trend](figs/perf_trend.svg)\n")
    assert arm(tmp_path) == []


def test_a_plain_link_that_resolves_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "[trend](figs/perf_trend.svg)\n")
    assert arm(tmp_path) == []


def test_a_missing_figure_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "![trend](figs/perf_abs.svg)\n", figures=("figs/perf_trend.svg",))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "figs/perf_abs.svg" in rows[0]


def test_each_missing_figure_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "![a](figs/a.svg)\n![b](figs/b.svg)\n", figures=())
    assert len(arm(tmp_path)) == 2


def test_a_repeated_link_is_read_once(tmp_path: Path) -> None:
    _write(tmp_path, "![a](figs/absent.svg)\n![a](figs/absent.svg)\n", figures=())
    assert len(arm(tmp_path)) == 1


def test_a_remote_link_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "![x](https://example.invalid/x.svg)\n", figures=())
    assert arm(tmp_path) == []


def test_an_anchor_link_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, "![x](#section)\n", figures=())
    assert arm(tmp_path) == []


def test_a_link_climbing_out_of_results_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "![x](../../outside.svg)\n", figures=())
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "outside the results directory" in rows[0]


def test_a_page_without_links_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "# trend\n\nno figures yet\n", figures=())
    assert arm(tmp_path) == []


def test_an_empty_page_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "", figures=())
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_trend_page_figures_resolve_unbound(root)" in text
    assert "bad_trend_page_figures_resolve" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "the trend page links a figure that is not on disk" in text
