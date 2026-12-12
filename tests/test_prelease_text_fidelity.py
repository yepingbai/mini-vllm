"""Byte-fidelity tests for the publish stamp.

The subject is *this checkout's* ``scripts/prelease_publish.py``, loaded from
the file itself, and every fixture comes from the archive in this checkout or
from pytest's ``tmp_path``.  Nothing here reads a copy of the module, a fixture
directory under ``/tmp``, or any other path outside the tree under test: a
green run says something about the code that ships, and nothing about a
leftover probe from an earlier lane.

Run from anywhere::

    python -m pytest -q -p no:cacheprovider tests/test_prelease_text_fidelity.py
"""
from __future__ import annotations

import difflib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

#: The checkout under test, derived from this file so the suite is portable.
REPO = Path(__file__).resolve().parents[1]
GATES = REPO / "benchmarks" / "results" / "gates"
LEDGER = REPO / "benchmarks" / "ledger"
SUBJECT = REPO / "scripts" / "prelease_publish.py"

#: The three records an author hand-edited into a mixed layout: no single
#: json.dumps() style reproduces them, so only the splice path preserves them.
MIXED_LAYOUT = {"121236", "123320", "235932"}

#: Floor on the enumerated population (``gates/*/pytest.json`` plus
#: ``ledger/*.json``).  A cycle adds records and removes none -- across the 40
#: commits that last touched this archive the count only rose, 2211 -> 2249 --
#: so what needs pinning is that the enumeration still sees the archive, not
#: the archive's exact size.  An exact ``==`` needs a hand edit every cycle and
#: went red the moment the next cycle landed (2244 -> 2246 with 171344).
#: Lower this floor only in a commit that really deletes records; never
#: refresh it to make a failure go away.
ARCHIVE_FLOOR = 2249  # enumerated files at 65a1e88b


def load_subject():
    """Import ``scripts/prelease_publish.py`` from the checkout under test."""
    spec = importlib.util.spec_from_file_location("prelease_publish_under_test", SUBJECT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # @dataclass resolves annotations through sys.modules, so register first.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def pub():
    assert SUBJECT.is_file(), f"subject missing: {SUBJECT}"
    return load_subject()


def diff_stats(before: str, after: str) -> dict[str, int]:
    """Line-level accounting used to prove the stamp did not reflow the file."""
    old = before.splitlines()
    new = after.splitlines()
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    touched = added = removed = destroyed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        touched += max(i2 - i1, j2 - j1)
        added += j2 - j1
        removed += i2 - i1
        if tag == "replace":
            al, bl = old[i1:i2], new[j1:j2]
            for k, line in enumerate(al):
                if k >= len(bl) or not (bl[k].startswith(line) or line.startswith(bl[k])):
                    destroyed += 1
    return {"touched": touched, "added": added, "removed": removed, "destroyed": destroyed}


def stage(tmp_path: Path, run_id: str) -> tuple[Path, str]:
    """Copy the archive's record for ``run_id`` into a scratch gate directory."""
    src = GATES / run_id / "pytest.json"
    dst = tmp_path / run_id / "pytest.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst, src.read_text(encoding="utf-8")


def test_style_roundtrip_is_byte_exact_except_hand_edited(pub):
    """record_style+dumps must reproduce every canonical file byte-for-byte."""
    files = list(GATES.glob("*/pytest.json")) + list(LEDGER.glob("*.json"))
    exact = 0
    failed = set()
    for path in files:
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
    assert len(files) >= ARCHIVE_FLOOR, (
        f"enumeration saw {len(files)} files, expected at least {ARCHIVE_FLOOR}: "
        "a glob stopped matching or records were removed (lower the floor only "
        "in a commit that really deletes records)"
    )
    assert failed == MIXED_LAYOUT
    assert exact + len(failed) == len(files)


def test_stamp_splices_indent2_without_reflow(pub, tmp_path):
    """The real stamp helper adds the block; it must not rewrite author lines."""
    dst, before = stage(tmp_path, "001222")
    assert before.startswith('{\n  "'), "fixture is not indent=2"
    changed, why = pub.stamp_run_tree("001222", gates_dir=tmp_path)
    assert why is None and changed
    after = dst.read_text(encoding="utf-8")
    assert after.startswith('{\n  "'), "indent=1 reflow came back"
    stats = diff_stats(before, after)
    assert stats["destroyed"] == 0, stats
    assert stats["removed"] == 1, stats  # only the comma on the last member
    after_doc, before_doc = json.loads(after), json.loads(before)
    assert after_doc["published"]["contract"] == pub.RUN_TREE_CONTRACT
    assert {k: v for k, v in after_doc.items() if k != "published"} == before_doc


def test_missing_trailing_newline_is_preserved(pub, tmp_path):
    dst, before = stage(tmp_path, "063828")
    assert not before.endswith("\n")
    pub.stamp_run_tree("063828", gates_dir=tmp_path)
    after = dst.read_text(encoding="utf-8")
    assert not after.endswith("\n"), "write added a newline the author did not have"
    assert diff_stats(before, after)["destroyed"] == 0


def test_ensure_ascii_style_is_preserved(pub, tmp_path):
    """A record written with \\uXXXX escapes must not be decoded to raw CJK."""
    dst, before = stage(tmp_path, "090007")
    assert "\\u" in before
    pub.stamp_run_tree("090007", gates_dir=tmp_path)
    after = dst.read_text(encoding="utf-8")
    assert "\\u" in after
    assert not any(ord(ch) > 127 for ch in after)
    assert diff_stats(before, after)["destroyed"] == 0


def test_hand_edited_layout_survives_the_stamp(pub, tmp_path):
    """121236's one-line ``new_tests`` list is the author's layout, not slop."""
    dst, before = stage(tmp_path, "121236")
    list_line = next(line for line in before.splitlines() if '"new_tests"' in line)
    pub.stamp_run_tree("121236", gates_dir=tmp_path)
    after = dst.read_text(encoding="utf-8")
    assert list_line in after.splitlines(), "hand-written list was reflowed"
    assert diff_stats(before, after)["destroyed"] == 0


def test_second_stamp_is_byte_noop_and_compact_stays_one_line(pub, tmp_path):
    dst, before = stage(tmp_path, "104009")
    assert len(before.splitlines()) == 1
    pub.stamp_run_tree("104009", gates_dir=tmp_path)
    once = dst.read_text(encoding="utf-8")
    assert len(once.splitlines()) == 1, "single-line record was exploded"
    # a retry at the same HEAD must not change one byte
    changed, why = pub.stamp_run_tree("104009", gates_dir=tmp_path)
    assert changed == [] and why is None
    assert dst.read_text(encoding="utf-8") == once
