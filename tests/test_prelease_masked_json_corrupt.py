"""``--check`` must name a corrupt dashboard artifact, not die on it.

``stale_dashboard_paths`` parsed both sides of every ``dashboard.json`` compare
through ``_masked_json`` with no ``try``: one unreadable committed artifact
raised ``JSONDecodeError`` out of ``--check`` (and a ``TypeError`` if the JSON
was legal but not an object), so the traceback named no file *and*
``stale_derived_paths`` never reached the registry/trend checks that follow it.
The parse failure now surfaces as ``MaskedJsonError`` and the caller turns it
into one ``(unreadable: ...)`` entry and keeps checking the rest.
"""

from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402

DASHBOARD_REL = "benchmarks/results/dashboard"


@pytest.mark.parametrize("blob", ["", "not json", '{"perf_index": ', "{\"a\": 1,}"])
def test_masked_json_rejects_invalid_json(blob):
    with pytest.raises(pp.MaskedJsonError) as raised:
        pp._masked_json(blob, [])
    assert "not valid JSON" in str(raised.value)
    # ValueError keeps the historical contract for any ``except ValueError``.
    assert isinstance(raised.value, ValueError)


@pytest.mark.parametrize("blob", ["[]", '"x"', "3", "null", "true"])
def test_masked_json_rejects_json_that_is_not_an_object(blob):
    with pytest.raises(pp.MaskedJsonError) as raised:
        pp._masked_json(blob, [])
    assert "expected a JSON object" in str(raised.value)
    assert type(json.loads(blob)).__name__ in str(raised.value)


def test_masked_json_still_drops_the_stamp_and_normalises_git():
    blob = json.dumps(
        {
            "generated_at": "2026-12-12T04:46:11+0800",
            "git": {"branch": "prerelease", "head_sha": "deadbeef", "head_subject": "release: x"},
            "perf_index": 1.0,
        }
    )
    assert pp._masked_json(blob, []) == {
        "git": {"branch": "<BRANCH>", "head_sha": "<SHA>", "head_subject": "<SUBJECT>"},
        "perf_index": 1.0,
    }


def _render_fixture(tmp_path, committed_json: str, committed_html: str = "<html>same</html>"):
    """Wire ``stale_dashboard_paths`` to a temp render and a temp committed copy."""
    fresh = tmp_path / "fresh"
    committed = tmp_path / "committed"
    fresh.mkdir()
    committed.mkdir()
    fresh_json = json.dumps(
        {
            "generated_at": "2026-12-12T04:46:11+0800",
            "git": {"branch": "prerelease", "head_sha": "deadbeef", "head_subject": "release: x"},
            "perf_index": 1.0,
        }
    )
    (fresh / "dashboard.json").write_text(fresh_json, encoding="utf-8")
    (fresh / "index.html").write_text("<html>same</html>", encoding="utf-8")
    (committed / "dashboard.json").write_text(committed_json, encoding="utf-8")
    (committed / "index.html").write_text(committed_html, encoding="utf-8")

    def no_render(cmd, **kwargs):
        return None

    pp_original = (pp.DASHBOARD, pp.run, pp.tempfile)
    pp.DASHBOARD = committed
    pp.run = no_render
    pp.tempfile = type("T", (), {"TemporaryDirectory": lambda **kw: contextlib.nullcontext(str(fresh))})
    return pp_original


@pytest.mark.parametrize("payload", ["{", "[]", '"x"'])
def test_check_reports_a_corrupt_dashboard_json_and_keeps_checking(tmp_path, payload):
    original = _render_fixture(tmp_path, payload, committed_html="<html>STALE</html>")
    try:
        stale = pp.stale_dashboard_paths([])
    finally:
        pp.DASHBOARD, pp.run, pp.tempfile = original

    assert stale[0].startswith(f"{DASHBOARD_REL}/dashboard.json (unreadable:")
    # The non-JSON compare after the failure still ran, so a second stale file is
    # reported instead of being swallowed by the exception.
    assert any(entry.startswith(f"{DASHBOARD_REL}/index.html") for entry in stale[1:]), stale


def test_check_still_accepts_a_stamp_only_difference(tmp_path):
    committed = json.dumps(
        {
            "generated_at": "2026-01-01T00:00:00+0800",
            "git": {"branch": "prerelease", "head_sha": "deadbeef", "head_subject": "release: x"},
            "perf_index": 1.0,
        }
    )
    original = _render_fixture(tmp_path, committed)
    try:
        stale = pp.stale_dashboard_paths([])
    finally:
        pp.DASHBOARD, pp.run, pp.tempfile = original

    assert stale == []
