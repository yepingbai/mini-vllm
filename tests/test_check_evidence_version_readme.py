"""A40: a frozen version's README against the archive row it froze."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


ROW = {
    "run_id": "111111", "created_at": "2026-11-30T00:55:53+0800",
    "decision": "accepted", "perf_index": 1.043554161820279,
    "candidate": {"sha": "abcdef0123456789"},
    "accuracy": {"exact": 12, "total": 12},
    "baseline": {"sha": "0123456789abcdef", "ref": "prerelease"},
    "metrics": {
        "decode_b1": {"baseline": {"primary_tok_s": 12.345},
                      "candidate": {"primary_tok_s": 13.5}},
        "decode_b8": {"baseline": {"primary_tok_s": 70.001},
                      "candidate": {"primary_tok_s": 70.5}},
        "prefill_512": {"baseline": {"ttft_p50_ms": 1345.0},
                        "candidate": {"ttft_p50_ms": 1300.4}},
    },
}

README = """# mini-vllm v001 · run `111111`

- 合入时间：2026-11-30T00:55:53+0800
- 提案：`P-0001` · agent `—`
- 候选 commit：`abcdef01`
- 基线 commit：`01234567`（ref `prerelease`）
- perf_index：**1.0436×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计加速：**1.044×**
- 精度：12/12 · CV_max：2.56%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 12.35 tok/s | 13.50 tok/s | ×1.0936 | 越高越好 |
| B8 decode | 70.00 tok/s | 70.50 tok/s | ×1.0071 | 越高越好 |
| prefill 512 TTFT | 1345.00 ms | 1300.40 ms | ×1.0343 | 越低越好 |
"""


MANIFEST = {
    "version": "v001", "run_id": "111111", "cycle": 1,
    "created_at": "2026-11-30T00:55:53+0800", "perf_index": 1.043554161820279,
    "candidate_sha": "abcdef0123456789", "baseline_sha": "0123456789abcdef",
    "cases": {
        "decode_b1": {"baseline": 12.345, "candidate": 13.5},
        "decode_b8": {"baseline": 70.001, "candidate": 70.5},
        "prefill_512": {"baseline": 1345.0, "candidate": 1300.4},
    },
}


def _tree(tmp_path, row=None, readme=None):
    base = tmp_path / "repo" / "benchmarks"
    vdir = base / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    ledger = base / "ledger"
    ledger.mkdir()
    (ledger / "111111.json").write_text(json.dumps(row if row is not None else ROW))
    (vdir / "manifest.json").write_text(json.dumps(MANIFEST))
    (vdir / "README.md").write_text(readme if readme is not None else README)
    return base, [str(base / "results" / "gates" / "111111")]


def _scan(tmp_path, **kw):
    base, paths = _tree(tmp_path, **kw)
    rep, counts = [], []
    ce.check_version_readme(rep, paths, counts)
    return rep, counts


def test_the_writers_own_page_passes(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 19, 19, 0]


def test_an_accuracy_line_the_row_contradicts_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, readme=README.replace("\u7cbe\u5ea6\uff1a12/12",
                                                   "\u7cbe\u5ea6\uff1a9/12"))
    assert [r["check"] for r in rep] == ["A40-version-readme-drift"]
    assert "accuracy" in rep[0]["msg"]


def test_a_superseded_index_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, readme=README.replace("**1.0436×**", "**1.0446×**"))
    assert [r["check"] for r in rep] == ["A40-version-readme-drift"]
    assert "perf_index 4dp" in rep[0]["msg"]


def test_a_commit_prefix_from_another_cycle_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, readme=README.replace("`abcdef01`", "`abcdef02`"))
    assert [r["check"] for r in rep] == ["A40-version-readme-drift"]
    assert "candidate commit" in rep[0]["msg"]


def test_a_latency_ratio_quoted_the_wrong_way_round_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, readme=README.replace("×1.0343", "×0.9668"))
    assert [r["check"] for r in rep] == ["A40-version-readme-drift"]
    assert "prefill 512 TTFT ratio 4dp" in rep[0]["msg"]


def test_a_line_the_page_dropped_counts_unreadable_not_pass(tmp_path):
    readme = README.replace("- 累计加速：**1.044×**\n", "")
    rep, counts = _scan(tmp_path, readme=readme)
    assert counts[3] >= 1
    assert all("cumulative" not in r["msg"] for r in rep)


def test_a_bundle_whose_row_the_archive_lost_is_unreadable(tmp_path):
    row = dict(ROW, run_id="222222")
    rep, counts = _scan(tmp_path, row=row)
    assert rep == []
    assert counts == [0, 0, 0, 1]
