"""A scan that examined nothing must not report PASS (A8/A9).

check_evidence.py is the release step that certifies a cycle's evidence, and it
used to expand a requested path with `elif os.path.isdir(p)`: a path that did
not exist appended nothing, `dirs` stayed empty, no A/B/C/D/E check could fire,
and the run still printed "scanned 0 evidence dir(s) ... RESULT: PASS" and
exited 0. The reachable triggers are the ones that matter -- a mistyped gate
dir, or a stale MINI_VLLM_GATES -- because those are exactly the runs in which
the checker is the only thing standing between a broken cycle and a green
release. The fix keys on "the requested thing does not exist" (A8) and "the
whole-archive root yielded no evidence dir" (A9), not on scanned == 0 alone:
an explicitly named pre-schema dir exists, was examined, and stays green.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_evidence.py"
GATES = ROOT / "benchmarks" / "results" / "gates"
BASELINE = ROOT / "scripts" / "evidence_baseline.json"

spec = importlib.util.spec_from_file_location("check_evidence_scope", SCRIPT)
ce = importlib.util.module_from_spec(spec)
sys.modules["check_evidence_scope"] = ce
spec.loader.exec_module(ce)


def test_a_missing_path_argument_cannot_report_pass(tmp_path, capsys):
    missing = tmp_path / "DOES-NOT-EXIST"
    assert ce.main([str(missing), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "scanned 0 evidence dir(s)" in out
    assert "A8-path-missing" in out
    assert "RESULT: PASS" not in out
    assert "RESULT: FAIL" in out


def test_a_stale_gates_root_in_the_env_cannot_report_pass(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "nope-gates"
    monkeypatch.setenv("MINI_VLLM_GATES", str(missing))
    assert ce.main(["--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A8-path-missing" in out
    assert "RESULT: PASS" not in out


def test_an_existing_but_empty_gates_root_cannot_report_pass(tmp_path, monkeypatch, capsys):
    empty = tmp_path / "empty-gates"
    empty.mkdir()
    monkeypatch.setenv("MINI_VLLM_GATES", str(empty))
    assert ce.main(["--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A9-nothing-scanned" in out
    assert "RESULT: FAIL" in out


def test_the_real_archive_still_passes_by_default_discovery(monkeypatch):
    """The fail-closed rules must not red the tree they are meant to certify."""
    monkeypatch.delenv("MINI_VLLM_GATES", raising=False)
    rep, scanned, skipped, known, frozen, bad = ce.run(None, None, str(BASELINE))
    assert scanned >= 40, "whole-archive discovery found almost nothing"
    assert bad == []
    assert ce.main(["--baseline", str(BASELINE)]) == 0


def test_a_named_pre_schema_dir_is_still_examined_and_green(tmp_path, capsys):
    """Pinned pre-existing behaviour: an old dir EXISTS, so it is not A8.

    Changing this to a refusal would rewrite how pre-schema history is read,
    which is a different variable; the fix deliberately keeps it.
    """
    old = tmp_path / "120804"
    old.mkdir()
    assert ce.main([str(old), "--baseline", str(BASELINE)]) == 0
    out = capsys.readouterr().out
    assert "scanned 0 evidence dir(s)" in out
    assert "RESULT: PASS" in out


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
