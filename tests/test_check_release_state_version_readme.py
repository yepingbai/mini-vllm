"""A version bundle's README must be the page its manifest records.

Measured: 11 bundles, and every header field and all 27 case cells agree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

MANIFEST = {
    "run_id": "033005", "created_at": "2026-12-03T03:37:06+0800",
    "proposal_id": "runtime-threads-033005", "candidate_sha": "324e09d6",
    "baseline_sha": "738679e5", "perf_index": 1.0995477010754384,
    "cumulative": 2.8371683108159402, "accuracy": "12/12", "cv_max": 7.58,
    "cases": {"decode_b1": {"baseline": 15.094359687622745,
                            "candidate": 15.93615381587703,
                            "ratio": 1.055768786863119},
              "decode_b8": {"baseline": 80.30323841966828,
                            "candidate": 78.7643590802359,
                            "ratio": 0.9808366465697171},
              "prefill_512": {"baseline": 1157.4533022940159,
                              "candidate": 901.6266828402877,
                              "ratio": 1.2837389623916495}},
}


def _page(run="033005", created="2026-12-03T03:37:06+0800",
          proposal="runtime-threads-033005", candidate="324e09d6", baseline="738679e5",
          index="1.0995", chain="2.837", accuracy="12/12", cv="7.58",
          rows=(("B1 decode", "15.09", "15.94", "1.0558", "tok/s"),
                ("B8 decode", "80.30", "78.76", "0.9808", "tok/s"),
                ("prefill 512 TTFT", "1157.45", "901.63", "1.2837", "ms"))):
    body = (f"# mini-vllm v011 · run `{run}`\n\n"
            f"- 合入时间：{created}\n"
            f"- 提案：`{proposal}` · agent `—`\n"
            f"- 候选 commit：`{candidate}`\n"
            f"- 基线 commit：`{baseline}`（ref `prerelease`）\n"
            f"- perf_index：**{index}×**（门禁 ≥ 1.03）\n"
            f"- 累计加速：**{chain}×**——非端到端\n"
            f"- 精度：{accuracy} · CV_max：{cv}%\n\n"
            "| case | baseline | candidate | ratio | 说明 |\n"
            "| --- | --- | --- | --- | --- |\n")
    for label, b, c, r, unit in rows:
        body += f"| {label} | {b} {unit} | {c} {unit} | ×{r} | 越高越好 |\n"
    return body


def _bundle(root, text=None, manifest=None):
    d = Path(root) / "benchmarks" / "results" / "versions" / "v011"
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(manifest or MANIFEST))
    (d / "README.md").write_text(text if text is not None else _page())


def test_a_page_that_is_its_manifest_is_green(tmp_path):
    _bundle(tmp_path)
    assert crs._version_readme_unbound(tmp_path) == []


def test_a_candidate_reading_above_the_manifest_is_red(tmp_path):
    rows = (("B1 decode", "15.09", "70.00", "1.0558", "tok/s"),
            ("B8 decode", "80.30", "78.76", "0.9808", "tok/s"),
            ("prefill 512 TTFT", "1157.45", "901.63", "1.2837", "ms"))
    _bundle(tmp_path, text=_page(rows=rows))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("B1 decode" in row and "candidate" in row for row in bad)


def test_a_cv_that_hides_the_spread_is_red(tmp_path):
    _bundle(tmp_path, text=_page(cv="12.8"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("CV_max" in row for row in bad)


def test_a_cv_printed_without_its_second_place_is_green(tmp_path):
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["cv_max"] = 7.4
    _bundle(tmp_path, text=_page(cv="7.4"), manifest=manifest)
    assert crs._version_readme_unbound(tmp_path) == []


def test_a_cumulative_above_the_manifest_is_red(tmp_path):
    _bundle(tmp_path, text=_page(chain="2.900"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("chain" in row for row in bad)


def test_an_index_printed_at_three_places_is_red(tmp_path):
    _bundle(tmp_path, text=_page(index="1.100"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("perf_index" in row for row in bad)


def test_a_ratio_in_the_wrong_direction_is_red(tmp_path):
    rows = (("B1 decode", "15.09", "15.94", "0.9472", "tok/s"),
            ("B8 decode", "80.30", "78.76", "0.9808", "tok/s"),
            ("prefill 512 TTFT", "1157.45", "901.63", "1.2837", "ms"))
    _bundle(tmp_path, text=_page(rows=rows))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("ratio" in row for row in bad)


def test_an_accuracy_that_differs_is_red(tmp_path):
    _bundle(tmp_path, text=_page(accuracy="11/12"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("accuracy" in row for row in bad)


def test_a_run_id_that_differs_is_red(tmp_path):
    _bundle(tmp_path, text=_page(run="034000"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("run" in row for row in bad)


def test_a_commit_that_differs_is_red(tmp_path):
    _bundle(tmp_path, text=_page(candidate="deadbeef"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("candidate" in row for row in bad)


def test_a_created_at_that_differs_is_red(tmp_path):
    _bundle(tmp_path, text=_page(created="2026-12-04T00:00:00+0800"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("created" in row for row in bad)


def test_a_proposal_that_differs_is_red(tmp_path):
    _bundle(tmp_path, text=_page(proposal="other-033005"))
    bad = crs._version_readme_unbound(tmp_path)
    assert any("proposal" in row for row in bad)


def test_a_bundle_without_a_page_is_not_judged(tmp_path):
    d = Path(tmp_path) / "benchmarks" / "results" / "versions" / "v011"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(MANIFEST))
    assert crs._version_readme_unbound(tmp_path) == []


def test_a_missing_archive_is_green(tmp_path):
    assert crs._version_readme_unbound(tmp_path) == []


def test_the_real_bundles_are_green():
    assert crs._version_readme_unbound(ROOT) == []
