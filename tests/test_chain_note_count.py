"""The chain sentence's version count is a rendered datum, not a literal.

``benchmarks/results/PERF_TREND.md:9`` printed ``8 版`` while line 10 of the same
page printed ``11 / 1148``: the count was frozen inside
``make_dashboard.CHAIN_NOTE`` and interpolated by the trend report and by every
new version README.  These tests pin the derivation, not the number, so the next
accepted cycle cannot make the sentence lie again.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_dashboard as dash  # noqa: E402
from benchmarks import make_trend  # noqa: E402
from scripts import version_snapshot as vs  # noqa: E402


def _accepted(cycles):
    return [cycle for cycle in cycles if cycle["accepted"]]


def test_chain_note_carries_no_version_count():
    """The disclaimer is stable prose; a count inside it is what drifted."""
    assert not re.search(r"\d+\s*版", dash.CHAIN_NOTE), dash.CHAIN_NOTE


def test_trend_renders_the_count_it_counted(tmp_path):
    accepted = _accepted(dash.load_cycles())
    make_trend.main(tmp_path)
    text = (tmp_path / "PERF_TREND.md").read_text()
    chain_line = next(line for line in text.splitlines() if "几何链乘" in line)
    count_line = next(line for line in text.splitlines() if "accepted / 总轮次" in line)
    assert f"——{len(accepted)} 版逐轮同轮 ABBA" in chain_line, chain_line
    assert f"**{len(accepted)} /" in count_line, count_line


def test_version_readme_renders_the_chain_it_was_frozen_at():
    cycles = dash.load_cycles()
    manifest = json.loads(
        (ROOT / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").read_text()
    )
    cycle = next(c for c in cycles if c["run_id"] == manifest["run_id"] and c["accepted"])
    text = vs._readme(manifest, vs._chain_versions(cycles, cycle))
    assert "——11 版逐轮同轮 ABBA" in text
    assert "——8 版" not in text
    # the next accepted cycle must not need a code change either
    assert "——12 版逐轮同轮 ABBA" in vs._readme(manifest, 12)


def test_chain_versions_counts_only_accepted_cycles_up_to_the_frozen_one():
    cycles = [
        {"n": 1, "accepted": True, "run_id": "a"},
        {"n": 2, "accepted": False, "run_id": "b"},
        {"n": 3, "accepted": True, "run_id": "c"},
        {"n": 4, "accepted": True, "run_id": "d"},
    ]
    assert vs._chain_versions(cycles, cycles[0]) == 1
    assert vs._chain_versions(cycles, cycles[2]) == 2
    assert vs._chain_versions(cycles, cycles[3]) == 3
    with pytest.raises(vs.BundleError):
        vs._chain_versions([{"n": 1, "accepted": False, "run_id": "x"}],
                           {"n": 1, "accepted": False, "run_id": "x"})
