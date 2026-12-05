"""A218 -- the identity a snapshot README prints must be the identity it was cut from."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

MANIFEST = {
    "version": "v001",
    "run_id": "20261130-004831",
    "proposal_id": "P-0001",
    "agent": "",
    "baseline_ref": "prerelease",
    "created_at": "2026-11-30T00:55:53+0800",
}


def _readme(man=None, over=None):
    man = man if man is not None else MANIFEST
    over = over or {}
    return "\n".join([
        "# mini-vllm %s · run `%s`" % (man["version"], man["run_id"]),
        "",
        "- 合入时间：%s" % over.get("created_at", man["created_at"]),
        "- 提案：`%s` · agent `%s`" % (over.get("proposal_id", man["proposal_id"]),
                                       over.get("agent", man["agent"] or "\u2014")),
        "- 候选 commit：`d99e4405`",
        "- 基线 commit：`bc0da9d8`（ref `%s`）" % over.get("baseline_ref", man["baseline_ref"]),
        "",
    ]) + "\n"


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
    ce.check_version_readme_identity(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_readme_that_credits_its_bundle_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 4, 0]


def test_an_agent_the_manifest_names_is_printed_as_itself(tmp_path):
    man = dict(MANIFEST, agent="agent1")
    _bundle(tmp_path, man=man)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 4, 0]


def test_a_proposal_from_another_cycle_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"proposal_id": "gemm-linear-031005"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert rep[0]["check"] == "A218-readme-identity"
    assert rep[0]["level"] == "WARN"
    assert "proposal id prints 'gemm-linear-031005' but the bundle holds 'P-0001'" in rep[0]["msg"]


def test_an_agent_the_manifest_does_not_carry_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"agent": "agent1"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert "agent prints 'agent1' but the bundle holds '—'" in rep[0]["msg"]


def test_a_manifest_agent_printed_as_a_dash_fires(tmp_path):
    man = dict(MANIFEST, agent="agent1")
    _bundle(tmp_path, man=man, text=_readme(over={"agent": "\u2014"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert "agent prints '—' but the bundle holds 'agent1'" in rep[0]["msg"]


def test_a_baseline_ref_that_is_not_the_one_used_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"baseline_ref": "main"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert "baseline ref prints 'main' but the bundle holds 'prerelease'" in rep[0]["msg"]


def test_a_minute_from_another_release_fires(tmp_path):
    _bundle(tmp_path, text=_readme(over={"created_at": "2026-11-30T01:41:24+0800"}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert "merged at prints '2026-11-30T01:41:24+0800'" in rep[0]["msg"]


def test_a_readme_without_the_proposal_line_fires(tmp_path):
    text = "\n".join(line for line in _readme().splitlines() if not line.startswith("- 提案")) + "\n"
    _bundle(tmp_path, text=text)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 2, 1]
    assert "the header no longer names the proposal and the agent" in rep[0]["msg"]


def test_a_manifest_without_a_proposal_id_fires(tmp_path):
    man = dict(MANIFEST, proposal_id="")
    _bundle(tmp_path, man=man, text=_readme(over={"proposal_id": ""}))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 3, 1]
    assert "the manifest holds no proposal id to quote" in rep[0]["msg"]


def test_a_bundle_without_a_readme_is_skipped(tmp_path):
    _bundle(tmp_path, readme=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_manifest_is_skipped(tmp_path):
    _bundle(tmp_path, manifest=False)
    vdir = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "README.md").write_text(_readme(), encoding="utf-8")
    (vdir / "manifest.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_two_bundles_are_counted_together(tmp_path):
    _bundle(tmp_path, name="v001")
    _bundle(tmp_path, name="v002", text=_readme(over={"baseline_ref": "main"}))
    rep, counts = _scan(tmp_path)
    assert counts == [2, 8, 7, 1]
    assert rep[0]["cycle"] == "v002"
