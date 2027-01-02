"""A41/A209/A211/A212: an undecodable frozen dashboard.html is a finding, never a crash.

Each of the four arms that reads ``benchmarks/results/versions/vNNN/dashboard.html``
opens it as strict UTF-8 and caught only ``OSError``, so a page that is not valid
UTF-8 raised ``UnicodeDecodeError`` out of ``run()`` -- there is no ``try`` around
the arm list -- and every ERROR recorded before that arm, the ``RESULT:`` line and
the exit code were discarded with it.  The previous round closed the same fail-open
for ``README.md`` (A215/A218); this closes it for the frozen page those four arms
share.  Sibling reads in the same arms (``manifest.json``, ``ledger.jsonl``,
``trend.json``) already catch ``(OSError, ValueError)``, and ``A98`` already lists
``UnicodeDecodeError`` explicitly, so the page readers were the only gap.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BAD = b"\xff\xfe<html>"


def _tree(tmp_path):
    base = tmp_path / "repo" / "benchmarks"
    vdir = base / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    (base / "ledger").mkdir()
    (base / "ledger" / "211111.json").write_text(json.dumps(
        {"run_id": "211111", "created_at": "2026-12-01T00:00:00+0800",
         "decision": "accepted", "perf_index": 1.0503}))
    (vdir / "dashboard.html").write_bytes(BAD)
    (vdir / "trend.json").write_text(json.dumps(
        {"points": [{"run_id": "211111", "perf_index": 1.0503}]}))
    (vdir / "manifest.json").write_text(json.dumps(
        {"version": "v001", "run_id": "211111", "perf_index": 1.0503, "cases": {}}))
    (vdir / "ledger.jsonl").write_text(json.dumps({"run_id": "211111"}) + "\n")
    return base


def test_every_dashboard_reader_survives_an_undecodable_page(tmp_path):
    base = _tree(tmp_path)
    paths = [str(base / "ledger")]
    rep = []
    vdash = []

    ce.check_version_dashboard(rep, paths, vdash)
    ce.check_version_dashboard_heat(rep, paths, [])
    ce.check_version_dashboard_kpis(rep, paths, [])
    ce.check_version_dashboard_rows(rep, paths, [])

    assert [r["check"] for r in rep if r["level"] == "ERROR"] == []
    assert vdash[3] == 1
