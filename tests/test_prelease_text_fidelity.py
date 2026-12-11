"""Tests for the prelease_publish text-fidelity fix (proposed with 171344-r1-d1).

Run from OUTSIDE the repo so nothing is written inside it::

    cd /tmp/probe171344
    PYTHONPATH=/home/lucasbai/code/mini-vllm:/data/home/lucasbai/dsh_output/171344/r1 \
      PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider \
      /data/home/lucasbai/dsh_output/171344/r1/tests/test_text_fidelity.py

The module under test is the patched copy built by ``build_patch.py`` in
``/tmp/probe171344/patched``; the fixtures are read from the real repo
read-only.
"""
from __future__ import annotations

import difflib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path("/home/lucasbai/code/mini-vllm")
PATCHED = Path("/tmp/probe171344/patched/prelease_publish.py")
PROBE = Path("/tmp/probe171344/test_gates")
GATES = REPO / "benchmarks" / "results" / "gates"
LEDGER = REPO / "benchmarks" / "ledger"

#: The three records an author hand-edited into a mixed layout: no single
#: json.dumps() style reproduces them, so only the splice path preserves them.
MIXED_LAYOUT = {"121236", "123320", "235932"}


def load_patched():
    spec = importlib.util.spec_from_file_location("prelease_publish_patched", PATCHED)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # @dataclass resolves annotations through sys.modules, so register first
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    # the copy lives in /tmp, so re-point its repo-relative globals
    module.ROOT = REPO
    module.LEDGER = LEDGER
    module.GATES = GATES
    return module


@pytest.fixture(scope="module")
def pub():
    assert PATCHED.is_file(), "run build_patch.py first"
    return load_patched()


@pytest.fixture()
def gates_dir():
    if PROBE.exists():
        shutil.rmtree(PROBE)
    PROBE.mkdir(parents=True)
    yield PROBE
    shutil.rmtree(PROBE, ignore_errors=True)


def diff_stats(a: str, b: str) -> dict:
    al, bl = a.splitlines(), b.splitlines()
    sm = difflib.SequenceMatcher(None, al, bl, autojunk=False)
    added = removed = touched = destroyed = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        removed += i2 - i1
        added += j2 - j1
        touched += max(i2 - i1, j2 - j1)
        if tag in ("replace", "delete"):
            old, new = al[i1:i2], bl[j1:j2]
            for k, line in enumerate(old):
                if k >= len(new) or not (new[k].startswith(line) or line.startswith(new[k])):
                    destroyed += 1
    return {"touched": touched, "added": added, "removed": removed, "destroyed": destroyed}


def stage(gates_dir: Path, run_id: str) -> tuple[Path, str]:
    src = GATES / run_id / "pytest.json"
    dst = gates_dir / run_id / "pytest.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst, src.read_text(encoding="utf-8")


def test_style_roundtrip_is_byte_exact_except_hand_edited(pub):
    """record_style+dumps must reproduce every canonical file byte-for-byte."""
    exact = 0
    failed = set()
    for path in list(GATES.glob("*/pytest.json")) + list(LEDGER.glob("*.json")):
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
        try:
            got = pub.record_style(raw).dumps(data)
        except ValueError:
            got = None
        if got == raw:
            exact += 1
        elif path.parent.parent.name == "gates" and path.parent.name in MIXED_LAYOUT:
            failed.add(path.parent.name)
        else:
            raise AssertionError(f"style roundtrip lost bytes for {path}")
    assert exact == 2244, exact  # 2247 files, the 3 mixed-layout ones excluded
    assert failed == MIXED_LAYOUT


def test_stamp_splices_indent2_without_reflow(pub, gates_dir):
    """The real stamp helper adds the block; it must not rewrite author lines."""
    dst, before = stage(gates_dir, "001222")
    assert before.startswith('{\n  "'), "fixture is not indent=2"
    changed, why = pub.stamp_run_tree("001222", gates_dir=gates_dir)
    assert why is None and changed
    after = dst.read_text(encoding="utf-8")
    assert after.startswith('{\n  "'), "indent=1 reflow came back"
    stats = diff_stats(before, after)
    assert stats["destroyed"] == 0, stats
    assert stats["removed"] == 1, stats  # only the comma on the last member
    after_doc, before_doc = json.loads(after), json.loads(before)
    assert after_doc["published"]["contract"] == "run-tree-sha/1"
    assert {k: v for k, v in after_doc.items() if k != "published"} == before_doc


def test_missing_trailing_newline_is_preserved(pub, gates_dir):
    dst, before = stage(gates_dir, "063828")
    assert not before.endswith("\n")
    pub.stamp_run_tree("063828", gates_dir=gates_dir)
    after = dst.read_text(encoding="utf-8")
    assert not after.endswith("\n"), "write added a newline the author did not have"
    assert diff_stats(before, after)["destroyed"] == 0


def test_ensure_ascii_style_is_preserved(pub, gates_dir):
    """A record written with \\uXXXX escapes must not be decoded to raw CJK."""
    dst, before = stage(gates_dir, "090007")
    assert "\\u" in before
    pub.stamp_run_tree("090007", gates_dir=gates_dir)
    after = dst.read_text(encoding="utf-8")
    assert "\\u" in after
    assert not any(ord(ch) > 127 for ch in after)
    assert diff_stats(before, after)["destroyed"] == 0


def test_hand_edited_layout_survives_the_stamp(pub, gates_dir):
    """121236's one-line ``new_tests`` list is the author's layout, not slop."""
    dst, before = stage(gates_dir, "121236")
    list_line = next(line for line in before.splitlines() if '"new_tests"' in line)
    pub.stamp_run_tree("121236", gates_dir=gates_dir)
    after = dst.read_text(encoding="utf-8")
    assert list_line in after.splitlines(), "hand-written list was reflowed"
    assert diff_stats(before, after)["destroyed"] == 0


def test_second_stamp_is_byte_noop_and_compact_stays_one_line(pub, gates_dir):
    dst, before = stage(gates_dir, "104009")
    assert len(before.splitlines()) == 1
    pub.stamp_run_tree("104009", gates_dir=gates_dir)
    once = dst.read_text(encoding="utf-8")
    assert len(once.splitlines()) == 1, "single-line record was exploded"
    # a retry at the same HEAD must not change one byte
    changed, why = pub.stamp_run_tree("104009", gates_dir=gates_dir)
    assert changed == [] and why is None
    assert dst.read_text(encoding="utf-8") == once
