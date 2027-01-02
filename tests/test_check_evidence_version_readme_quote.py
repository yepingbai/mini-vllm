"""A263 -- a snapshot's README must restate its own manifest."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

MANIFEST = {
    "version": "v011",
    "run_id": "033005",
    "perf_index": 1.0995477010754384,
    "cumulative": 2.8371683108159402,
    "accuracy": "12/12",
    "cv_max": 7.58,
    "cases": {
        "decode_b1": {"baseline": 15.094359687622745, "candidate": 15.93615381587703, "ratio": 1.055768786863119},
        "decode_b8": {"baseline": 80.30323841966828, "candidate": 78.7643590802359, "ratio": 0.9808366465697171},
        "prefill_512": {"baseline": 1157.4533022940159, "candidate": 901.626682840, "ratio": 1.2837000000},
    },
}

GOOD = """# mini-vllm v011 · run `033005`

- perf_index：**1.0995×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计 accepted 轮几何链乘（非端到端）：**2.837×**
- 精度：12/12 · CV_max：7.58%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 15.09 tok/s | 15.94 tok/s | ×1.0558 | 越高越好 |
| B8 decode | 80.30 tok/s | 78.76 tok/s | ×0.9808 | 越高越好 |
| prefill 512 TTFT | 1157.45 ms | 901.63 ms | ×1.2837 | 越低越好 |
"""


def _repo(tmp_path, page=GOOD, manifest=MANIFEST, name="v011"):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    folder = root / "benchmarks" / "results" / "versions" / name
    folder.mkdir(parents=True)
    if page is not None:
        (folder / "README.md").write_text(page, encoding="utf-8")
    if manifest is not None:
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, page=GOOD, manifest=MANIFEST):
    rep = []
    counts = []
    ce.check_version_readme_quote(rep, [_repo(tmp_path, page, manifest)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, page=None)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_faithful_page_is_clean(tmp_path):
    rep, counts = _scan(tmp_path)
    assert counts == [1, 14, 14, 0]
    assert rep == []


def test_stale_ratio_warns(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("×1.0558", "×1.0999"))
    assert counts == [1, 14, 13, 1]
    assert rep[0]["check"] == "A263-version-readme-quote"
    assert rep[0]["level"] == "WARN"


def test_wrong_run_id_warns(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("run `033005`", "run `033006`"))
    assert counts == [1, 14, 13, 1]
    assert "heading" in rep[0]["msg"]


def test_wrong_version_in_heading_warns(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("mini-vllm v011", "mini-vllm v010"))
    assert counts == [1, 14, 13, 1]


def test_rounded_perf_index_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("1.0995×", "1.0996×"))
    assert counts == [1, 14, 13, 1]


def test_cumulative_is_rounded_to_three_places(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("**2.837×**", "**2.838×**"))
    assert counts == [1, 14, 13, 1]


def test_accuracy_mismatch_warns(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("精度：12/12", "精度：11/12"))
    assert counts == [1, 14, 13, 1]


def test_cv_mismatch_warns(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("CV_max：7.58%", "CV_max：7.68%"))
    assert counts == [1, 14, 13, 1]


def test_case_baseline_mismatch_warns(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("| 15.09 tok/s", "| 15.19 tok/s"))
    assert counts == [1, 14, 13, 1]
    assert "decode_b1" in rep[0]["msg"]


def test_missing_manifest_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, manifest=None)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_message_names_the_snapshot_and_field(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("×0.9808", "×0.9900"))
    assert "v011" in rep[0]["msg"]
    assert "decode_b8 ratio" in rep[0]["msg"]


def test_message_points_at_the_page(tmp_path):
    rep, counts = _scan(tmp_path, page=GOOD.replace("CV_max：7.58%", "CV_max：7.68%"))
    assert rep[0]["path"].endswith(os.path.join("v011", "README.md"))


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_version_readme_quote(rep, [str(tmp_path / "nope" / "x.json")], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []
