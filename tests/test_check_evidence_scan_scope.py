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
import json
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


def _staged(tmp_path, cyc="999999"):
    """A gate dir that holds an in-flight marker and a half-written record."""
    d = tmp_path / "benchmarks" / "results" / "gates" / cyc
    d.mkdir(parents=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir()
    # A10 refuses an index that holds no row at all, so the tree needs one
    # unrelated row for the scan to reach A15 at all.
    (ledger / "999998.json").write_text('{"run_id": "999998", "decision": "rejected"}',
                                        encoding="utf-8")
    (d / "in_flight.json").write_text('{"pid": 1}', encoding="utf-8")
    (d / "no_gate.json").write_text('{"cycle": "%s"}' % cyc, encoding="utf-8")
    return d


def test_an_in_flight_marker_skips_a_half_written_dir(tmp_path, capsys):
    """A15: the dir is a declaration, not evidence, so it is not judged yet.

    run_gate/publish stage a gate dir before the record is complete; judging it
    mid-write produces a permanent ERROR for a cycle that has no ledger row.
    """
    d = _staged(tmp_path)
    assert ce.main([str(d), "--baseline", str(BASELINE)]) == 0
    out = capsys.readouterr().out
    assert "A15-inflight-skip" in out
    assert "scanned 0 evidence dir(s)" in out
    assert "RESULT: PASS" in out


def test_an_in_flight_marker_on_a_recorded_cycle_fails_closed(tmp_path, capsys):
    """A15 must not excuse a dir that is already evidence.

    Once a ledger row claims the cycle the marker is a stale artifact left on
    top of real evidence, and honouring it would silence the next scan.
    """
    d = _staged(tmp_path)
    ledger = tmp_path / "benchmarks" / "ledger"
    (ledger / "999999.json").write_text(json.dumps({
        "schema_version": 2, "run_id": "999999", "decision": "rejected",
        "gate_artifact": "benchmarks/results/gates/999999/no_gate.json",
    }), encoding="utf-8")
    assert ce.main([str(d), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A15-inflight-recorded" in out
    assert "A15-inflight-skip" not in out
    assert "RESULT: FAIL" in out


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))


def _a16_archive(tmp_path, *, exact, total, passed):
    """benchmarks/{ledger,gates/000001}: one accepted row citing its own gate dir.

    ledger_root() resolves by ancestry from the path handed to main(), so this
    tmp tree needs no monkeypatch.  000001 is below GEN2, so check_dir() judges
    it as pre-schema and A0/A1/A2 stay quiet about the deliberately minimal
    no_gate.json.
    """
    gate = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gate.mkdir(parents=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (gate / "no_gate.json").write_text('{"kind": "no_gate"}', encoding="utf-8")
    (gate / "accuracy.json").write_text(json.dumps({
        "exact": exact, "total": total, "passed": passed,
        "mode": "exact", "token_agreement": 1.0}), encoding="utf-8")
    (ledger / "000001.json").write_text(json.dumps({
        "run_id": "000001", "decision": "accepted",
        "gate_artifact": "benchmarks/results/gates/000001/no_gate.json"}),
        encoding="utf-8")
    return gate


def _a16_lines(out):
    """Only A16's own findings.

    The minimal tree also fails A1-kind, A2-identity and A12-artifact-unreadable
    (no_gate.json is not a comparison record), so main() returns 1 in BOTH
    halves and the exit code cannot isolate A16.  Filter the report by the check
    prefix instead; run() also hands back rep if a structural assertion is
    preferred.
    """
    return [ln for ln in out.splitlines() if "A16-" in ln]


def test_a_certificate_that_is_not_exact_fails_a16(tmp_path, capsys):
    gate = _a16_archive(tmp_path, exact=11, total=12, passed=False)
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A16-accuracy-not-exact" in out
    assert "exact=11" in out and "total=12" in out and "passed=False" in out


def test_an_exact_certificate_does_not_fire_a16(tmp_path, capsys):
    gate = _a16_archive(tmp_path, exact=12, total=12, passed=True)
    ce.main([str(gate), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert _a16_lines(out) == []
    assert "accuracy: 1 accepted row(s) considered, 1 certificate(s) re-read" in out


def test_a_deleted_certificate_fails_a16(tmp_path, capsys):
    """An accepted row whose certificate was removed must not read as exact."""
    gate = _a16_archive(tmp_path, exact=12, total=12, passed=True)
    (gate / "accuracy.json").unlink()
    ce.main([str(gate), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert "A16-accuracy-missing" in out
    assert "accuracy: 1 accepted row(s) considered, 1 certificate(s) re-read" in out


def test_an_unreadable_certificate_fails_a16(tmp_path, capsys):
    """A truncated certificate is a damaged input, never a silent absence."""
    gate = _a16_archive(tmp_path, exact=12, total=12, passed=True)
    (gate / "accuracy.json").write_text('{"exact": 12,', encoding="utf-8")
    ce.main([str(gate), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert "A16-accuracy-unreadable" in out


def test_a_certificate_with_a_duplicate_passed_key_fails_a16(tmp_path, capsys):
    """A verdict-bearing JSON document that answers twice has no answer.

    ``json.load`` is last-wins, so ``"passed": false, "passed": true`` was
    re-read as a certificate of exactness and the cycle PASSed while the
    evidence file on disk also said the run did not pass.  A strict reader (or
    a human, or a first-wins parser) sees the opposite verdict, so the gate's
    answer is not reproducible from its own artifact.
    """
    gate = _a16_archive(tmp_path, exact=12, total=12, passed=True)
    (gate / "accuracy.json").write_text(
        '{"exact": 12, "total": 12, "passed": false, "passed": true,'
        ' "mode": "exact"}', encoding="utf-8")
    ce.main([str(gate), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert "A16-accuracy-unreadable" in "".join(_a16_lines(out))



def _write_cert(gate, cert):
    (gate / "accuracy.json").write_text(json.dumps(cert), encoding="utf-8")


@pytest.mark.parametrize("cert,why", [
    ({"exact": 0, "total": 0, "passed": True, "mode": "exact"},
     "compares nothing"),
    ({"exact": 12, "total": 12, "passed": True,
      "token_agreement": 0.5, "mode": "approx"}, "not 1.0"),
    ({"exact": "12", "total": "12", "passed": True, "mode": "exact"},
     "is not an int"),
])
def test_a_certificate_the_writer_would_refuse_fails_a17(tmp_path, capsys, cert, why):
    """A17: A16's 12/12 square must also clear record_ledger.accuracy_gate().

    A16 compares the two counters with each other, so 0/0, ``"12"``/``"12"``
    and a 12/12 square carrying ``token_agreement: 0.5`` or ``mode: "approx"``
    all read as exactness while the row's own producer would refuse them.
    """
    gate = _a16_archive(tmp_path, exact=12, total=12, passed=True)
    _write_cert(gate, cert)
    assert ce.main([str(gate), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A17-accuracy-unadmitted" in out and why in out
    assert _a16_lines(out) == []
    assert ("1 certificate(s) re-read, 0 skipped as uncited legacy, "
            "1 not admitted as exact") in out


def test_an_admissible_certificate_passes_a17(tmp_path, capsys):
    """The 082254/091641/172002 shape stays silent: A17 is not a new A16."""
    gate = _a16_archive(tmp_path, exact=12, total=12, passed=True)
    _write_cert(gate, {"exact": 12, "total": 12, "passed": True,
                       "token_agreement": 1.0, "mode": "exact"})
    ce.main([str(gate), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert "A17-" not in out and _a16_lines(out) == []
    assert "0 not admitted as exact" in out
