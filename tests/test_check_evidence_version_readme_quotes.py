"""A215 -- the numbers a snapshot README quotes must be the bundle's numbers."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

MANIFEST = {
    "version": "v001",
    "run_id": "20261130-004831",
    "candidate_sha": "d99e4405",
    "baseline_sha": "bc0da9d8",
    "perf_index": 1.0969167441521719,
    "cumulative": 1.0969167441521719,
    "accuracy": "12/12",
    "cv_max": 2.56,
    "cases": {
        "decode_b1": {"baseline": 5.4483, "candidate": 5.5019, "ratio": 1.0099},
        "decode_b8": {"baseline": 29.6871, "candidate": 38.2146, "ratio": 1.2868},
        "prefill_512": {"baseline": 1409.4132, "candidate": 1387.7369, "ratio": 1.0156},
    },
}

LABEL = {"decode_b1": ("B1 decode", "tok/s"), "decode_b8": ("B8 decode", "tok/s"),
         "prefill_512": ("prefill 512 TTFT", "ms")}


def _readme(man=None, over=None, cum_label="累计加速", rows=True):
    man = man if man is not None else MANIFEST
    over = over or {}
    lines = [
        "# mini-vllm %s · run `%s`" % (over.get("version", man["version"]),
                                       over.get("run_id", man["run_id"])),
        "",
        "- 合入时间：2026-11-30T00:55:53+0800",
        "- 提案：`P-0001` · agent `—`",
        "- 候选 commit：`%s`" % over.get("candidate_sha", man["candidate_sha"]),
        "- 基线 commit：`%s`（ref `prerelease`）" % over.get("baseline_sha", man["baseline_sha"]),
        "- perf_index：**%s×**（门禁 ≥ 1.03，当轮 ABBA 同基线）"
        % over.get("perf_index", "%.4f" % man["perf_index"]),
        "- %s：**%s×**" % (cum_label, over.get("cumulative", "%.3f" % man["cumulative"])),
        "- 精度：%s · CV_max：%s%%" % (over.get("accuracy", man["accuracy"]),
                                      over.get("cv_max", "%g" % man["cv_max"])),
        "",
        "| case | baseline | candidate | ratio | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    if rows:
        for case in ("decode_b1", "decode_b8", "prefill_512"):
            block = man["cases"][case]
            label, unit = LABEL[case]
            lines.append("| %s | %s %s | %s %s | ×%s | 越高越好 |"
                         % (over.get(case + ".label", label),
                            over.get(case + ".baseline", "%.2f" % block["baseline"]),
                            over.get(case + ".unit_b", unit),
                            over.get(case + ".candidate", "%.2f" % block["candidate"]),
                            over.get(case + ".unit_c", unit),
                            over.get(case + ".ratio", "%.4f" % block["ratio"])))
    return "\n".join(lines) + "\n"


def _bundle(tmp_path, man=None, text=None, name="v001", readme=True, manifest=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if readme:
        (vdir / "README.md").write_text(text if text is not None else _readme(man),
                                        encoding="utf-8")
    if manifest:
        (vdir / "manifest.json").write_text(json.dumps(man if man is not None else MANIFEST),
                                            encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_readme_quotes(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_readme_that_quotes_its_bundle_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 23, 23, 0]


def test_the_long_cumulative_label_is_read_too(tmp_path):
    _bundle(tmp_path, text=_readme(cum_label="累计 accepted 轮几何链乘（非端到端）"))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 23, 23, 0]


def test_a_perf_index_from_the_release_before_it_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"perf_index": "1.0352"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 22, 1]
    assert rep[0]["check"] == "A215-readme-quotes"
    assert rep[0]["level"] == "WARN"
    assert "perf_index prints '1.0352' but the bundle holds '1.0969'" in rep[0]["msg"]


def test_a_candidate_commit_that_was_never_merged_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"candidate_sha": "324e09d6"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 22, 1]
    assert "candidate commit prints '324e09d6' but the bundle holds 'd99e4405'" in rep[0]["msg"]


def test_a_baseline_commit_from_another_release_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"baseline_sha": "738679e5"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 22, 1]
    assert "baseline commit prints '738679e5' but the bundle holds 'bc0da9d8'" in rep[0]["msg"]


def test_a_cumulative_product_quoted_at_the_wrong_precision_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"cumulative": "1.10"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 22, 1]
    assert "cumulative prints '1.10' but the bundle holds '1.097'" in rep[0]["msg"]


def test_a_cv_quoted_at_another_precision_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"cv_max": "2.6"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 22, 1]
    assert "CV_max prints '2.6' but the bundle holds '2.56'" in rep[0]["msg"]


def test_a_ratio_rounded_the_other_way_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"decode_b8.ratio": "1.2869"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 22, 1]
    assert "decode_b8 ratio prints '1.2869' but the bundle holds '1.2868'" in rep[0]["msg"]


def test_a_prefill_row_labelled_in_tok_per_s_fires_twice(tmp_path):
    _bundle(tmp_path, text=_readme(over={"prefill_512.unit_b": "tok/s",
                                        "prefill_512.unit_c": "tok/s"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 21, 2]
    assert rep[0]["msg"].count("prefill_512 baseline unit prints 'tok/s'") == 1
    assert rep[0]["msg"].count("prefill_512 candidate unit prints 'tok/s'") == 1


def test_a_case_missing_from_the_table_fires(tmp_path):
    man = json.loads(json.dumps(MANIFEST))
    man["cases"]["decode_b1"]["baseline"] = 5.45
    man["cases"]["decode_b1"]["candidate"] = 5.50
    man["cases"]["decode_b1"]["ratio"] = 1.0099
    text = _readme().replace(
        "| B1 decode | 5.45 tok/s | 5.50 tok/s | ×1.0099 | 越高越好 |\n", "")
    _bundle(tmp_path, text=text)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 18, 18, 4]
    assert "decode_b1 has 0 row(s) in the table, want exactly 1" in rep[0]["msg"]


def test_a_table_row_for_an_unknown_case_fires(tmp_path):
    _bundle(tmp_path, text=_readme() + "| B4 decode | 1.00 tok/s | 2.00 tok/s | ×2.0000 | 越高越好 |\n")
    rep, counts = _scan(tmp_path)
    assert counts == [1, 23, 23, 1]
    assert "the table lists case(s) the manifest does not hold: B4 decode" in rep[0]["msg"]


def test_a_bundle_without_a_readme_or_a_manifest_is_skipped(tmp_path):
    _bundle(tmp_path, readme=False)
    _bundle(tmp_path, name="v002", manifest=False)
    man = json.loads(json.dumps(MANIFEST))
    man["cases"] = {}
    _bundle(tmp_path, name="v003", man=man, text=_readme())
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]
