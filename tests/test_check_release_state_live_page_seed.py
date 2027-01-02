"""The live page's offline seed must still be the published versions tree."""

import json

from pathlib import Path

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]

LABELS = '<b id="source">seed</b><span>seed · 内嵌快照</span><span>seed · 目录不可读</span>'


def seed_page(payload, labels=LABELS):
    return ('<html><head><title>版本性能流</title></head><body>' + labels +
            '<script id="seed" type="application/json">' +
            json.dumps(payload) + '</script></body></html>')


def payload(index=None, manifests=None, versions_dir="benchmarks/results/versions"):
    return {
        "built_at": "2026-12-25T08:39:06+0800",
        "versions_dir": versions_dir,
        "index": index if index is not None else {"count": 1, "latest": "v001",
                                                  "versions": [{"version": "v001"}]},
        "manifests": manifests if manifests is not None else {"v001": {"version": "v001"}},
    }


def build(tmp_path, page, index=None, manifests=None, skip_index=False):
    board = tmp_path / "benchmarks" / "results" / "dashboard"
    board.mkdir(parents=True)
    if page is not None:
        (board / "live.html").write_text(page, encoding="utf-8")
    versions = tmp_path / "benchmarks" / "results" / "versions"
    versions.mkdir(parents=True)
    if not skip_index:
        (versions / "index.json").write_text(
            json.dumps(index if index is not None
                       else {"count": 1, "latest": "v001",
                             "versions": [{"version": "v001"}]}),
            encoding="utf-8")
    for version, manifest in (manifests if manifests is not None
                              else {"v001": {"version": "v001"}}).items():
        (versions / version).mkdir()
        (versions / version / "manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8")
    return tmp_path


def arm(root):
    return crs._live_page_seed_is_the_versions_tree_beside_it_unbound(root)


def test_a_seed_that_is_the_tree_passes(tmp_path):
    assert arm(build(tmp_path, seed_page(payload()))) == []


def test_an_absent_page_is_not_judged(tmp_path):
    assert arm(build(tmp_path, None)) == []


def test_a_page_without_a_seed_breaks(tmp_path):
    page = '<html><body>' + LABELS + '</body></html>'
    assert "no readable seed" in " ".join(arm(build(tmp_path, page)))


def test_a_seed_that_is_not_json_is_not_judged(tmp_path):
    page = ('<html><body>' + LABELS +
            '<script id="seed" type="application/json">not json</script></body></html>')
    assert arm(build(tmp_path, page)) == []


def test_a_seed_index_that_is_not_the_published_one_breaks(tmp_path):
    stale = payload(index={"count": 2, "latest": "v002",
                           "versions": [{"version": "v001"}]})
    assert "never published" in " ".join(arm(build(tmp_path, seed_page(stale))))


def test_a_seeded_manifest_that_differs_breaks(tmp_path):
    page = seed_page(payload(manifests={"v001": {"version": "v001", "perf_index": 9.9}}))
    assert "did not happen" in " ".join(arm(build(tmp_path, page)))


def test_a_seeded_version_with_no_manifest_on_disk_breaks(tmp_path):
    page = seed_page(payload(manifests={"v001": {"version": "v001"},
                                        "v007": {"version": "v007"}}))
    assert "no manifest beside" in " ".join(arm(build(tmp_path, page)))


def test_a_seed_that_names_another_directory_breaks(tmp_path):
    page = seed_page(payload(versions_dir="../elsewhere"))
    assert "sits beside" in " ".join(arm(build(tmp_path, page)))


def test_a_seed_without_manifests_breaks(tmp_path):
    page = seed_page(payload(manifests=["v001"]))
    assert "carries no manifests" in " ".join(arm(build(tmp_path, page)))


def test_a_page_that_hides_the_seed_label_breaks(tmp_path):
    page = seed_page(payload(), labels='<b id="source">seed</b>')
    assert "seeded figures read as fetched" in " ".join(arm(build(tmp_path, page)))


def test_a_page_that_hides_the_unreadable_label_breaks(tmp_path):
    page = seed_page(payload(), labels='<span>seed · 内嵌快照</span>')
    assert "seeded figures read as fetched" in " ".join(arm(build(tmp_path, page)))


def test_no_published_index_beside_it_is_not_judged(tmp_path):
    root = build(tmp_path, seed_page(payload()), skip_index=True)
    assert arm(root) == []


def test_a_seed_index_beside_it_that_is_unreadable_breaks(tmp_path):
    root = build(tmp_path, seed_page(payload()))
    (root / "benchmarks" / "results" / "versions" / "index.json").write_text(
        "not json", encoding="utf-8")
    assert "unreadable" in " ".join(arm(root))


def test_the_arm_is_wired_and_reported():
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert ("bad_live_page_seed = _live_page_seed_is_the_versions_tree_beside_it_unbound(root)"
            in source)
    assert '(not bad_live_page_seed, "a live page seeds a versions tree that is not the one beside it: "' in source


def test_the_published_page_seeds_the_tree_it_ships_beside():
    assert arm(ROOT) == []
