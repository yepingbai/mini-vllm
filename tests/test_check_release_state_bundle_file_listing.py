"""A version bundle lists every file it holds, not only files that exist."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_version_bundle_lists_every_file_it_holds_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _bundle(
    tmp_path: Path, version: str, payload, held=("metrics.csv",), list_manifest=True
) -> Path:
    bundle = tmp_path / "benchmarks" / "results" / "versions" / version
    bundle.mkdir(parents=True, exist_ok=True)
    for name in held:
        (bundle / name).write_text("x\n", encoding="utf-8")
    if payload is not None:
        if (
            list_manifest
            and isinstance(payload, dict)
            and isinstance(payload.get("files"), list)
            and "manifest.json" not in payload["files"]
        ):
            payload = dict(payload, files=[*payload["files"], "manifest.json"])
        text = payload if isinstance(payload, str) else json.dumps(payload)
        (bundle / "manifest.json").write_text(text, encoding="utf-8")
    return tmp_path


def test_every_held_file_listed_is_green(checked, tmp_path):
    _bundle(tmp_path, "v010", {"files": ["metrics.csv", "trend.json"]}, held=("metrics.csv", "trend.json"))
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_a_held_file_the_manifest_omits_is_reported(checked, tmp_path):
    _bundle(tmp_path, "v010", {"files": []}, held=("metrics.csv",))
    findings = checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path)
    assert len(findings) == 1
    assert "metrics.csv" in findings[0] and "v010" in findings[0]


def test_the_manifest_itself_must_be_listed_too(checked, tmp_path):
    out = _bundle(tmp_path, "v011", {"files": ["metrics.csv"]}, list_manifest=False)
    findings = checked._version_bundle_lists_every_file_it_holds_unbound(out)
    assert [f for f in findings if "manifest.json" in f]


def test_each_unlisted_file_is_its_own_finding(checked, tmp_path):
    _bundle(tmp_path, "v012", {"files": []}, held=("a.csv", "b.json"))
    findings = checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path)
    assert len(findings) == 2


def test_padding_in_a_listed_name_is_tolerated(checked, tmp_path):
    _bundle(tmp_path, "v013", {"files": ["metrics.csv", " manifest.json "]})
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_a_listed_path_into_a_subdirectory_does_not_cover_the_bare_name(checked, tmp_path):
    _bundle(tmp_path, "v014", {"files": ["sub/metrics.csv"]}, held=("metrics.csv", "manifest.json"))
    findings = checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path)
    assert [f for f in findings if "metrics.csv" in f]


def test_a_directory_entry_is_not_a_held_file(checked, tmp_path):
    out = _bundle(tmp_path, "v015", {"files": ["metrics.csv", "manifest.json"]})
    (tmp_path / "benchmarks" / "results" / "versions" / "v015" / "nested").mkdir()
    assert checked._version_bundle_lists_every_file_it_holds_unbound(out) == []


def test_a_bundle_without_a_manifest_is_not_judged(checked, tmp_path):
    _bundle(tmp_path, "v016", None, held=("metrics.csv",))
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_a_manifest_without_a_file_list_is_not_judged(checked, tmp_path):
    _bundle(tmp_path, "v017", {"version": "v017"}, held=("metrics.csv",))
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_a_file_list_of_non_strings_is_not_judged(checked, tmp_path):
    _bundle(tmp_path, "v018", {"files": [1, None]}, held=("metrics.csv",))
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_a_manifest_that_will_not_parse_is_not_judged(checked, tmp_path):
    _bundle(tmp_path, "v019", "{not json", held=("metrics.csv",))
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_a_root_without_versions_is_green(checked, tmp_path):
    assert checked._version_bundle_lists_every_file_it_holds_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._version_bundle_lists_every_file_it_holds_unbound(ROOT) == []
