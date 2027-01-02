"""A15: the gate dir declares itself in flight exactly while it has no record.

``scripts/check_evidence.py`` honours ``in_flight.json`` (``IN_FLIGHT``) as a
declaration that a gate dir is not evidence yet.  Nothing ever wrote it, so for
the whole measurement window a staging dir looked like a cycle with no evidence
at all.  This file pins the WRITER half and the READER's staleness rule together,
because either one alone is a trap:

* written before ``candidate_dirty`` is sampled, an in-repo ``--out`` makes
  ``git status --porcelain`` report the marker and the gate fails itself with
  ``candidate_worktree_dirty`` (D1);
* written into a dir that already holds a record, it reds the archive with
  ``A15-inflight-recorded`` for the entire rerun window (D4);
* deleted unconditionally, a crashed run erases the fact that it crashed (the
  marker is the only surviving statement "this dir has no record");
* honoured on existence alone, a ``SIGKILL``ed gate leaves a permanent exit-0
  ``WARN`` that also suppresses ``check_dir`` forever -- fail-open (D2).

The gate tests drive the real ``main()`` with the model, the bench servers and
``git`` replaced by observation seams, and record whether the marker was on disk
at every one of them; that is how ordering is measured rather than asserted from
source text.  No engine, no worktree, no network, no real gate.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import run_gate

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_evidence.py"
BASELINE = ROOT / "scripts" / "evidence_baseline.json"

#: What ``scripts/check_evidence.py`` names the sentinel today.  Pinned literally
#: as well as by equality: the name travels in release prose and operator muscle
#: memory, so renaming it is a contract change rather than a refactor.
SENTINEL = "in_flight.json"


def _check_evidence():
    """Load ``scripts/check_evidence.py`` exactly as its own tests do."""
    name = "check_evidence_in_flight_contract"
    module = sys.modules.get(name)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ce = _check_evidence()


class _Harness(SimpleNamespace):
    """The out dir, its marker, and the observation log."""

    def index_of(self, seam: str) -> int:
        for i, (name, _) in enumerate(self.trace):
            if name == seam:
                return i
        raise AssertionError(f"seam {seam!r} was never reached; got {self.trace}")

    def after(self, index: int):
        return [(seam, present) for seam, present in self.trace[index + 1:]]

    def before(self, index: int):
        return [(seam, present) for seam, present in self.trace[:index]]


def _install(tmp_path, monkeypatch, *, decide=None, run_case_hook=None,
             pre_record=None, pre_marker=None) -> _Harness:
    """Replace the gate's I/O seams with observers; return the recorded trace.

    ``pre_record`` seeds ``--out`` with a finished record before the run, i.e.
    a rerun into a directory that already is evidence.
    """
    out_dir = tmp_path / "gate-out"
    out_dir.mkdir()
    if pre_record:
        (out_dir / pre_record).write_text('{"seeded": true}', encoding="utf-8")
    marker = out_dir / getattr(run_gate, "IN_FLIGHT", SENTINEL)
    if pre_marker is not None:
        # A dead predecessor's leftover, exactly as a SIGKILL leaves it.
        marker.write_text(json.dumps(pre_marker), encoding="utf-8")
    trace: list[tuple[str, bool]] = []

    def observe(seam: str) -> bool:
        present = marker.is_file()
        trace.append((seam, present))
        return present

    def fake_git(repo, *args):
        observe("git " + " ".join(str(a) for a in args))
        if args[:3] == ("worktree", "add", "--detach"):
            return ""
        if args[:2] == ("worktree", "remove"):
            return ""
        if args[:2] == ("rev-parse", "HEAD"):
            return "c0ffee1"
        if args[:2] == ("rev-parse", "--abbrev-ref"):
            return "bench-dev-improved-112453-agent1"
        if args[:2] == ("status", "--porcelain"):
            return ""
        if args[:1] == ("rev-parse",) and str(args[1]).endswith("^{commit}"):
            return "base000"
        raise AssertionError(f"unexpected git call in test: {args!r}")

    def fake_run(cmd, **kwargs):
        # Only the model sha256sum survives into this synthetic run.
        assert Path(cmd[0]).name == "sha256sum", cmd
        return SimpleNamespace(returncode=0, stdout=f"deadbeef  {cmd[-1]}\n", stderr="")

    class FakeServer:
        """Stands in for the bench_gate process; every call probes the marker."""

        def __init__(self, repo, tag, args, log):
            observe(f"server:{tag}")
            self.tag = tag

        def run_case(self, case, reps=1):
            observe(f"rep:{self.tag}:{case}")
            if run_case_hook is not None:
                run_case_hook(self.tag, case)
            if case == "prefill_512":
                return [{"ttft_p50_ms": 95.0 if self.tag == "candidate" else 100.0}]
            tok = 105.0 if self.tag == "candidate" else 100.0
            return [{"out_tok_s": tok, "decode_tok_s": tok, "ttft_p50_ms": 40.0}]

        def close(self):
            observe(f"close:{self.tag}")

    monkeypatch.setattr(run_gate, "git", fake_git)
    monkeypatch.setattr(run_gate, "BenchServer", FakeServer)
    monkeypatch.setattr(
        run_gate, "tempfile",
        SimpleNamespace(mkdtemp=lambda **kwargs: str(tmp_path / "baseline-wt")),
    )
    monkeypatch.setattr(run_gate, "subprocess", SimpleNamespace(run=fake_run))
    monkeypatch.setattr(run_gate, "_torch_version", lambda: None)
    monkeypatch.setattr(
        run_gate, "decide",
        decide if decide is not None else (lambda metrics, rounds, args, sentinel: (1.05, [])),
    )
    monkeypatch.setattr(sys, "argv", [
        "run_gate.py",
        "--out", str(out_dir),
        "--candidate-repo", str(tmp_path),
        "--model", str(tmp_path / "model"),
        "--baseline-ref", "prerelease",
        "--rounds", "2",
        "--cooldown", "0",
        "--burn-in", "0",
        "--run-id", "cyc112453",
    ])
    return _Harness(out_dir=out_dir, marker=marker, trace=trace)


# --------------------------------------------------------------------------- #
# one filename, two halves
# --------------------------------------------------------------------------- #


def test_the_writer_and_the_validator_share_one_filename():
    writer = getattr(run_gate, "IN_FLIGHT", None)
    assert writer is not None, (
        "scripts/run_gate.py defines no IN_FLIGHT sentinel; the A15 writer half "
        "is missing and check_evidence.py's A15 branch can never fire for a live gate"
    )
    assert writer == ce.IN_FLIGHT, (
        f"the two halves disagree: run_gate.IN_FLIGHT={writer!r} vs "
        f"check_evidence.IN_FLIGHT={ce.IN_FLIGHT!r}; the writer would create a "
        "file the validator ignores"
    )
    assert ce.IN_FLIGHT == SENTINEL, (
        f"check_evidence.IN_FLIGHT is {ce.IN_FLIGHT!r}, not the release contract's "
        f"{SENTINEL!r}; renaming the sentinel is a contract change"
    )


def test_the_marker_payload_declares_pid_ttl_and_run_id(tmp_path):
    """The payload is what makes a leftover distinguishable from a live gate."""
    out_dir = tmp_path / "20261202-112530"
    out_dir.mkdir()
    assert run_gate._mark_in_flight(out_dir, "20261202-112530") is True
    payload = json.loads((out_dir / SENTINEL).read_text(encoding="utf-8"))
    assert payload["pid"] == os.getpid()
    assert payload["run_id"] == "20261202-112530"
    assert payload["record"] == "comparison.json"
    assert payload["created_at"]
    assert payload["ttl_s"] == run_gate.IN_FLIGHT_TTL_S > 0
    assert payload["ttl_s"] <= ce.IN_FLIGHT_MAX_TTL_S, (
        "a writer that declares a ttl above the reader's cap would be judged "
        "stale while its gate is still running"
    )


# --------------------------------------------------------------------------- #
# rule 1: after the dirty sample, before the measured window
# --------------------------------------------------------------------------- #


def test_the_marker_appears_only_after_the_dirty_sample(tmp_path, monkeypatch):
    """D1: the marker must not exist when ``git status --porcelain`` runs.

    An in-repo ``--out`` is the only configuration in which the marker is ever
    scanned, and it is exactly the one a pre-sample write breaks: the marker is
    untracked and not ignored, so the gate would report its own marker as a
    dirty candidate worktree and fail with ``candidate_worktree_dirty``.
    """
    h = _install(tmp_path, monkeypatch)
    run_gate.main()

    dirty = h.index_of("git status --porcelain")
    before = [(seam, present) for seam, present in h.before(dirty) if present]
    assert not before, f"the marker existed before the dirty sample: {before}"
    assert any(seam.startswith("rep:") for seam, _ in h.trace), "no rep ran"

    # Everything from the sample onwards -- baseline sha, model sha, worktree
    # add, server start, every rep -- must see the marker, except the teardown
    # that runs after the record was written.
    missing = [seam for seam, present in h.after(dirty)
               if not present and not seam.startswith("git worktree remove")]
    assert not missing, (
        "the gate out_dir was visible to a concurrent scan with no marker and no "
        f"record at these seams: {missing}"
    )


# --------------------------------------------------------------------------- #
# rule 2: never stage a marker in a dir that is already evidence (D4)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("record", ["comparison.json", "gate.json", "no_gate.json"])
def test_no_marker_is_staged_in_a_dir_that_already_has_a_record(tmp_path, monkeypatch, record):
    """A rerun into a recorded dir must not cover it for the whole rerun."""
    h = _install(tmp_path, monkeypatch, pre_record=record)
    assert run_gate.main() is None
    seen = [seam for seam, present in h.trace if present]
    assert not seen, (
        f"{record} was already in --out, so this is a rerun or an archived dir, "
        f"not a gate in flight; a marker was still staged at {seen}"
    )
    assert (h.out_dir / "comparison.json").is_file()


# --------------------------------------------------------------------------- #
# rule 3: delete iff the record was written
# --------------------------------------------------------------------------- #


def test_the_marker_is_removed_when_the_record_is_written(tmp_path, monkeypatch):
    h = _install(tmp_path, monkeypatch)
    run_gate.main()
    assert (h.out_dir / "comparison.json").is_file()
    assert not h.marker.exists(), (
        "a successful gate left the marker behind; the dir is recorded and marked, "
        "which the validator fails closed as A15-inflight-recorded"
    )
    # The clear must precede the worktree teardown, which can raise.
    removals = [present for seam, present in h.trace if seam.startswith("git worktree remove")]
    assert removals and not any(removals)


def test_the_marker_is_removed_when_the_gate_fails_but_writes_its_record(tmp_path, monkeypatch):
    """A failing verdict still writes ``comparison.json``: that is a record."""
    h = _install(tmp_path, monkeypatch,
                 decide=lambda metrics, rounds, args, sentinel: (0.81, ["perf_index_below_min"]))
    with pytest.raises(SystemExit):
        run_gate.main()
    assert (h.out_dir / "comparison.json").is_file(), "the failed gate wrote no record"
    assert not h.marker.exists(), (
        "a gate that exited 1 after writing comparison.json left the marker; the "
        "dir is evidence now"
    )


def test_the_marker_survives_when_no_record_was_written(tmp_path, monkeypatch):
    """Delete-if-record, never unconditionally: a crash must leave its trace.

    The marker is the only surviving statement that this dir has no record, and
    the reader's staleness rule (dead pid / age bound) is what turns it back into
    a judged dir -- deleting it here would silently restore "no marker, no
    record", i.e. the pre-A15 state with no evidence that anything crashed.
    """
    def crashed_verdict(*args, **kwargs):
        raise SystemExit(3)

    h = _install(tmp_path, monkeypatch, decide=crashed_verdict)
    with pytest.raises(SystemExit):
        run_gate.main()
    assert not (h.out_dir / "comparison.json").exists()
    assert h.marker.is_file(), (
        "no comparison.json was written, so the marker must survive: it declares "
        "'no record', which is true"
    )


def test_a_foreign_marker_is_not_ours_to_delete(tmp_path):
    """Compare-and-delete: another run's live declaration must survive us (A3).

    Two gates can share one ``--out`` dir.  Rule 3 says "delete iff record", but
    the record this run wrote is not the record the OTHER marker is deferring
    to: unlinking it would erase a live gate's declaration and the next scan
    would judge its half-written dir.
    """
    d = tmp_path / "out"
    d.mkdir()
    assert run_gate._mark_in_flight(d, "20261202-235959") is True
    (d / "comparison.json").write_text("{}", encoding="utf-8")
    assert run_gate._clear_in_flight(d, d / "comparison.json", "20261202-000001") is False
    assert (d / SENTINEL).is_file(), "a foreign marker is not this run's to clear"
    assert run_gate._clear_in_flight(d, d / "comparison.json", "20261202-235959") is True
    assert not (d / SENTINEL).exists()


# --------------------------------------------------------------------------- #
# rule 5: a crashed predecessor must not poison the next gate (A1)
# --------------------------------------------------------------------------- #


def _stale_payload(*, pid="dead", age_s=0.0, run_id="20261202-010101"):
    """A marker a crashed gate leaves behind: gone process or expired age."""
    return {
        "pid": _dead_pid() if pid == "dead" else pid,
        "run_id": run_id,
        "record": "comparison.json",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z",
                                    time.localtime(time.time() - age_s)),
        "ttl_s": 1800,
    }


def test_a_stale_marker_is_swept_before_the_dirty_sample(tmp_path, monkeypatch):
    """A1: the predecessor's untracked marker is OUR dirty file at that seam.

    ``git status --porcelain`` is what decides ``candidate_worktree_dirty``; an
    in-repo ``--out`` holding a dead run's ``in_flight.json`` is reported there
    and the gate dies before running a case.  Sweeping before the sample is the
    only ordering that makes a retry possible at all.
    """
    h = _install(tmp_path, monkeypatch, pre_marker=_stale_payload())
    assert run_gate.main() is None
    sample = h.index_of("git status --porcelain")
    assert h.trace[sample][1] is False, (
        "the predecessor's marker was still on disk when git status ran, so the "
        "gate would have failed with candidate_worktree_dirty"
    )
    # The marker this run arms afterwards must still exist for the whole window.
    later = [present for seam, present in h.trace[sample + 1:]
             if seam.startswith("rep:")]
    assert later and all(later), f"our own marker vanished during the run: {h.trace}"


def test_a_crashed_gate_does_not_poison_the_next_gate(tmp_path, monkeypatch):
    """The end-to-end shape of A1: crash leftover, then a full judged run."""
    h = _install(tmp_path, monkeypatch, pre_marker=_stale_payload(pid="dead"))
    assert run_gate.main() is None
    assert (h.out_dir / "comparison.json").is_file(), (
        "the retry never produced a record; the sweep did not free the tree"
    )
    assert not h.marker.exists(), "the record was written, so the marker must be gone"


@pytest.mark.parametrize("age_s,pid", [(0.0, "alive"), (7200.0, "alive")])
def test_a_live_marker_is_not_swept(tmp_path, monkeypatch, age_s, pid):
    """The sweep may only ever KEEP a file that might be live (A2/A3).

    ``in_flight_state`` calls an over-age marker stale even while its pid is
    alive, because the age bound has to carry the positive side.  The sweeper
    must not: ``pid_alive`` returning ``True`` is no information, and deleting
    another gate's declaration mid-run would make its dir look like evidence in
    progress.  A fresh live marker is unambiguous.
    """
    d = tmp_path / "gate-out"
    d.mkdir()
    payload = _stale_payload(pid=os.getpid(), age_s=age_s)
    (d / SENTINEL).write_text(json.dumps(payload), encoding="utf-8")
    assert run_gate._sweep_stale_in_flight(d) is False
    assert (d / SENTINEL).is_file()
    assert json.loads((d / SENTINEL).read_text(encoding="utf-8")) == payload


def test_a_foreign_marker_with_a_live_writer_is_not_ours_to_delete(tmp_path):
    """Ownership in the sweep is liveness, not ``run_id`` (A3)."""
    d = tmp_path / "gate-out"
    d.mkdir()
    (d / SENTINEL).write_text(json.dumps(
        _stale_payload(pid=os.getpid(), age_s=10_000, run_id="20261201-235900")),
        encoding="utf-8")
    assert run_gate._sweep_stale_in_flight(d) is False
    assert (d / SENTINEL).is_file()


@pytest.mark.parametrize("payload", [
    {"pid": "dead", "age_s": 0.0},
    {"pid": "dead", "age_s": 7200.0},
    {"pid": "none", "age_s": 0.0},
    {"pid": "none", "age_s": 7200.0},
    {"truncated": True, "age_s": 7200.0},
])
def test_the_sweep_verdict_follows_check_evidence(tmp_path, payload):
    """Delegation, not a second rule: the gate must ask the reader, verbatim.

    If ``run_gate`` ever grows its own ttl/age arithmetic, the two halves drift
    and a marker can be "stale" to one and "live" to the other -- the exact
    failure mode A15 exists to remove.  ``ce`` is the same file the scan runs.
    """
    age_s = payload.pop("age_s")
    if payload.get("truncated"):
        body = '{"pid": '
    elif payload.get("pid") == "none":
        body = json.dumps({"created_at": _stale_payload(age_s=age_s)["created_at"],
                           "ttl_s": 1800})
    else:
        body = json.dumps(_stale_payload(pid=payload["pid"], age_s=age_s))
    d = tmp_path / "gate-out"
    d.mkdir()
    (d / SENTINEL).write_text(body, encoding="utf-8")
    if age_s:
        stamp = (d / SENTINEL).stat().st_mtime - age_s
        os.utime(d / SENTINEL, (stamp, stamp))

    state, _why = ce.in_flight_state(str(d))
    declared = {}
    try:
        declared = json.loads(body)
    except ValueError:
        pass
    live_writer = ce.pid_alive(declared.get("pid")) is True if isinstance(declared, dict) else False
    expected = (state == "stale") and not live_writer
    assert run_gate._sweep_stale_in_flight(d) is expected
    assert (d / SENTINEL).is_file() is (not expected)


# --------------------------------------------------------------------------- #
# rule 6: a pid only counts on the host that wrote it (A2)
# --------------------------------------------------------------------------- #


def _foreign_payload(*, pid=None, age_s=0.0, host="some-other-box"):
    """A marker copied from another machine: its pid means nothing here."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z",
                          time.localtime(time.time() - age_s))
    return {"host": host, "pid": _dead_pid() if pid is None else pid,
            "run_id": "20261201-120000", "record": "comparison.json",
            "created_at": stamp, "ttl_s": 1800}


def test_the_marker_payload_declares_the_host_that_wrote_it(tmp_path):
    """A2: without the host stamp, a copied pid is indistinguishable from ours."""
    d = tmp_path / "20261202-115705"
    d.mkdir()
    assert run_gate._mark_in_flight(d, "20261202-115705") is True
    payload = json.loads((d / SENTINEL).read_text(encoding="utf-8"))
    assert payload["host"] == ce.HOST, (
        f"the writer stamped {payload.get('host')!r} but this scan is {ce.HOST!r}; "
        "a pid is only admissible evidence on the host that wrote the marker"
    )


def test_a_foreign_host_marker_is_not_provably_dead(tmp_path):
    """A dead-looking pid from another box says nothing about our processes."""
    d = tmp_path / "gate-out"
    d.mkdir()
    (d / SENTINEL).write_text(json.dumps(_foreign_payload()), encoding="utf-8")
    state, why = ce.in_flight_state(str(d))
    assert state == "live", (
        "a foreign marker was called stale on a pid this host never ran: " + why
    )


def test_a_live_foreign_gate_is_not_swept_by_our_pid_table(tmp_path):
    """The irreversible half: deleting another machine's declaration (A2)."""
    d = tmp_path / "gate-out"
    d.mkdir()
    (d / SENTINEL).write_text(json.dumps(_foreign_payload()), encoding="utf-8")
    assert run_gate._sweep_stale_in_flight(d) is False
    assert (d / SENTINEL).is_file(), (
        "the sweep unlinked a foreign live gate's declaration because the pid "
        "happened to be free on this host"
    )


def test_an_aged_foreign_marker_is_swept_by_its_age(tmp_path):
    """A2 must not make foreign leftovers immortal: the age bound still rules.

    This is also the pid-collision case: the payload carries THIS process's pid,
    which would read as alive and veto the sweep forever.  Because the marker is
    foreign, the pid is inadmissible, the age bound decides, and the leftover is
    swept like any other.
    """
    d = tmp_path / "gate-out"
    d.mkdir()
    (d / SENTINEL).write_text(json.dumps(
        _foreign_payload(pid=os.getpid(), age_s=7000.0)), encoding="utf-8")
    state, _why = ce.in_flight_state(str(d))
    assert state == "stale"
    assert run_gate._sweep_stale_in_flight(d) is True
    assert not (d / SENTINEL).exists()


def test_a_legacy_marker_without_a_host_keeps_todays_rule(tmp_path):
    """Compat: no host stamp means "assume ours", or old leftovers are unjudgeable."""
    d = tmp_path / "gate-out"
    d.mkdir()
    (d / SENTINEL).write_text(json.dumps({
        "pid": _dead_pid(), "run_id": "20261201-120000",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ttl_s": 1800,
    }), encoding="utf-8")
    assert ce.in_flight_state(str(d))[0] == "stale"
    assert run_gate._sweep_stale_in_flight(d) is True


# --------------------------------------------------------------------------- #
# rule 4: the reader must not honour a leftover (D2)
# --------------------------------------------------------------------------- #


def _dead_pid() -> int:
    """A pid that cannot exist on this kernel (past ``pid_max``)."""
    try:
        pid_max = int(Path("/proc/sys/kernel/pid_max").read_text().strip())
    except (OSError, ValueError):
        pid_max = 4194304
    return pid_max + 1


def _stage(tmp_path, cyc="999999", payload=None, age_s=0.0, row_cycle=None,
           record=True):
    """A gate dir holding a half-written record, exactly as a scan can catch it."""
    d = tmp_path / "benchmarks" / "results" / "gates" / cyc
    d.mkdir(parents=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir()
    # A10 refuses an index holding no row at all, so the tree needs one row.
    (ledger / "999998.json").write_text('{"run_id": "999998", "decision": "rejected"}',
                                        encoding="utf-8")
    if row_cycle:
        (ledger / f"{row_cycle}.json").write_text(json.dumps({
            "schema_version": 2, "run_id": row_cycle, "decision": "rejected",
            "gate_artifact": f"benchmarks/results/gates/{row_cycle}/no_gate.json",
        }), encoding="utf-8")
    if record:
        (d / "no_gate.json").write_text('{"cycle": "%s"}' % cyc, encoding="utf-8")
    marker = d / SENTINEL
    marker.write_text(json.dumps(payload if payload is not None else {"pid": os.getpid()}),
                      encoding="utf-8")
    if age_s:
        stamp = marker.stat().st_mtime - age_s
        os.utime(marker, (stamp, stamp))
    return d


def test_a_live_marker_is_honoured_and_a_dead_one_is_not(tmp_path, capsys):
    """Same dir shape, same payload shape; only the pid's liveness differs (D2).

    Neither dir has a record, so the two possible verdicts are exactly the two
    the reader can produce: skip (exit 0, "scanned 0") or judge (A0-no-evidence,
    exit 1, "scanned 1").  A dead pid must be the second one: honouring it would
    make a SIGKILLed gate's dir invisible for the rest of its life.
    """
    live = _stage(tmp_path / "live", payload={"pid": os.getpid(), "ttl_s": 1800},
                  record=False)
    assert ce.main([str(live), "--baseline", str(BASELINE)]) == 0
    out = capsys.readouterr().out
    assert "A15-inflight-skip" in out
    assert "scanned 0 evidence dir(s)" in out
    assert "A15-inflight-stale" not in out

    dead = _stage(tmp_path / "dead", payload={"pid": _dead_pid(), "ttl_s": 1800},
                  record=False)
    assert ce.main([str(dead), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A15-inflight-stale" in out
    assert "A0-no-evidence" in out, "the dir must be judged once the gate is gone"
    assert "scanned 1 evidence dir(s)" in out
    assert "A15-inflight-skip" not in out


def test_an_over_age_marker_is_stale_even_with_a_live_pid(tmp_path, capsys):
    """The age bound covers a marker whose payload cannot prove death."""
    old = _stage(tmp_path, payload={"pid": os.getpid(), "ttl_s": 60}, age_s=600,
                 record=False)
    assert ce.main([str(old), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A15-inflight-stale" in out
    assert "older than the age bound" in out
    assert "A0-no-evidence" in out
    assert "A15-inflight-skip" not in out


def test_an_unparseable_marker_falls_back_to_the_age_bound(tmp_path, capsys):
    """A crash can truncate the payload; the marker is still bounded."""
    d = _stage(tmp_path, payload={"pid": os.getpid()}, record=False)
    (d / SENTINEL).write_text('{"pid": ', encoding="utf-8")   # truncated write
    assert ce.main([str(d), "--baseline", str(BASELINE)]) == 0
    out = capsys.readouterr().out
    assert "A15-inflight-stale" in out or "A15-inflight-skip" in out
    # Fresh mtime, no pid: the age bound cannot fire yet, so it is a declaration.
    assert "A15-inflight-skip" in out


def test_a_stale_marker_on_a_recorded_cycle_is_judged_not_failed(tmp_path, capsys):
    """D2's permanent red: today a leftover on recorded evidence never clears.

    The record here is deliberately thin, so the dir's own A1/A3 arms fire.  That
    is the point: ``scanned 1`` proves ``check_dir`` ran instead of being skipped,
    and no ``A15-inflight-recorded`` means the leftover no longer reds the
    archive for a file no doc tells anyone to delete.
    """
    d = _stage(tmp_path, payload={"pid": _dead_pid()}, row_cycle="999999")
    ce.main([str(d), "--baseline", str(BASELINE)])
    out = capsys.readouterr().out
    assert "A15-inflight-recorded" not in out
    assert "A15-inflight-skip" not in out
    assert "A15-inflight-stale" in out
    assert "scanned 1 evidence dir(s)" in out


def test_an_old_created_at_beats_a_touched_mtime(tmp_path, capsys):
    """``git checkout`` resets mtime, so the payload must carry the start time.

    A marker that survived a commit and a clean clone has mtime == checkout
    time, i.e. it looks brand new forever.  Honouring mtime would restore
    exactly the permanent fail-open D2 removes, so the stamp ``run_gate.py``
    wrote wins: this marker's mtime is NOW, its ``created_at`` is a day old.
    """
    import datetime
    old = (datetime.datetime.now() - datetime.timedelta(seconds=86400)).strftime(
        "%Y-%m-%dT%H:%M:%S%z")
    d = _stage(tmp_path, payload={"pid": os.getpid(), "created_at": old,
                                  "ttl_s": 1800}, record=False)
    assert ce.main([str(d), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A15-inflight-stale" in out
    assert "from created_at" in out
    assert "A0-no-evidence" in out
    assert "A15-inflight-skip" not in out


def test_an_old_mtime_with_a_fresh_created_at_is_still_live(tmp_path, capsys):
    """The counterpart: a copied dir whose files got an older mtime is alive.

    Reading the payload both ways matters -- a rule that only ever shortened
    the bound would call a running gate stale after a ``cp -p`` from an older
    staging dir, and the reader would then judge a half-written cycle.
    """
    import datetime
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")
    d = _stage(tmp_path, payload={"pid": os.getpid(), "created_at": now,
                                  "ttl_s": 1800}, age_s=86400, record=False)
    assert ce.main([str(d), "--baseline", str(BASELINE)]) == 0
    out = capsys.readouterr().out
    assert "A15-inflight-skip" in out
    assert "from created_at" in out
    assert "scanned 0 evidence dir(s)" in out
    assert "A15-inflight-stale" not in out


def test_a_live_marker_on_a_recorded_cycle_still_fails_closed(tmp_path, capsys):
    """Unchanged: a live gate must not excuse a dir that is already evidence."""
    d = _stage(tmp_path, payload={"pid": os.getpid()}, row_cycle="999999")
    assert ce.main([str(d), "--baseline", str(BASELINE)]) == 1
    out = capsys.readouterr().out
    assert "A15-inflight-recorded" in out
    assert "A15-inflight-skip" not in out


if __name__ == "__main__":
    raise SystemExit(__import__("pytest").main([__file__]))
