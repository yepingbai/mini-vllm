"""A13 must compare a bundle's README with the manifest beside it.

``README.md`` is the human-readable face of a frozen bundle: it names the version
and the cycle, restates ``perf_index``, the gate bar and the cumulative chain,
states the accuracy and the worst CV, and reprints the three case triples.  The
inventory arm added in 184006 proved only that the file was present; nothing read
it, so a README prepared for another release could ship with every arm green.

The prose prints fewer digits than the manifest holds, so each printed number is
compared at its own resolution: it must land within half a unit of the last digit
it shows.  All eleven archived bundles agree, so the arm is additive.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

VERSIONS = ROOT / "benchmarks" / "results" / "versions"

README = """# mini-vllm v011 · run `033005`

- 提案：`runtime-threads-033005` · agent `—`
- perf_index：**1.0995×**（门禁 ≥ 1.03，当轮 ABBA 同基线）
- 累计 accepted 轮几何链乘（非端到端）：**2.837×**——说明
- 精度：12/12 · CV_max：7.58%

| case | baseline | candidate | ratio | 说明 |
| --- | --- | --- | --- | --- |
| B1 decode | 15.09 tok/s | 15.94 tok/s | ×1.0558 | 越高越好 |
| B8 decode | 80.30 tok/s | 78.76 tok/s | ×0.9808 | 越高越好 |
| prefill 512 TTFT | 1157.45 ms | 901.63 ms | ×1.2837 | 越低越好 |
"""

MANIFEST = {
    "version": "v011",
    "run_id": "033005",
    "perf_index": 1.0995477010754384,
    "cumulative": 2.8371683108159402,
    "gate": 1.03,
    "accuracy": "12/12",
    "cv_max": 7.58,
    "cases": {
        "decode_b1": {"baseline": 15.094359687622745,
                      "candidate": 15.93615381587703,
                      "ratio": 1.055768786863119},
        "decode_b8": {"baseline": 80.30323841966828,
                      "candidate": 78.7643590802359,
                      "ratio": 0.9808366465697171},
        "prefill_512": {"baseline": 1157.4533022940159,
                        "candidate": 901.6266828402877,
                        "ratio": 1.2837389623916495},
    },
}


def _drift(text: str, manifest=None) -> list[str]:
    return ce._a13_readme_drift(dict(manifest or MANIFEST), text)


def test_an_agreeing_readme_has_no_problems():
    assert _drift(README) == []


def test_the_legacy_cumulative_spelling_is_read_the_same_way():
    legacy = README.replace("累计 accepted 轮几何链乘（非端到端）：", "累计加速：")

    assert _drift(legacy) == []


def test_a_restated_perf_index_that_disagrees_is_named():
    problems = _drift(README.replace("**1.0995×**", "**1.1308×**"))

    assert any("perf_index" in p for p in problems), problems


def test_a_restated_gate_bar_that_disagrees_is_named():
    problems = _drift(README.replace("门禁 ≥ 1.03", "门禁 ≥ 1.05"))

    assert any("gate" in p for p in problems), problems


def test_a_restated_cumulative_that_disagrees_is_named():
    problems = _drift(README.replace("**2.837×**", "**2.580×**"))

    assert any("cumulative" in p for p in problems), problems


def test_a_wrong_accuracy_or_cv_is_named():
    assert any("accuracy" in p for p in _drift(README.replace("12/12", "11/12")))
    assert any("cv_max" in p for p in _drift(README.replace("7.58%", "5.51%")))


def test_a_case_row_from_another_version_is_named():
    problems = _drift(README.replace("| 15.09 tok/s | 15.94 tok/s | ×1.0558 |",
                                     "| 16.59 tok/s | 16.59 tok/s | ×1.0375 |"))

    assert any("decode_b1" in p for p in problems), problems


def test_a_dropped_summary_line_is_reported_not_skipped():
    dropped = "\n".join(line for line in README.splitlines()
                        if "累计" not in line) + "\n"

    assert any("累计" in p for p in _drift(dropped))


def test_a_readme_naming_another_release_is_named():
    problems = _drift(README.replace("v011", "v010"))

    assert any("version" in p for p in problems), problems


def test_an_empty_readme_restates_nothing():
    assert _drift("") != []


def _tree(tmp_path: Path) -> Path:
    """A minimal archive holding one real frozen bundle and its accepted row."""
    bundle = tmp_path / "benchmarks" / "results" / "versions" / "v011"
    bundle.parent.mkdir(parents=True)
    shutil.copytree(VERSIONS / "v011", bundle)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    frozen = (bundle / "ledger.jsonl").read_bytes()
    (ledger / "033005.json").write_bytes(frozen)
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep = []
    ce.check_ledger_bundles(rep, [str(tree)], [])
    return rep


def test_a_faithful_bundle_survives_the_prose_arm(tmp_path):
    assert _scan(_tree(tmp_path)) == []


def test_a_bundle_whose_readme_names_another_cumulative_is_refused(tmp_path):
    tree = _tree(tmp_path)
    rpath = tree / "results" / "versions" / "v011" / "README.md"
    rpath.write_text(rpath.read_text().replace("**2.837×**", "**2.580×**"))

    rep = _scan(tree)

    assert [f["check"] for f in rep] == ["A13-readme-drift"], rep
    assert "cumulative" in rep[0]["msg"], rep[0]["msg"]


def test_every_frozen_bundle_agrees_with_its_own_readme():
    blamed = []
    for manifest_path in sorted(VERSIONS.glob("v*/manifest.json")):
        manifest = json.loads(manifest_path.read_text())
        text = (manifest_path.parent / "README.md").read_text()
        if _drift(text, manifest):
            blamed.append(manifest_path.parent.name)

    assert blamed == [], blamed
