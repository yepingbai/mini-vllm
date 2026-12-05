"""A98: a frozen bundle's dashboard.html must still show that bundle."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

MANIFEST = {
    "version": "v007",
    "run_id": "033005",
    "perf_index": 1.0995477010754384,
    "cases": {
        "decode_b1": {"candidate": 15.93615381587703},
        "decode_b8": {"candidate": 78.7643590802359},
        "prefill_512": {"candidate": 901.6266828402877},
    },
}


def _page(title="mini-vllm v007", body=""):
    return ("<!DOCTYPE html><html><head><title>%s</title></head><body>"
            "<p>run 033005 · perf_index 1.0995×</p>"
            "<p>15.94 tok/s · 78.76 tok/s · 901.63 ms</p>%s</body></html>" % (title, body))


def _repo(tmp_path, page=None, manifest=MANIFEST, name="v007"):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    bundle = repo / "benchmarks" / "results" / "versions" / name
    bundle.mkdir(parents=True)
    if page is not None:
        text = page if isinstance(page, str) else _page()
        (bundle / "dashboard.html").write_text(text, encoding="utf-8")
    if manifest is not None:
        (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_bundle_dashboard(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_board_showing_its_own_bundle_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, page=_page()))
    assert rep == []
    assert counts == [1, 6, 0]


def test_a_board_titled_for_another_release_is_flagged(tmp_path):
    rep, _ = _scan(_repo(tmp_path, page=_page(title="mini-vllm v006")))
    assert len(rep) == 1 and "v007" in rep[0]["msg"]


def test_a_board_that_names_no_run_is_flagged(tmp_path):
    page = _page().replace("033005", "0")
    rep, _ = _scan(_repo(tmp_path, page=page))
    assert len(rep) == 1 and "names run '033005'" in rep[0]["msg"]


def test_a_board_showing_another_perf_index_is_flagged(tmp_path):
    page = _page().replace("1.0995", "1.2500")
    rep, counts = _scan(_repo(tmp_path, page=page))
    assert len(rep) == 1 and "perf_index 1.0995" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_board_missing_a_case_number_is_flagged(tmp_path):
    page = _page().replace("78.76", "80.30")
    rep, _ = _scan(_repo(tmp_path, page=page))
    assert len(rep) == 1 and "decode_b8 candidate 78.76" in rep[0]["msg"]


def test_an_unreadable_board_is_flagged(tmp_path):
    repo = _repo(tmp_path, page="x")
    (repo / "benchmarks" / "results" / "versions" / "v007" / "dashboard.html").write_bytes(b"\xff\xfe")
    rep, counts = _scan(repo)
    assert len(rep) == 1 and counts[0] == 1 and counts[1] == 0


def test_a_bundle_without_a_manifest_or_a_ledger_is_silent(tmp_path):
    assert _scan(_repo(tmp_path, page=_page(), manifest=None)) == ([], [0, 0, 0])
    repo = _repo(tmp_path / "b", page=_page())
    (repo / "benchmarks" / "ledger").rename(repo / "benchmarks" / "gone")
    assert _scan(repo) == ([], [0, 0, 0])
