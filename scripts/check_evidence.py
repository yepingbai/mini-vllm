#!/usr/bin/env python3
"""Read-only validator for benchmarks/results/gates/<cycle>/.
Required keys per schema-era record. A dir is schema-era when its cycle id is
>= 180002 (the schema generation) OR when the record itself carries a cycle or
test_suite claim: post-midnight ids sort below 180002 as strings, so the
record's shape, not the id's order, decides which generation it belongs to.
Fields:
cycle, kind, reason, decision, perf_index, changed_files,
timed_path_untouched, test_suite. Older dirs predate the schema and get
identity plus pytest arithmetic only, so no history is rewritten.
Checks: A schema/identity, (A6) changed_files citations, which must resolve
for gate/ledger artifacts so an erased evidence file cannot silently disable E,
and (A7) the pytest.json that A6 can only see when it is cited, which every
schema-era record claiming a test result must carry;
B decision vs passed; C prose perf_index / range vs
perf_index / perf_index_range; D prose dispatch counts vs delta / per_step; E
test_suite.result and pytest.json.summary vs pytest.json.passed (E1 treats a
payload with no integer as a hard error for the same schema-era records A7
makes ship the file, so the artifact cannot be present and empty); E4 refuses a
green claim whose own failed/errors count is non-zero; (G prose ratios,
advisory) and (A10) the ``gate_artifact`` every ledger row names, which nothing
opened: the ledger is the archive's index, so a row whose cited evidence has
been erased must fail here. (A12) the one artifact an accepted row cites, re-read
against the row itself. (A13) the frozen bundle an accepted row was published
into -- ``versions/vNNN/manifest.json``'s copied scalars and case triples,
``ledger.jsonl`` as BYTES, and ``metrics.csv`` against the manifest beside it:
A12 binds a row to what the row cites (one row in this archive), A13 to what
the publish chain froze from it (all of them), and neither document is read by
any other check. It reports COHERENCE between two in-archive documents, never
provenance: a row and its frozen copy rewritten together pass. (A17) the
approval each row cites, re-read against the ``approved.id`` in its own cycle's
``proposals_decision.json`` -- the binding that used to exist only as a line of
publish output, where it reported the archive instead of judging it. (A11) every
accepted row's ``perf_index`` must be
reproduced exactly from that row's OWN stored ``primary_tok_s_values`` /
``ttft_values`` -- an unconditional, threshold-free ERROR -- and a seeded 95%
bootstrap whose CI does not clear the recorded A/A envelope max is reported as
a WARN (or as an ERROR only for rows at/after ``A11_ENFORCE_FROM``, which is
None today); the bootstrap under-covers (it covers 1.0 in only 2 of 4 A/A
artifacts and gate_aa3's CI contains 1.03), so a PASS is a non-finding, never a
certificate. Usage: python scripts/check_evidence.py [--since CYCLE] [PATH ...]
Scans every gate dir by default; exit 1 on unbaselined errors, else 0.
A8 refuses a named path that does not exist and A9 a whole-archive root that
yields no evidence dir: a scan that examined nothing cannot report PASS.
"""
import argparse, ast, bisect, csv, datetime, glob, hashlib, html as _html, json, math, os, platform, random, re, statistics, subprocess, sys, time
GEN2, BAR = "180002", 1.03
# A15: the sentinel an operator/run_gate writes while a gate dir is being staged.
# It is a DECLARATION that the dir is not evidence yet; it is only honoured when no
# ledger row already claims the cycle (a row means the dir IS evidence, so a marker
# left on top of it is a stale artifact and must fail closed).
IN_FLIGHT = "in_flight.json"
# A15: a marker is a DECLARATION only while it can still be a live gate, never
# a leftover.  Existence alone cannot say which: run_gate.py cannot unlink after
# a SIGKILL, and honouring such a marker forever either silences the dir as a
# permanent exit-0 WARN (fail-open: check_dir is never called again) or, once a
# row claims the cycle, reds the archive permanently as A15-inflight-recorded
# for a file no doc tells anyone to delete (D2).  Staleness therefore needs a
# bound, but only an UPPER one can be positive: a pid may be reused or belong to
# another host/namespace, so a live pid proves nothing and a dead one is merely
# a shortcut.  The age bound carries the decision and is what a truncated or
# absent payload still satisfies.  The longest gate in the archive measured
# 248 s (n=42: p50 231, p99 245), so 1800 s is ~7x the worst run; a marker may
# declare its own ``ttl_s`` but never more than the hard cap.
IN_FLIGHT_TTL_S = 1800
IN_FLIGHT_MAX_TTL_S = 7200
# A2: the host that is running THIS scan.  A marker copied from another machine
# carries that machine's pid, and a local process may now own the number: a
# ``kill(pid, 0)`` on it answers about the wrong process entirely.  So pid
# evidence is admissible only for a marker this host wrote; a legacy marker with
# no ``host`` keeps the old rule (compat), because refusing to read it would
# leave a real leftover with no staleness evidence at all.
HOST = platform.node()
REQUIRED = ("cycle", "kind", "reason", "decision", "perf_index", "changed_files",
            "timed_path_untouched", "test_suite")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# A citation under these prefixes names a file this validator itself reads, so
# it is a claim about evidence rather than ordinary code history.
ARTIFACT_ROOTS = ("benchmarks/results/gates/", "benchmarks/ledger/")
BASELINE = os.path.join(HERE, "evidence_baseline.json")
# A11: an accepted row's perf_index multiplies the release chain, so it is
# re-derived from the row's OWN stored samples and a mismatch is an ERROR. That
# half is unconditional: no threshold, no switch, no opt-in.
#
# Dispersion is the advisory half: a seeded 95% bootstrap whose CI does not
# clear the recorded A/A envelope max is a WARN while A11_ENFORCE_FROM is None.
# Set it to an ISO-8601 ``created_at`` timestamp (with offset), e.g.
# "2026-12-01T00:00:00+0800", to turn exactly that finding into an ERROR for
# accepted rows created at/after it. It compares ``created_at``, NOT ``run_id``:
# cycle ids are HHMMSS time-of-day only and do not order across days, so
# "172002" > "142609" lexically even though 172002 was recorded a day earlier.
# Default None keeps every existing accepted row (all dated 2026-11-30) at WARN.
A11_ENFORCE_FROM = None
A11_BOOTSTRAP_DRAWS = 2000
A11_CASES = ("decode_b1", "decode_b8", "prefill_512")
A11_ENVELOPE = "benchmarks/results/gates/aa_calibration/summary.json"
# A12: an accepted row that names a gate_artifact which still resolves is bound
# to it, field for field. A11 replays a row against itself, so a coherent forgery
# passes; the artifact is the only in-archive witness of what the gate measured.
# COVERAGE LIMIT: exactly 1 of the 8 accepted rows is bindable today (172002).
# The 7 legacy v001-v007 rows name no gate_artifact and their gate dirs are gone,
# so A12 buys coherence between two in-archive documents, not provenance: a
# forger who rewrites the row and its artifact together still passes, and nothing
# hashes the artifact (provenance.gate_script_sha256 covers run_gate.py only).
A12_COPIED = ("kind", "config", "rounds", "metrics", "failure_reasons",
              "candidate", "baseline", "provenance")
A12_REQUIRED = ("kind", "metrics", "perf_index", "config", "rounds")
A12_TOL = (1e-12, 0.0)          # copied floats: 1e-12 relative, no absolute
A12_INDEX_TOL = (1e-9, 1e-12)   # perf_index: A11's own replay tolerance (:570)
# A13: the frozen ``benchmarks/results/versions/vNNN`` bundle is the only
# in-archive witness for 7 of the 8 accepted rows (A12 reaches 1).  The publish
# chain wrote it from the row: ``version_snapshot.py:423`` copies the ledger row
# byte for byte (``shutil.copyfile``, not a re-serialization) and :370-399 copies
# nine row scalars plus the three case triples into ``manifest.json``, while
# ``metrics.csv`` restates the same triples at 4dp (:246-260).  Nothing re-reads
# any of the three: ``check_release_state.py`` compares only run_id membership,
# cumulative and the bundle count (:173-222), ``prelease_publish.py --check``
# never byte-compares a bundle payload (:304-311; the versions/index.json entry
# at :516-521 is a dead list deleted at :553), ``gate_registry.py`` hashes the
# ledger only (:134-142), and ``ARTIFACT_ROOTS`` (:43) excludes versions/, so A10
# and A12 cannot resolve into a bundle at all.
#
# The row-to-bundle map is the WRITER'S, not the intuitive one:
# ``make_dashboard.load_cycles`` (:191-201) takes a tok_s case's
# ``primary_tok_s`` (falling back to ``out_tok_s``) but prefill_512's
# ``ttft_p50_ms``, and derives the ttft ratio by division when the recorded key
# is absent.  Using the intuitive map (primary_tok_s for prefill) reddens all 8
# real bundles: v001 prefill baseline is 1409.4081, its primary_tok_s 0.7095.
# ``agent`` is the second trap: :384 reads a key ``load_cycles`` never sets
# (:211-237), so every real manifest carries "" while the rows say agent1/lead;
# a literal copy comparison would report 8/8 bundles as drift.  It is therefore
# compared as "'' or equal", which still catches a forged non-empty value.
A13_BUNDLE_CASES = (("decode_b1", "tok_s"), ("decode_b8", "tok_s"),
                    ("prefill_512", "ttft"))
A13_TOL = A12_TOL        # a copied float: same 1e-12 relative, 0 absolute
# ``cv_max`` is frozen as a 2dp percentage (version_snapshot.py:422), so the
# comparison is at the writer's own resolution: 0.005 is the rounding half-ulp.
A13_CV_TOL = 0.005 + 1e-9
#: The six artifacts ``version_snapshot.BUNDLE_FILES`` writes into every vNNN.
#: ``manifest["files"]`` restates that list from the writer's constant, and the
#: directory is what actually shipped; neither was ever compared to the other.
A13_BUNDLE_FILES = ("manifest.json", "ledger.jsonl", "metrics.csv",
                    "trend.json", "dashboard.html", "README.md")
#: The three the arms above never open.  A missing README/trend/dashboard has no
#: other owner, so the inventory arm reports it; a missing manifest.json,
#: ledger.jsonl or metrics.csv already has one (layout / byte / payload) and
#: reporting it twice would be two ids for one defect.
A13_UNOWNED_FILES = ("trend.json", "dashboard.html", "README.md")
A13_CSV_TOL = 5e-05      # half-ulp of f"{value:.4f}" (version_snapshot.py:246-260)
A13_CSV_COLS = ("baseline", "candidate", "ratio_vs_baseline")
A13_VERSION_RE = re.compile(r"^v\d{3,}$")
_LINES = {}
def loc(path, *needles):
    try:
        if path not in _LINES:
            with open(path, encoding="utf-8", errors="replace") as f:
                _LINES[path] = f.read().splitlines()
        for n, line in enumerate(_LINES[path], 1):
            if all(x in line for x in needles):
                return f":{n}"
    except OSError:
        pass
    return ""
def num(x): return isinstance(x, (int, float)) and not isinstance(x, bool)
def add(rep, cyc, level, check, msg, path="", line=""):
    rep.append(dict(cycle=cyc, level=level, check=check, msg=msg, path=path, line=line))
def is_modern(cyc):
    """A dir that must carry an evidence file: a numeric cycle id >= GEN2.

    The isdigit() half is load-bearing. GEN2 is a string, so a bare
    ``cyc >= GEN2`` is true for any name starting above '1' -- the
    'aa_calibration' scaffold compares greater and would be reported as a
    missing-evidence cycle instead of the non-gate scaffold it is.
    """
    return cyc.isdigit() and cyc >= GEN2
def artifact_root(path):
    """Repo-relative form of `path` when it cites an evidence artifact.

    The gate dirs and the ledger are the only files E0-E3 read, and E0-E3 are
    entered only ``if os.path.exists(pytest.json)``; erasing the artifact
    therefore turns those checks off instead of failing them. A changed_files
    entry naming one is the record's own claim that the artifact is there, so
    it must still resolve. Everything else (mini_vllm/*.py, docs/, scripts/)
    is ordinary history: return None and never resolve it.
    """
    if not isinstance(path, str):
        return None
    p = path.strip().replace("\\", "/")
    if not p:
        return None
    if os.path.isabs(p):
        p = os.path.relpath(os.path.abspath(p), ROOT)
    while p.startswith("./"):
        p = p[2:]
    p = os.path.normpath(p).replace(os.sep, "/")
    if p == ".." or p.startswith("../"):
        return None
    return p if p.startswith(ARTIFACT_ROOTS) else None
def check_dir(dp, cyc, rep):
    ng, gf = (os.path.join(dp, n) for n in ("no_gate.json", "gate.json"))
    if not (os.path.exists(ng) or os.path.exists(gf)):
        if not is_modern(cyc):
            return False
        add(rep, cyc, "ERROR", "A0-no-evidence",
            "gate dir has neither no_gate.json nor gate.json; nothing was "
            "scanned, so a deleted or unmerged evidence file would otherwise "
            "turn this dir green by making it invisible", dp, "")
        return True
    fp = gf if os.path.exists(gf) else ng
    kind = os.path.basename(fp)[:-5]
    try:
        with open(fp, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        add(rep, cyc, "ERROR", "A0-json", str(e), fp)
        return True
    modern = is_modern(cyc)
    # The schema generation is a record shape, not a string order. is_modern()
    # keeps the pre-schema no-record dirs skipped, but a published post-midnight
    # record (002252, 003730, 005237, 011824, 014602) sorts below GEN2 and used
    # to escape every `modern`-gated check; `era` makes the required-field
    # family (A3/A4/A5/B1/B5, A7 and E1) agree on which records they cover.
    schema_era = "cycle" in d or "test_suite" in d
    era = modern or schema_era
    # A. identity and required keys
    if d.get("kind") != kind:
        add(rep, cyc, "ERROR", "A1-kind", f"kind={d.get('kind')!r} != {kind!r}", fp, loc(fp, '"kind"'))
    ident = d.get("cycle", d.get("run_id"))
    if str(ident) != cyc:
        add(rep, cyc, "ERROR", "A2-identity", f"identity={ident!r} != dir {cyc!r}",
            fp, loc(fp, '"cycle"') or loc(fp, '"run_id"'))
    if era:
        missing = [k for k in REQUIRED if k not in d]
        if missing:
            add(rep, cyc, "ERROR", "A3-required", f"missing {missing}", fp, ":1")
        if not str(d.get("reason") or "").strip():
            add(rep, cyc, "ERROR", "A4-reason", "empty reason", fp, loc(fp, '"reason"'))
        for k, typ in (("timed_path_untouched", bool), ("changed_files", list)):
            if not isinstance(d.get(k), typ):
                add(rep, cyc, "ERROR", "A5-" + k, f"{k}={d.get(k)!r}", fp, loc(fp, f'"{k}"'))
    # A6: the record's own citations, resolved. Nothing read changed_files
    # before, so a record could cite the very artifact that was deleted to
    # silence E0-E3 and still report PASS. Deliberately not gated on `modern`:
    # is_modern() compares strings, so the newest cycle ids after the midnight
    # wrap (002252, 003730) sort below GEN2 and are exempt from the A3/A4/A5
    # block; gating A6 there would exempt exactly the records that matter.
    cfs = d.get("changed_files")
    for cf in cfs if isinstance(cfs, list) else ():
        ap = artifact_root(cf)
        if ap is not None and not os.path.exists(os.path.join(ROOT, ap)):
            add(rep, cyc, "ERROR", "A6-changed-file-missing",
                f"changed_files cites {ap!r} but it is not in the tree; a "
                f"deleted artifact silently disables E0-E3", fp, loc(fp, ap))
    # A7: a schema-era record that claims a test result must ship the artifact
    # E0-E3 read. A6 only fires when the record happens to *cite* pytest.json;
    # a dir that never cites it skips E0-E3 entirely and still reports
    # test_suite.result="N passed" with nothing to corroborate it. Gated on the
    # record shape, not on is_modern: the post-midnight ids (002252, 003730,
    # 005237) are schema-era but sort below GEN2, and is_modern() would exempt
    # exactly the newest evidence. Every pre-schema record (110009 through
    # 175001) carries neither a cycle nor a test_suite and stays untouched, so
    # no history is rewritten.
    if era and not os.path.exists(os.path.join(dp, "pytest.json")):
        add(rep, cyc, "ERROR", "A7-pytest-json-missing",
            "record claims test_suite/cycle evidence but pytest.json is absent; "
            "E0-E3 cannot run, so the claimed pass count is unverifiable",
            fp, loc(fp, '"test_suite"'))
    # B. decision vs passed
    raw = str(d.get("decision") or "")
    m = re.match(r"\s*(passed|rejected)\b", raw, re.I)
    verdict = m.group(1).lower() if m else None
    # `passed: true` is itself a positive claim, so a schema-era record that
    # makes it must also carry a parseable decision. B1 used to fire only when
    # `decision` was present, so decision=null + passed=true asserted a pass
    # with no verdict for B3/B5 to bind to and the run ended PASS.
    claims_pass = d.get("passed") is True
    if era and (d.get("decision") is not None or claims_pass) and verdict is None:
        add(rep, cyc, "ERROR", "B1-verdict", f"decision={raw!r} unparseable", fp, loc(fp, '"decision"'))
    if "passed" in d:
        passed = d.get("passed")
        if not isinstance(passed, bool):
            add(rep, cyc, "ERROR", "B2-passed-type", f"passed={passed!r}", fp, loc(fp, '"passed"'))
        elif verdict and (verdict == "passed") != passed:
            add(rep, cyc, "ERROR", "B3-decision-vs-passed",
                f"decision={raw!r} but passed={passed}", fp, loc(fp, '"passed"'))
    if verdict == "passed" and num(d.get("perf_index")) and d["perf_index"] < BAR \
            and d.get("gate_invoked") is not False:
        add(rep, cyc, "ERROR", "B4-passed-below-bar",
            f"decision=passed but perf_index={d['perf_index']} < {BAR}", fp, loc(fp, '"perf_index"'))
    # B5: B4 only speaks about a perf_index that IS a number below the bar.
    # num() rejects null/str/list/dict/bool outright and every comparison
    # against NaN is False, so a row claiming to have passed while carrying no
    # usable number slipped through every check and the run ended PASS.
    if era and verdict == "passed" and d.get("gate_invoked") is not False:
        pi = d.get("perf_index")
        if not (num(pi) and math.isfinite(pi)):
            add(rep, cyc, "ERROR", "B5-perf-index-not-finite",
                f"decision=passed but perf_index={pi!r} is not a finite number",
                fp, loc(fp, '"perf_index"'))
    # C. prose perf_index / range vs recorded fields
    reason = str(d.get("reason") or "")
    q = loc(fp, '"reason"')
    cm = d.get("ceiling_measurements") if isinstance(d.get("ceiling_measurements"), dict) else {}
    rng = cm.get("perf_index_range")
    m = re.search(r"perf_index[^\n]{0,140}?=\s*(\d\.\d{3,4})\s*[-\u2013]\s*(\d\.\d{3,4})", reason)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        if isinstance(rng, list) and len(rng) == 2:
            if abs(lo - rng[0]) > 5e-4 or abs(hi - rng[1]) > 5e-4:
                add(rep, cyc, "ERROR", "C1-index-range",
                    f"prose perf_index={lo}-{hi} but field perf_index_range={rng}", fp, q)
        else:
            add(rep, cyc, "WARN", "C1-index-range-unbacked",
                f"prose quotes perf_index range {lo}-{hi} with no recorded range", fp, q)
    else:
        m = re.search(r"perf_index\s*(?:=|:|of)\s*(\d\.\d{3,4})\b", reason)
        pi = d.get("perf_index")
        if m and num(pi) and not (pi == 1.0 and d.get("gate_invoked") is not True) \
                and abs(float(m.group(1)) - pi) > 5e-4:
            add(rep, cyc, "ERROR", "C2-index-value",
                f"prose perf_index={m.group(1)} but field perf_index={pi}", fp, q)
    # D. prose dispatch counts vs structured counts
    dcp = cm.get("dispatch_count_per_layer") if isinstance(cm.get("dispatch_count_per_layer"), dict) else {}
    for pat, fld in ((r"(\d+)\s+fewer\s+dispatches?", "delta"), (r"(\d+)\s*/\s*step", "per_step")):
        for m in re.finditer(pat, reason, re.I):
            if num(dcp.get(fld)) and int(m.group(1)) != abs(dcp[fld]):
                add(rep, cyc, "ERROR", "D1-" + fld,
                    f"prose {m.group(0)!r} but field {fld}={dcp[fld]}", fp, q)
    # E. pytest count vs pytest.json
    pt, ptp, p = None, os.path.join(dp, "pytest.json"), {}
    if os.path.exists(ptp):
        try:
            with open(ptp, encoding="utf-8") as f:
                p = json.load(f)
        except (OSError, ValueError) as e:
            add(rep, cyc, "ERROR", "E0-pytest-json", str(e), ptp)
            p = {}
        pt = p.get("passed")
        if not isinstance(pt, int) or isinstance(pt, bool):
            # E1 is the other half of A7. A7 makes a schema-era record *ship*
            # pytest.json, but an empty {} / null / "671" / true payload parses
            # cleanly: E0 passes, E2 finds no summary to compare, E3 finds no
            # int to compare against, and the record's claimed "N passed" is
            # still uncorroborated -- so the required artifact can be present
            # and empty and the pass count is exactly as unverifiable as when
            # the file was erased. Gated on the same schema-era predicate as A7
            # rather than on `modern`: the post-midnight ids (002252, 003730,
            # 005237, 011824) sort below GEN2 and are precisely the records a
            # `modern` gate would exempt. The pre-schema records carry no
            # cycle/test_suite claim and keep the advisory WARN their legacy
            # "passed": true payloads need, so no history is rewritten.
            add(rep, cyc, "ERROR" if era else "WARN",
                "E1-pytest-int",
                f"pytest.passed={pt!r} is not an int", ptp, loc(ptp, '"passed"'))
            pt = None
        else:
            m = re.search(r"(\d+)\s+passed", str(p.get("summary") or ""))
            if m and int(m.group(1)) != pt:
                add(rep, cyc, "ERROR", "E2-pytest-summary",
                    f"pytest.passed={pt} but summary says {m.group(1)}", ptp, loc(ptp, '"summary"'))
    ts = d.get("test_suite") if isinstance(d.get("test_suite"), dict) else {}
    m = re.search(r"(\d+)\s+passed", str(ts.get("result") or ""))
    if m and pt is not None and int(m.group(1)) != pt:
        add(rep, cyc, "ERROR", "E3-test-count",
            f"test_suite.result says {m.group(1)} passed but pytest.json says {pt}", fp, loc(fp, '"result"'))
    # E4: E0-E3 read `passed` and the prose `summary` only; the `failed` and
    # `errors` counts that sit beside them were never read at all, in either the
    # shipped pytest.json or the record's own test_suite block (the shape the
    # five newest records already use: {"passed": N, "failed": 0, ...}). A
    # record that claims a green run could therefore carry counts that say
    # tests failed or could not be collected, and the run still ended PASS.
    # This binds the record's positive claim to the counts the record itself
    # ships, so it adjudicates no benchmark measurement and needs no bar: any
    # non-zero count contradicts the claim. Not era-gated, because a stated
    # contradiction is refused wherever it appears -- the same reason B4 is not
    # era-gated. No gate_invoked=False escape: the unit suite runs whether or
    # not a gate was burned.
    if verdict == "passed" or d.get("passed") is True:
        for label, src, where in (("pytest.json", p, ptp), ("test_suite", ts, fp)):
            for fld in ("failed", "errors"):
                n = src.get(fld) if isinstance(src, dict) else None
                if num(n) and n > 0:
                    add(rep, cyc, "ERROR", "E4-pytest-not-green",
                        f"record claims a pass but {label} {fld}={n}",
                        where, loc(where, f'"{fld}"'))
    # G. advisory: prose ratio list vs recorded ratio
    ratios = cm.get("ratios") if isinstance(cm.get("ratios"), dict) else {}
    for m in re.finditer(r"(decode_b[18])[^\n]{0,90}?ratios?\s+([\d.]+(?:/[\d.]+)*)", reason, re.I):
        field = ratios.get(m.group(1).lower())
        quoted = [float(x) for x in m.group(2).split("/")]
        if num(field) and not any(abs(x - field) < 5e-4 for x in quoted):
            add(rep, cyc, "WARN", "G1-ratio",
                f"prose {m.group(1)} ratios {quoted} omit recorded {field}", fp, q)
    return True
def ledger_root(paths):
    """The ``benchmarks/ledger`` directory that indexes the archive under `paths`.

    Found by ancestry rather than by this module's ROOT, so a copied tree is
    validated against its own ledger and a tmp tree in a test resolves its own
    rows. ``None`` means the paths name no archive at all (a bare tmp dir), which
    is not an error; an archive whose ledger dir is *gone* is caught by A10.
    """
    for p in paths:
        if not p:
            continue
        q = os.path.abspath(p)
        while True:
            if os.path.basename(q) == "benchmarks":
                return os.path.join(q, "ledger")
            parent = os.path.dirname(q)
            if parent == q:
                break
            q = parent
    return None


def check_ledger(rep, paths):
    """A10: the artifact a ledger row names must still be on disk.

    This validator never opened ``benchmarks/ledger/``.  Those rows are the
    archive's index -- ``record_ledger.py`` writes one per cycle and the
    dashboard, ``PERF_TREND.md``, the gate registry, every ``versions/vNNN``
    bundle and ``check_release_state.py`` are all rebuilt from them -- and 98 of
    them name their evidence in ``gate_artifact``, a path no reader resolved.
    Measured on 352165d: erasing the gate dir of 172002, the only accepted row
    that cites one, left "scanned 110 ... RESULT: PASS" exit 0 byte-identical,
    and erasing all 97 cited dirs only moved the scanned count 110 -> 15 and
    still ended PASS -- a deleted dir is simply never enumerated, and A9 only
    refuses a root that yields no dir at all.  A6 does not cover it either: A6
    resolves the gate *record*'s changed_files, and the accepting row is here.

    Severity is by where the citation points, because only one of the two cases
    is repairable.  An in-archive citation is a file the archive claims to own,
    and the ledger is append-only, so its absence cannot be history being tidy:
    that is fail-closed (ERROR), for A6/A7's reason.  A citation *outside* the
    archive is advisory (WARN): it is a dead pointer its row cannot be corrected
    for, the two rows that do it (124848, 130141, both /tmp paths already gone
    while the archive's own copy survives) stay immutable, and refusing them
    would wedge every release on evidence this validator can neither repair nor
    grandfather -- except on an accepted row, where the missing file is the
    chain's only evidence and the same loss is an ERROR.
    """
    root = ledger_root(paths)
    if root is None:
        return 0, 0, 0
    # Citations are repo-relative; resolve them against the archive this ledger
    # indexes, so a copy under /tmp is judged against itself.
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    try:
        names = sorted(os.listdir(root))
    except OSError as e:
        add(rep, "-", "ERROR", "A10-unscanned",
            f"the ledger {root!r} that indexes the archived evidence cannot be "
            f"read ({e}); an index nothing was read from cannot report PASS",
            root, "")
        return 0, 0, 0
    rows = declared = resolved = 0
    for name in names:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            # An unreadable row is ledger_integrity.py's verdict, raised before
            # any derived artifact is written.  It is not re-decided here.
            continue
        if not isinstance(row, dict):
            continue
        cyc = str(row.get("run_id") or name[:-5])
        rows += 1
        ga = row.get("gate_artifact")
        if not isinstance(ga, str) or not ga.strip():
            if str(row.get("decision") or "") == "accepted":
                add(rep, cyc, "WARN", "A10-artifact-undeclared",
                    "an accepted row names no gate_artifact, so the cycle it "
                    "multiplies the chain by has nothing citable; the legacy "
                    "v001-v007 rows are immutable, so this stays advisory",
                    fp, loc(fp, '"decision"'))
            continue
        declared += 1
        accepted = str(row.get("decision") or "") == "accepted"
        ap = artifact_root(ga)
        if ap is None:
            gone = not os.path.exists(os.path.abspath(ga))
            add(rep, cyc, "ERROR" if (accepted and gone) else "WARN",
                "A10-artifact-outside",
                f"gate_artifact={ga!r} is outside {ARTIFACT_ROOTS}; a path out "
                f"there is not part of the archive and does not survive /tmp "
                f"being cleared"
                + ("; it is gone, so this accepted row's only evidence is lost"
                   if accepted and gone else ""),
                fp, loc(fp, '"gate_artifact"'))
            continue
        resolved += 1
        if not os.path.exists(os.path.join(repo, ap)):
            add(rep, cyc, "ERROR", "A10-artifact-missing",
                f"gate_artifact cites {ap!r} but it is not in the tree; the "
                f"evidence this row is the index entry for has been erased and "
                f"no other check resolves the path", fp,
                loc(fp, '"gate_artifact"'))
    if not rows:
        add(rep, "-", "ERROR", "A10-unscanned",
            f"{root!r} holds no ledger row, so the index of the archived "
            f"evidence was erased or emptied; a scan of no index cannot report "
            f"PASS", root, "")
    return rows, declared, resolved


def _a11_samples(values):
    """The usable stored samples for one side, or None when they cannot be replayed.

    The gate keeps only finite positive samples (``run_gate.collect``), so a
    vector holding anything else is not the vector the index was computed from.
    Fewer than two samples cannot support a median or a bootstrap, so it is
    refused rather than given the benefit of the doubt.
    """
    if not isinstance(values, list) or len(values) < 2:
        return None
    out = [v for v in values if num(v) and math.isfinite(v) and v > 0]
    return out if len(out) == len(values) else None


def _a11_case_ratio(case, block):
    """One case's ratio from the stored vectors, in ``run_gate.case_ratio``'s direction."""
    if not isinstance(block, dict):
        return None
    base = block.get("baseline") if isinstance(block.get("baseline"), dict) else {}
    cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
    key = "ttft_values" if case == "prefill_512" else "primary_tok_s_values"
    bv, cv = _a11_samples(base.get(key)), _a11_samples(cand.get(key))
    if not bv or not cv:
        return None
    if case == "prefill_512":
        return statistics.median(bv) / statistics.median(cv)
    return statistics.median(cv) / statistics.median(bv)


def _a11_replay(metrics):
    """``(case ratios, perf_index)`` re-derived from a row's own samples, or None."""
    if not isinstance(metrics, dict):
        return None
    ratios = []
    for case in A11_CASES:
        ratio = _a11_case_ratio(case, metrics.get(case))
        if ratio is None:
            return None
        ratios.append(ratio)
    return ratios, (ratios[0] * ratios[1] * ratios[2]) ** (1.0 / 3.0)


def _a11_bootstrap(metrics, run_id):
    """Seeded 95% percentile CI of the same index, resampling each side's samples.

    Seeded from the run id so the report is byte-identical across runs. This is
    the pooled-median bootstrap, not the per-round geomean the standard prefers:
    7 of the 8 accepted rows store no per-round values, so the pooled vectors are
    the only dispersion the ledger preserves.
    """
    rnd = random.Random("a11:" + str(run_id))
    draws = []
    for _ in range(A11_BOOTSTRAP_DRAWS):
        ratios = []
        for case in A11_CASES:
            block = metrics[case]
            key = "ttft_values" if case == "prefill_512" else "primary_tok_s_values"
            base, cand = block["baseline"][key], block["candidate"][key]
            rb = [rnd.choice(base) for _ in base]
            rc = [rnd.choice(cand) for _ in cand]
            ratios.append(
                statistics.median(rb) / statistics.median(rc) if case == "prefill_512"
                else statistics.median(rc) / statistics.median(rb))
        draws.append((ratios[0] * ratios[1] * ratios[2]) ** (1.0 / 3.0))
    draws.sort()
    return (draws[int(0.025 * A11_BOOTSTRAP_DRAWS)],
            draws[int(0.975 * A11_BOOTSTRAP_DRAWS) - 1])


#: ``_a11_envelope``'s third outcome: the calibration file EXISTS but does
#: not yield an envelope. A distinct sentinel, never ``None``, because a
#: damaged guard must not be reported as "no envelope recorded".
A11_MALFORMED = object()


def _a11_envelope(repo):
    """The recorded A/A envelope max under `repo`, or one of two state sentinels.

    ``None`` means the calibration is ABSENT (a disclosed non-finding, WARN).
    ``A11_MALFORMED`` means it is PRESENT but damaged: unparseable/truncated
    JSON, a non-object top level, a non-dict ``envelope``, or no finite numeric
    ``max``. Collapsing the two into ``None`` was a fail-open hole -- one
    advisory WARN and the cycle still PASSed with exit 0 while the dispersion
    guard was unreadable.
    """
    path = os.path.join(repo, A11_ENVELOPE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        # Absence is the only benign state. open() raises ENOENT through a
        # dangling symlink too, but the directory entry exists there, so
        # that is damage (A11-envelope-malformed), not absence.
        return None if not os.path.lexists(path) else A11_MALFORMED
    except (OSError, ValueError):
        return A11_MALFORMED              # present, not readable as JSON
    if not isinstance(data, dict):
        return A11_MALFORMED              # a JSON array/scalar is no envelope
    envelope = data.get("envelope")
    if not isinstance(envelope, dict):
        return A11_MALFORMED              # `.get` here used to raise AttributeError
    value = envelope.get("max")
    # ``math.isfinite`` coerces to float, so a JSON integer too large for a
    # double raises OverflowError rather than answering "not finite".  Damage
    # must not escape as an exception here: this function's whole job is to
    # report damage, and an uncaught raise would abort the run unlabelled.
    try:
        usable = bool(num(value)) and math.isfinite(value) and value >= 1.0
    except (TypeError, OverflowError):
        usable = False
    # ``max`` is the LARGEST perf_index ever observed between two runs of the
    # same commit, so it is a noise ceiling and cannot be below 1.0: an A/A pair
    # that both came out slower every time is not an envelope, it is a broken
    # tree (or a damaged file). Without the ``>= 1.0`` half, max=-1.0 parsed as
    # a perfectly good number, so a corrupted calibration was accepted as the
    # dispersion reference instead of being reported as malformed -- and every
    # accepted row's A11 half then compared its CI against -1.0, i.e. against
    # nothing. Damage must land in A11_MALFORMED, not in the silent branch.
    # (Deliberately NOT applied to ``envelope["min"]``, which is legitimately
    # below 1.0: it is the slowest same-commit draw and the whole point of a
    # null is that it can be either side of parity.)
    if not usable:
        return A11_MALFORMED              # present but no usable max
    return float(value)


def _a11_enforced(row):
    """Whether the dispersion finding is an ERROR for this row.

    One switch, one comparison: ``created_at`` is an ISO-8601 timestamp that
    sorts correctly, while ``run_id`` is HHMMSS time-of-day and does not order
    across days. A row without ``created_at`` is never promoted (it stays WARN).
    """
    if A11_ENFORCE_FROM is None:
        return False
    created = row.get("created_at")
    return isinstance(created, str) and created >= A11_ENFORCE_FROM


def check_ledger_replay(rep, paths):
    """A11: an accepted row must reproduce its own perf_index from its own samples.

    ``perf_index`` is the release chain's multiplier, and for 7 of the 8 accepted
    rows the ledger's metrics are the only surviving evidence (their gate dirs
    are gone and no gate_artifact is named). Recomputing the index from each
    row's stored ``primary_tok_s_values`` / ``ttft_values`` with
    ``run_gate.case_ratio``'s directions (decode = candidate/base primary;
    prefill = base/candidate ttft) reproduces all 8 recorded values at 0.0e+00,
    so a mismatch is an exact ERROR -- no threshold, no switch, no opt-in. A row
    that cannot be replayed (no metrics, <2 usable samples, non-finite) is a
    WARN, never silently green.

    The second half is dispersion and is ADVISORY: a seeded bootstrap whose 95%
    CI does not clear the recorded A/A envelope max 1.0290213670611388 is a WARN
    for every existing row. The single constant ``A11_ENFORCE_FROM`` promotes
    exactly that finding to ERROR for accepted rows created at/after it, and
    nothing else; it is None today.

    Honest limit, and why this is advisory: the within-run bootstrap under-covers
    (it covers 1.0 in only 2 of the 4 archived A/A artifacts, and gate_aa3's CI
    contains 1.03). At the observed 8-samples/side spread a borderline row needs
    perf_index ~1.054 to clear the envelope, so a CI that clears it is necessary,
    not sufficient: a PASS here is a NON-FINDING, not a certificate.
    """
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return  # A10 already refuses an index that cannot be read
    envelope = _a11_envelope(repo)
    envelope_reported = False
    for name in names:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue  # ledger_integrity.py owns unreadable rows
        if not isinstance(row, dict) or str(row.get("decision") or "") != "accepted":
            continue
        cyc = str(row.get("run_id") or name[:-5])
        replay = _a11_replay(row.get("metrics"))
        recorded = row.get("perf_index")
        if replay is None or not num(recorded) or not math.isfinite(float(recorded)):
            add(rep, cyc, "WARN", "A11-unverifiable",
                "an accepted row multiplies the chain but cannot be replayed from "
                "its own stored samples (no metrics block, fewer than 2 usable "
                "primary_tok_s_values/ttft_values per side, or no finite "
                "perf_index); it is not silently green", fp, loc(fp, '"decision"'))
            continue
        ratios, derived = replay
        if not math.isclose(derived, float(recorded), rel_tol=1e-9, abs_tol=1e-12):
            add(rep, cyc, "ERROR", "A11-index-not-reproduced",
                f"perf_index {recorded!r} is not reproduced by this row's own "
                f"stored samples: replaying the medians of "
                f"primary_tok_s_values/ttft_values gives {derived!r} (decode_b1 "
                f"{ratios[0]:.6f}, decode_b8 {ratios[1]:.6f}, prefill_512 "
                f"{ratios[2]:.6f}); the chain multiplies the recorded value, so "
                f"this row is not auditable", fp, loc(fp, '"perf_index"'))
            continue
        if envelope is A11_MALFORMED:
            if not envelope_reported:
                add(rep, "-", "ERROR", "A11-envelope-malformed",
                    f"the A/A calibration {A11_ENVELOPE!r} exists under {repo!r} but "
                    f"is not a readable envelope (unparseable JSON, a non-object "
                    f"top level, a non-dict 'envelope', or no finite numeric "
                    f"'max'), so the dispersion cut cannot be evaluated and the "
                    f"guard itself is broken; a damaged envelope is not 'no "
                    f"envelope recorded'",
                    os.path.join(repo, A11_ENVELOPE), "")
                envelope_reported = True
            continue
        if envelope is None:
            if not envelope_reported:
                add(rep, "-", "WARN", "A11-envelope-missing",
                    f"the A/A calibration {A11_ENVELOPE!r} is missing or "
                    f"unreadable under {repo!r}, so the dispersion cut cannot be "
                    f"evaluated; the exact replay above is still enforced, and no "
                    f"row is certified by its absence",
                    os.path.join(repo, A11_ENVELOPE), "")
                envelope_reported = True
            continue
        lo, hi = _a11_bootstrap(row["metrics"], cyc)
        if lo <= envelope:
            enforced = _a11_enforced(row)
            add(rep, cyc, "ERROR" if enforced else "WARN", "A11-accepted-within-null",
                f"95% bootstrap CI [{lo:.4f}, {hi:.4f}] over this row's own "
                f"samples does not clear the recorded A/A envelope max "
                f"{envelope:.5f}; the 1.03 bar sits inside that envelope, and a "
                f"borderline row needs perf_index ~1.054 at 8 samples/side. "
                f"Advisory: the within-run bootstrap covers 1.0 in only 2 of the "
                f"4 archived A/A runs and gate_aa3's CI contains 1.03, so a PASS "
                f"is a NON-FINDING, not a certificate."
                + (f" Enforced from A11_ENFORCE_FROM={A11_ENFORCE_FROM!r} "
                   f"(created_at={row.get('created_at')!r}); re-measure with more "
                   f"rounds (dispersion falls as 1/sqrt(n)) to separate it."
                   if enforced else ""),
                fp, loc(fp, '"perf_index"'))


def _a12_view(row, art):
    """The labelled fields a row claims it copied from its artifact."""
    rv, av = {}, {}
    for k in A12_COPIED:
        if k in art or k in row:
            rv[k], av[k] = row.get(k), art.get(k)
    rv["perf_index"], av["perf_index"] = row.get("perf_index"), art.get("perf_index")
    model = row.get("model") if isinstance(row.get("model"), dict) else {}
    rv["model.path"], av["model.path"] = model.get("path"), art.get("model")
    rv["model.sha256"], av["model.sha256"] = model.get("sha256"), art.get("model_sha256")
    ra = row.get("accuracy") if isinstance(row.get("accuracy"), dict) else {}
    aa = art.get("accuracy") if isinstance(art.get("accuracy"), dict) else {}
    for k in ("passed", "exact", "total", "token_agreement"):
        rv["accuracy." + k], av["accuracy." + k] = ra.get(k), aa.get(k)
    rg = row.get("gates") if isinstance(row.get("gates"), dict) else {}
    rv["gate_passed"], av["gate_passed"] = rg.get("G3_performance"), art.get("passed")
    return rv, av


def _a12_walk(rv, av, path, out, tol):
    """Collect every leaf where the row departs from the artifact it cites."""
    rel, abs_ = tol
    if isinstance(av, dict):
        if not isinstance(rv, dict):
            out.append(f"{path}: row has {type(rv).__name__}, artifact has an object")
            return
        for k in sorted(set(av) - set(rv)):
            out.append(f"{path}.{k}: cited by the artifact, absent from the row")
        for k in sorted(set(rv) - set(av)):
            out.append(f"{path}.{k}: written by the row, absent from the artifact")
        for k in sorted(set(av) & set(rv)):
            _a12_walk(rv[k], av[k], f"{path}.{k}", out, tol)
        return
    if isinstance(av, list):
        if not isinstance(rv, list):
            out.append(f"{path}: row has {type(rv).__name__}, artifact has a list")
            return
        if len(rv) != len(av):
            out.append(f"{path}: row has {len(rv)} entries, artifact has {len(av)}")
            return
        for i, (x, y) in enumerate(zip(rv, av)):
            _a12_walk(x, y, f"{path}[{i}]", out, tol)
        return
    if num(av) and num(rv):
        if not math.isclose(float(rv), float(av), rel_tol=rel, abs_tol=abs_):
            out.append(f"{path}: row {rv!r} vs artifact {av!r}")
        return
    if rv != av or type(rv) is not type(av):
        out.append(f"{path}: row {rv!r} vs artifact {av!r}")


def check_ledger_bind(rep, paths, bind_counts=None):
    """A12: an accepted row's cited artifact must still say what the row says.

    A11 re-derives perf_index from the row's own vectors, so a forgery that edits
    a stored sample AND rewrites perf_index to match replays exactly and is green.
    The artifact the row itself cites is the one witness A11 never opens: A10 only
    asserts the path resolves, and a pre-schema cycle dir (172002 < 180002, no
    cycle/test_suite) is skipped by check_dir, so nothing compares the numbers.

    Disjoint from A10 by construction: this function runs only where A10 found a
    citation AND it resolves inside ARTIFACT_ROOTS, i.e. the exact complement of
    A10-artifact-undeclared (:385), A10-artifact-outside (:396) and
    A10-artifact-missing (:407). One row can never carry both findings.

    Severity is ERROR on an accepted row for the same reason A10-artifact-missing
    and A11-index-not-reproduced are: the artifact is present, so the archive is
    claiming two in-archive documents that contradict each other, and the row
    multiplies the release chain. An artifact that resolves but is not a
    comparison record (empty, wrong shape, unparseable) is reported rather than
    skipped, so replacing it with {} cannot downgrade the check to a pass.
    """
    bind_counts = bind_counts if bind_counts is not None else []
    bind_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return  # A10 already refuses an index that cannot be read
    for name in names:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue  # ledger_integrity.py owns unreadable rows
        if not isinstance(row, dict) or str(row.get("decision") or "") != "accepted":
            continue
        cyc = str(row.get("run_id") or name[:-5])
        ga = row.get("gate_artifact")
        if not isinstance(ga, str) or not ga.strip():
            continue  # A10-artifact-undeclared owns every row with no citation
        ap = artifact_root(ga)
        if ap is None:
            continue  # A10-artifact-outside owns out-of-archive citations
        apath = os.path.join(repo, ap)
        if not os.path.exists(apath):
            continue  # A10-artifact-missing owns an erased witness
        try:
            with open(apath, encoding="utf-8") as f:
                art = json.load(f)
        except (OSError, ValueError) as e:
            add(rep, cyc, "ERROR", "A12-artifact-unreadable",
                f"{ap!r} resolves but cannot be parsed ({e}); the witness this "
                f"accepted row cites is present and empty, so A11's self-replay "
                f"is once again the only evidence", apath, "")
            bind_counts[2] += 1
            continue
        if not isinstance(art, dict) or any(k not in art for k in A12_REQUIRED):
            add(rep, cyc, "ERROR", "A12-artifact-unreadable",
                f"{ap!r} resolves but is not a comparison record (not an object, "
                f"or missing one of {A12_REQUIRED}); an emptied artifact must not "
                f"silence the binding", apath, "")
            bind_counts[2] += 1
            continue
        bind_counts[0] += 1
        rv, av = _a12_view(row, art)
        out = []
        for k in sorted(av):
            _a12_walk(rv[k], av[k], k, out, A12_INDEX_TOL if k == "perf_index" else A12_TOL)
        if out:
            bind_counts[1] += 1
            add(rep, cyc, "ERROR", "A12-row-vs-artifact",
                f"this accepted row and the artifact it cites ({ap}) disagree on "
                f"{len(out)} field(s): " + "; ".join(out[:5])
                + (f"; +{len(out) - 5} more" if len(out) > 5 else ""),
                fp, loc(fp, '"gate_artifact"'))


def versions_root(paths):
    """The ``benchmarks/results/versions`` beside the ledger that indexes `paths`.

    Found by ancestry from the ledger (exactly like ``ledger_root``), never from
    this module's ROOT, so a copied tree is judged against its own bundles and a
    tmp tree in a test resolves its own versions/ directory.

    ``None`` means this tree has no frozen-version layer to re-read: a bare tmp
    gates root, or an archive whose versions/ directory is absent.  A13 is
    deliberately SILENT there rather than failing closed, because the bundle
    count and the run_id of every manifest are ``check_release_state.py``'s
    (:201 ``len(bundles) == accepted``, :209-222 ``a bundle whose run_id is not an
    accepted cycle`` and ``no manifest for accepted cycle``).  Re-emitting them
    here would report one defect under two ids and would also redden every
    synthetic test archive that builds no versions/ tree.
    """
    root = ledger_root(paths)
    if root is None:
        return None
    vroot = os.path.join(os.path.dirname(root), "results", "versions")
    return vroot if os.path.isdir(vroot) else None


def _a13_float(value):
    """The writer's own numeric coercion, transcribed from make_dashboard._num.

    ``float()`` rather than an ``isinstance`` test, because the writer accepts
    anything float() accepts and drops NaN; anything it would have dropped must
    not be invented here.
    """
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _a13_triple(case, kind, block):
    """One case's ``(baseline, candidate, ratio)`` as the writer flattened it.

    ``make_dashboard.load_cycles`` :191-201 is the only supported row-to-cycle
    map, and it is not the intuitive one: a ``tok_s`` case takes
    ``primary_tok_s`` (falling back to ``out_tok_s``) while prefill_512's copied
    value is ``ttft_p50_ms``, a latency, not a token rate.  The ratio comes from
    the recorded ``ratio_*`` key with the writer's own division fallback
    (:198-201), which never fires on today's archive (all 8 rows carry both
    keys) but must be replicated or a future row without the key would be
    reported as drift that the writer itself produced.
    """
    if not isinstance(block, dict):
        return None
    base = block.get("baseline") if isinstance(block.get("baseline"), dict) else {}
    cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
    if kind == "ttft":
        b = _a13_float(base.get("ttft_p50_ms"))
        c = _a13_float(cand.get("ttft_p50_ms"))
        r = _a13_float(block.get("ratio_ttft_base_over_candidate"))
        if r is None and b and c:
            r = b / c
        return b, c, r
    b = _a13_float(base.get("primary_tok_s")) or _a13_float(base.get("out_tok_s"))
    c = _a13_float(cand.get("primary_tok_s")) or _a13_float(cand.get("out_tok_s"))
    return b, c, _a13_float(block.get("ratio_tok_s"))


def _a13_short(sha):
    """``(sha or '')[:8] or '—'``: make_dashboard._short_sha, which the writer froze."""
    return (str(sha) if sha is not None else "")[:8] or "—"


def _a13_cv_max(row):
    """The CV ceiling the writer froze, re-derived from the row's own cases.

    ``version_snapshot`` stores ``round(max_cv * 100, 2)`` (``:422``), with the
    max taken over both sides of every gate case: ``primary_tok_s_cv`` for the
    two token-rate cases and ``ttft_cv`` for ``prefill_512``.  The manifest's
    other eight scalars are re-read by :func:`_a13_manifest_drift`; this one was
    not, so a rewritten ``cv_max`` had no witness anywhere in the archive.
    """
    metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    cv = None
    for case, kind in A13_BUNDLE_CASES:
        block = metrics.get(case)
        if not isinstance(block, dict):
            continue
        base = block.get("baseline") if isinstance(block.get("baseline"), dict) else {}
        cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
        key = "primary_tok_s_cv" if kind == "tok_s" else "ttft_cv"
        for side in (base, cand):
            value = _a13_float(side.get(key))
            if value is not None and (cv is None or value > cv):
                cv = value
    return None if cv is None else round(cv * 100, 2)


def _a13_baseline_ref(row):
    """``provenance.argv``'s ``--baseline-ref``, or ``None`` when the row did not record one."""
    provenance = row.get("provenance") if isinstance(row.get("provenance"), dict) else {}
    argv = provenance.get("argv")
    if not isinstance(argv, list):
        return None
    for index, item in enumerate(argv):
        text = str(item)
        if text == "--baseline-ref" and index + 1 < len(argv):
            return str(argv[index + 1])
        if text.startswith("--baseline-ref="):
            return text.split("=", 1)[1]
    return None


def _a13_gate(row):
    """``config.min_perf_index`` as the row recorded it, or ``None``.

    The manifest's ``gate`` is the bar the release claims to have cleared.  The
    writer stamps the row's own value when it has one and the module constant
    otherwise, so the checker can only re-read the recorded case; a legacy row
    without ``config`` is skipped rather than accused, because the constant was
    the writer's only input there.
    """
    config = row.get("config") if isinstance(row.get("config"), dict) else {}
    return _a13_float(config.get("min_perf_index"))


def _a13_contract(row):
    """The two ``manifest["contract"]`` keys the row itself records.

    ``version_snapshot._contract`` used to stamp a literal -- model
    ``Qwen3-0.6B``, fp32, cpu, 8 threads -- as the conditions every ratio in the
    bundle was produced under, and no checker read it.  The row records two of
    the four: ``provenance.argv``'s ``--model`` (copied as its basename) and
    ``config.threads``.  Those are re-derived here; ``dtype`` and ``device`` are
    recorded nowhere in the archive and are left to the writer.  A row that
    records neither (the seven v001-v007 bundles) yields nothing and is skipped
    rather than accused, because the literal was the writer's only input there.
    """
    out = {}
    provenance = row.get("provenance") if isinstance(row.get("provenance"), dict) else {}
    argv = provenance.get("argv")
    if isinstance(argv, list):
        for index, item in enumerate(argv):
            text = str(item)
            value = None
            if text == "--model" and index + 1 < len(argv):
                value = str(argv[index + 1])
            elif text.startswith("--model="):
                value = text.split("=", 1)[1]
            if value:
                name = os.path.basename(value.rstrip("/")) or os.path.basename(value)
                if name:
                    out["model"] = name
                    break
    config = row.get("config") if isinstance(row.get("config"), dict) else {}
    threads = _a13_float(config.get("threads"))
    if threads is not None:
        out["threads"] = int(threads)
    return out


def _a13_scalars(row, run_id):
    """The row-side values the manifest copied, as the writer built each one."""
    acc = row.get("accuracy") if isinstance(row.get("accuracy"), dict) else {}
    exact, total = _a13_float(acc.get("exact")), _a13_float(acc.get("total"))
    cand = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
    base = row.get("baseline") if isinstance(row.get("baseline"), dict) else {}
    return {
        "created_at": str(row.get("created_at") or ""),
        "decision": str(row.get("decision") or "unknown"),
        "perf_index": _a13_float(row.get("perf_index")),
        "proposal_id": str(row.get("proposal_id") or ""),
        "accuracy": (f"{int(exact)}/{int(total)}"
                     if exact is not None and total is not None else ""),
        "candidate_sha": _a13_short(cand.get("sha")),
        "baseline_sha": _a13_short(base.get("sha")),
        "ledger_entry": f"benchmarks/ledger/{run_id}.json",
    }


def _a13_case_block(manifest, case):
    """``manifest['cases'][case]`` when it is an object, else None."""
    cases = manifest.get("cases") if isinstance(manifest.get("cases"), dict) else {}
    block = cases.get(case)
    return block if isinstance(block, dict) else None


def _a13_manifest_drift(row, manifest, run_id):
    """Every manifest field that no longer matches the row it was copied from."""
    exp = _a13_scalars(row, run_id)
    out = []
    for key in ("created_at", "decision", "proposal_id"):
        if manifest.get(key) != exp[key]:
            out.append(f"{key}: bundle {manifest.get(key)!r} vs row {exp[key]!r}")
    pi_got = _a13_float(manifest.get("perf_index"))
    if pi_got is None or exp["perf_index"] is None:
        if manifest.get("perf_index") != row.get("perf_index"):
            out.append(f"perf_index: bundle {manifest.get('perf_index')!r} vs row "
                       f"{row.get('perf_index')!r}")
    elif not math.isclose(pi_got, exp["perf_index"], rel_tol=A13_TOL[0],
                          abs_tol=A13_TOL[1]):
        out.append(f"perf_index: bundle {pi_got!r} vs row {exp['perf_index']!r}")
    # The bundle's full commit, when it records one.  The 8-char prefix above
    # cannot distinguish two commits that share it, so the full value is compared
    # to the row directly and required to agree with the prefix beside it.  The
    # eleven v001-v011 bundles predate the key and are skipped, not accused.
    for key, prefix_key, block_key in (
        ("candidate_sha_full", "candidate_sha", "candidate"),
        ("baseline_sha_full", "baseline_sha", "baseline"),
    ):
        full = str(manifest.get(key) or "").strip()
        if not full:
            continue
        prefix = str(manifest.get(prefix_key) or "")
        if not full.startswith(prefix):
            out.append(f"{key}: bundle {full!r} does not start with its own "
                       f"{prefix_key} {prefix!r}")
        block = row.get(block_key) if isinstance(row.get(block_key), dict) else {}
        row_full = str(block.get("sha") or "").strip()
        if row_full != full:
            out.append(f"{key}: bundle {full!r} vs row {row_full!r}")
    if manifest.get("accuracy") != exp["accuracy"]:
        out.append(f"accuracy: bundle {manifest.get('accuracy')!r} vs row "
                   f"{exp['accuracy']!r}")
    # Which baseline the ratios compare against: a literal in the writer, a
    # recorded flag in the row's argv.  Compared only where the row recorded it.
    ref_want = _a13_baseline_ref(row)
    if ref_want is not None and manifest.get("baseline_ref") != ref_want:
        out.append(f"baseline_ref: bundle {manifest.get('baseline_ref')!r} vs row {ref_want!r}")
    # The bar the release claims to have cleared: re-read from the row when the
    # row recorded one, so a bundle cannot quietly claim a looser threshold.
    gate_want = _a13_gate(row)
    if gate_want is not None and _a13_float(manifest.get("gate")) != gate_want:
        out.append(f"gate: bundle {manifest.get('gate')!r} vs row {gate_want!r}")
    # ``reason``: the bundle states why the release was cut, cut to 600 chars by
    # a bare slice with nothing to mark the cut -- so a reader could not tell a
    # whole reason from half of one, and the ledger keeps the whole string.  What
    # is checkable without rewriting an archived bundle is that the frozen text
    # is a prefix of the row's (a rewrite that is not a prefix is drift, in every
    # era), and -- where the key exists -- that the recorded length and the
    # truncation flag agree with the row.  v001-v011 predate the keys.
    row_reason = str(row.get("reason") or "")
    frozen_reason = manifest.get("reason")
    frozen_reason = frozen_reason if isinstance(frozen_reason, str) else ""
    if not row_reason.startswith(frozen_reason):
        out.append(f"reason: bundle {frozen_reason!r} is not a prefix of row "
                   f"{row_reason!r}")
    if "reason_chars" in manifest:
        chars = manifest.get("reason_chars")
        if chars != len(row_reason):
            out.append(f"reason_chars: bundle {chars!r} vs row {len(row_reason)!r}")
    if "reason_truncated" in manifest:
        cut = frozen_reason != row_reason
        if manifest.get("reason_truncated") is not cut:
            out.append(f"reason_truncated: bundle {manifest.get('reason_truncated')!r} "
                       f"vs row {cut!r}")
    # ``cv_max`` is the ninth copied scalar and the only one this function did
    # not re-read: the bundle is the sole witness of the dispersion the gate was
    # judged on, so a rewritten ceiling left every verdict untouched.  The
    # writer rounds to 2dp of a percentage, hence the half-ulp tolerance.
    cv_got = _a13_float(manifest.get("cv_max"))
    cv_want = _a13_cv_max(row)
    if (cv_got is None) != (cv_want is None):
        out.append(f"cv_max: bundle {manifest.get('cv_max')!r} vs row {cv_want!r}")
    elif cv_got is not None and abs(cv_got - cv_want) > A13_CV_TOL:
        out.append(f"cv_max: bundle {cv_got!r} vs row {cv_want!r} "
                   f"(2dp half-ulp is {A13_CV_TOL:g})")
    # What the bundle says it measured.  ``contract`` is the conditions under
    # which every ratio in the bundle was produced; the row's argv names the
    # checkpoint and ``config.threads`` the thread count, so those two are
    # re-read rather than taken on the writer's word.  dtype/device are recorded
    # nowhere and stay unchecked.
    contract = manifest.get("contract")
    contract = contract if isinstance(contract, dict) else {}
    for key, want in _a13_contract(row).items():
        got = contract.get(key)
        if key == "threads":
            if _a13_float(got) != float(want):
                out.append(f"contract.threads: bundle {got!r} vs row {want!r}")
        elif got != want:
            out.append(f"contract.{key}: bundle {got!r} vs row {want!r}")
    for key in ("candidate_sha", "baseline_sha"):
        if manifest.get(key) != exp[key]:
            out.append(f"{key}: bundle {manifest.get(key)!r} vs row {exp[key]!r}")
    # ``agent``: "'' or equal".  version_snapshot.py:384 reads cycle.get("agent"),
    # and load_cycles (:211-237) never sets that key, so all 8 real manifests
    # carry "" while the rows carry agent1/lead.  Literal equality would report
    # the writer's own cosiness as 8/8 drift; "" oracle-of-the-writer is accepted
    # and any other value must still equal the row's.
    agent_got = manifest.get("agent")
    if agent_got != "" and agent_got != str(row.get("agent") or ""):
        out.append(f"agent: bundle {agent_got!r} vs row {str(row.get('agent') or '')!r}")
    entry = manifest.get("ledger_entry")
    if not isinstance(entry, str) or not entry.replace("\\", "/").endswith(exp["ledger_entry"]):
        out.append(f"ledger_entry: bundle {entry!r} does not name {exp['ledger_entry']!r}")
    metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    for case, kind in A13_BUNDLE_CASES:
        triple = _a13_triple(case, kind, metrics.get(case))
        if triple is None or any(v is None for v in triple):
            # A11-unverifiable already speaks about a row that cannot be
            # flattened; turning that advisory into an A13 error would be
            # relabelling another check's finding, not reading a witness.
            continue
        block = _a13_case_block(manifest, case)
        if block is None:
            out.append(f"cases.{case}: written by the row, absent from the bundle")
            continue
        for field, want in zip(("baseline", "candidate", "ratio"), triple):
            had = _a13_float(block.get(field))
            if had is None or not math.isclose(had, want, rel_tol=A13_TOL[0],
                                               abs_tol=A13_TOL[1]):
                out.append(f"cases.{case}.{field}: bundle {block.get(field)!r} "
                           f"vs row {want!r}")
    return out


def _a13_csv_drift(manifest, csv_rows):
    """Every metrics.csv cell that disagrees with the manifest beside it.

    The two documents are CROSS-checked, not each compared to itself: the CSV is
    bound to the manifest's copied value at the writer's own 4dp resolution, so
    moving either one alone is visible while an untouched pair is exact.
    """
    by_case = {r.get("case"): r for r in csv_rows if isinstance(r, dict)}
    out = []
    for case, _kind in A13_BUNDLE_CASES:
        rec = by_case.get(case)
        if rec is None:
            out.append(f"{case}: present in the manifest, absent from metrics.csv")
            continue
        block = _a13_case_block(manifest, case) or {}
        for col in A13_CSV_COLS:
            field = "ratio" if col == "ratio_vs_baseline" else col
            want = _a13_float(block.get(field))
            had = _a13_float(rec.get(col))
            if want is None or had is None:
                out.append(f"{case}.{col}: csv {rec.get(col)!r} vs manifest "
                           f"{block.get(field)!r}")
            elif abs(had - want) > A13_CSV_TOL:
                out.append(f"{case}.{col}: csv {had!r} vs manifest {want!r} "
                           f"(4dp half-ulp is {A13_CSV_TOL:g})")
    return out


def _a13_trend_drift(manifest, trend):
    """Why the bundle's trend payload disagrees with the manifest beside it.

    ``trend.json`` is the version's point on the global curve: it restates this
    cycle's ``perf_index``, the ``cumulative`` chain, the ``gate`` bar and the
    run's own entry as the last point.  It sits in the same immutable directory
    as the manifest, it is what the trend chart renders, and nothing compared the
    two -- the inventory arm only proves the file is present.  A bundle could
    carry a trend payload naming another bar or another multiplier and every arm
    stayed green.

    Returns [] for a bundle whose payload matches; a non-object or a payload
    without ``points`` is the reader's problem, not a drift, so those come back
    as a single explicit message instead of a silent pass.
    """
    if not isinstance(trend, dict):
        return [f"trend.json is {type(trend).__name__}, not an object"]
    out = []
    for key, manifest_key in (("this_version_perf_index", "perf_index"),
                              ("cumulative", "cumulative"), ("gate", "gate")):
        want = manifest.get(manifest_key)
        got = trend.get(key)
        if not _a13_close(got, want):
            out.append(f"trend.json {key} {got!r} != manifest {want!r}")
    points = trend.get("points")
    if not isinstance(points, list) or not points:
        return out + ["trend.json carries no points, so it places the version "
                      "nowhere on the curve it claims to draw"]
    last = points[-1] if isinstance(points[-1], dict) else {}
    for key, manifest_key in (("run_id", "run_id"), ("decision", "decision"),
                              ("n", "cycle")):
        if key in last and last.get(key) != manifest.get(manifest_key):
            out.append(f"trend.json last point {key} {last.get(key)!r} != manifest "
                       f"{manifest_key} {manifest.get(manifest_key)!r}")
    for key in ("perf_index", "cumulative"):
        if key in last and not _a13_close(last.get(key), manifest.get(key)):
            out.append(f"trend.json last point {key} {last.get(key)!r} != manifest "
                       f"{key} {manifest.get(key)!r}")
    return out


#: The three case rows the README restates, in the labels and units the writer
#: prints for them (version_snapshot.py's README template, not the CSV header).
A13_README_ROWS = (("decode_b1", "B1 decode", "tok/s"),
                   ("decode_b8", "B8 decode", "tok/s"),
                   ("prefill_512", "prefill 512 TTFT", "ms"))


def _a13_printed(text, want, what):
    """One README number against the value the manifest froze.

    The prose prints fewer digits than the manifest holds -- ``1.0995``, ``2.837``,
    ``7.58`` -- so a literal comparison would accuse every bundle.  The witness is
    the *printed* value: it must land within half a unit of the last digit it shows
    (the writer rounds, so that half-ulp is the whole interval the text can name).
    A number in the wrong place, from another version or another bar, misses by
    orders of magnitude more than that.
    """
    if not isinstance(text, str) or not text.strip():
        return f"{what}: README prints nothing"
    try:
        got = float(text)
    except ValueError:
        return f"{what}: README prints {text!r}, which is not a number"
    frac = text.split(".", 1)[1] if "." in text else ""
    tol = 0.5 * (10.0 ** -len(frac)) + 1e-12
    if want is None:
        return f"{what}: the manifest does not freeze a value this line restates"
    if not math.isclose(got, float(want), rel_tol=0.0, abs_tol=tol):
        return (f"{what}: README prints {text}, manifest holds {want!r}; half a "
                f"unit of the last printed digit is {tol:g}")
    return None


def _a13_readme_drift(manifest, text):
    """Why the bundle's README disagrees with the manifest beside it.

    ``README.md`` is the human-readable face of a frozen bundle: it names the
    version and the cycle, restates ``perf_index``, the gate bar and the
    cumulative chain, states the accuracy and the worst CV, and reprints the three
    case triples.  The inventory arm added in 184006 proved only that the file was
    present.  A README prepared for another release -- the numbers of the previous
    version, or of a rejected draw pasted into an accepted one -- shipped with no
    reader and no verdict.

    Returns [] for a README that agrees; a missing line is reported rather than
    skipped, because a prose file that dropped its own summary is exactly the
    state the arm must not pass in silence.
    """
    if not isinstance(text, str) or not text.strip():
        return ["README.md is empty, so it restates nothing"]
    out = []
    head = re.search(r"^# mini-vllm (v\d{3,}) · run `([^`]+)`", text, re.M)
    if head is None:
        out.append("README.md carries no 'vNNN · run `<id>`' heading, so it names "
                   "no version and no cycle")
    else:
        if head.group(1) != str(manifest.get("version")):
            out.append(f"heading version {head.group(1)!r} != manifest "
                       f"version {manifest.get('version')!r}")
        if head.group(2) != str(manifest.get("run_id")):
            out.append(f"heading run {head.group(2)!r} != manifest run_id "
                       f"{manifest.get('run_id')!r}")
    pi = re.search(r"perf_index：\*\*([0-9.]+)×\*\*（门禁 ≥ ([0-9.]+)", text)
    if pi is None:
        out.append("README.md states no 'perf_index：**X×**（门禁 ≥ Y' line")
    else:
        for problem in (_a13_printed(pi.group(1), _a13_float(manifest.get("perf_index")),
                                     "perf_index"),
                        _a13_printed(pi.group(2), _a13_float(manifest.get("gate")),
                                     "gate")):
            if problem:
                out.append(problem)
    cum = re.search(r"累计[^：\n]*：\*\*([0-9.]+)×\*\*", text)
    if cum is None:
        out.append("README.md states no '累计…：**X×**' line")
    else:
        problem = _a13_printed(cum.group(1), _a13_float(manifest.get("cumulative")),
                               "cumulative")
        if problem:
            out.append(problem)
    acc = re.search(r"精度：([0-9]+/[0-9]+)", text)
    if acc is None:
        out.append("README.md states no '精度：n/m' line")
    elif acc.group(1) != str(manifest.get("accuracy")):
        out.append(f"accuracy: README {acc.group(1)!r} != manifest "
                   f"{manifest.get('accuracy')!r}")
    cv = re.search(r"CV_max：([0-9.]+)%", text)
    if cv is None:
        out.append("README.md states no 'CV_max：X%' line")
    else:
        problem = _a13_printed(cv.group(1), _a13_float(manifest.get("cv_max")),
                               "cv_max")
        if problem:
            out.append(problem)
    for case, label, unit in A13_README_ROWS:
        row = re.search(r"^\| " + re.escape(label)
                        + r" \| ([0-9.]+) (\S+) \| ([0-9.]+) (\S+) \| ×([0-9.]+) \|",
                        text, re.M)
        block = _a13_case_block(manifest, case) or {}
        if row is None:
            out.append(f"{case}: no '| {label} | … |' row in README.md")
            continue
        for printed, field, what in ((row.group(1), "baseline", "baseline"),
                                    (row.group(3), "candidate", "candidate"),
                                    (row.group(5), "ratio", "ratio")):
            problem = _a13_printed(printed, _a13_float(block.get(field)),
                                   f"{case}.{what}")
            if problem:
                out.append(problem)
        for got, want, what in ((row.group(2), unit, "baseline unit"),
                                (row.group(4), unit, "candidate unit")):
            if got != want:
                out.append(f"{case}.{what}: README {got!r} != {want!r}")
    return out


def _a13_dashboard_drift(manifest, text):
    """Why the bundle's rendered dashboard disagrees with the manifest beside it.

    ``dashboard.html`` is the bundle's snapshot of the whole board frozen at its
    own release, and it is the last artifact 184006 only proved present.  Its
    header badge and its version card are the two places the page states this
    version's identity -- ``run · ×perf_index · 截至第 N 轮`` and
    ``vNNN / <sha> / run · ×perf_index / 累计 X×`` -- and both are rendered from
    values the manifest also froze.  A board rendered for another release, or a
    card whose multiplier was written by hand, shipped with no reader.

    Numbers are compared at the precision the page prints them (the badge shows
    four decimals, the card three), and the short sha as a prefix of the frozen
    candidate commit, because a card may print fewer characters than the
    manifest stores.
    """
    if not isinstance(text, str) or not text.strip():
        return ["dashboard.html is empty, so it renders nothing"]
    out = []
    badge = re.search(r'<span class="badge">([^<·]+?) · ×([0-9.]+) · 截至第 '
                      r'(\d+) 轮</span>', text)
    if badge is None:
        out.append("dashboard.html carries no 'run · ×perf_index · 截至第 N 轮' badge")
    else:
        if badge.group(1) != str(manifest.get("run_id")):
            out.append(f"badge run {badge.group(1)!r} != manifest run_id "
                       f"{manifest.get('run_id')!r}")
        problem = _a13_printed(badge.group(2), _a13_float(manifest.get("perf_index")),
                               "badge perf_index")
        if problem:
            out.append(problem)
        want_cycle = manifest.get("cycle")
        if isinstance(want_cycle, int) and badge.group(3) != str(want_cycle):
            out.append(f"badge cycle {badge.group(3)!r} != manifest cycle "
                       f"{want_cycle!r}")
    ver = str(manifest.get("version"))
    card = re.search(r'<span class="vtag">' + re.escape(ver)
                     + r'</span><span class="vsha">([0-9a-f]+)</span></header>'
                       r'<h3>([^<·]+?) · ×([0-9.]+)</h3><p class="vsub">[^<]*?'
                       r'累计 ([0-9.]+)×</p>', text)
    if card is None:
        out.append(f"dashboard.html renders no vcard for {ver}, so the version it "
                   f"snapshots appears nowhere on the board")
    else:
        sha = str(manifest.get("candidate_sha") or "")
        printed = card.group(1)
        if sha and not (sha.startswith(printed) or printed.startswith(sha)):
            out.append(f"vcard sha {printed!r} is not the manifest's candidate "
                       f"{sha!r}")
        if card.group(2) != str(manifest.get("run_id")):
            out.append(f"vcard run {card.group(2)!r} != manifest run_id "
                       f"{manifest.get('run_id')!r}")
        for printed_value, field, what in ((card.group(3), "perf_index", "vcard perf_index"),
                                           (card.group(4), "cumulative", "vcard cumulative")):
            problem = _a13_printed(printed_value, _a13_float(manifest.get(field)), what)
            if problem:
                out.append(problem)
    return out


def _a13_close(got, want):
    """Numeric agreement at the precision the writer stored, else literal equality."""
    a, b = _a13_float(got), _a13_float(want)
    if a is None or b is None:
        return got == want
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _a13_bundle_files(manifest, dpath):
    """Why the bundle's declared contents are not its contents (A13 layout).

    ``manifest["files"]`` is the bundle's own inventory, written from
    ``version_snapshot.BUNDLE_FILES``.  No arm compared it with the directory,
    so a bundle could ship without README.md, trend.json or dashboard.html --
    the three files A13 never opens -- or declare a name that is not there,
    and every check stayed green because only manifest.json, ledger.jsonl and
    metrics.csv have readers.  The declaration is compared as a SET (the writer
    emits its own order), and the directory must hold exactly those six names.
    """
    declared = manifest.get("files")
    if not isinstance(declared, list) or not declared:
        return [f"manifest['files'] is {declared!r}, not a non-empty list of the "
                f"six bundle artifacts"]
    out = []
    want = set(A13_BUNDLE_FILES)
    have = {str(x) for x in declared}
    if have != want:
        missing = sorted(want - have)
        extra = sorted(have - want)
        if missing:
            out.append(f"manifest['files'] omits {missing}")
        if extra:
            out.append(f"manifest['files'] declares {extra}, which is not a "
                       f"bundle artifact")
    try:
        on_disk = {x for x in os.listdir(dpath) if not x.startswith(".")}
    except OSError as exc:
        return out + [f"the bundle directory cannot be listed ({exc})"]
    gone = sorted(set(A13_UNOWNED_FILES) & (want - on_disk))
    if gone:
        out.append(f"the bundle directory is missing {gone}")
    undeclared = sorted(on_disk - want)
    if undeclared:
        out.append(f"the bundle directory holds {undeclared}, which no bundle "
                   f"artifact names")
    return out


def check_ledger_bundles(rep, paths, bundle_counts=None):
    """A13: an accepted row must still be what its frozen bundle says it was.

    A12 binds a row to the artifact the row *cites*, and only 172002 cites one
    that survives.  The other 7 accepted rows were frozen into
    ``benchmarks/results/versions/vNNN/`` by the publish chain itself, and that
    bundle is the only in-archive witness they have: ``ledger.jsonl`` is a byte
    copy of the row (:423) and ``manifest.json`` carries nine copied scalars plus
    the three case triples (:370-399).  No checker re-reads either document, so a
    one-byte edit to any ``vNNN/ledger.jsonl``, or a rewritten manifest
    ``perf_index``, leaves every existing verdict untouched -- and because the
    ledger and the version slots are both append-only
    (``record_ledger.py:66-68``, ``version_snapshot.py:403-406``), such an edit can
    never be repaired, only multiplied into every later cumulative reading.

    Disjoint from A10/A11/A12 by document: this function opens only
    ``versions/vNNN/{manifest.json,ledger.jsonl,metrics.csv}``, none of which the
    other three touch, and it skips every case the other checks own (a missing
    bundle slot, a bundle run_id outside the accepted set, cumulative) because
    ``check_release_state.py`` re-derives those (:201, :209-222).

    Severity is ERROR on an accepted row for A10-artifact-missing's reason: the
    witness is present and contradicts the row it froze, and the row multiplies
    the release chain.  Fail-closed direction: an emptied, truncated or
    wrong-type witness is an ERROR, never a skip, because deleting a bundle's
    contents is exactly how a forger would silence the comparison.

    COVERAGE LIMIT, stated rather than implied: A13 buys COHERENCE between two
    in-archive documents, never provenance. A row and its frozen copy rewritten
    together pass (for 172002 a third document, its gate artifact, is A12's
    defence). Nothing hashes a bundle payload, so a re-published tamper that
    regenerates the bundle is invisible, the model sha256 is not a manifest field
    (it is caught only through the byte arm), and the three payload files A13
    does not compare (trend.json, README.md, dashboard.html) plus index.json are
    derived/freshness artifacts. It reaches only the accepted rows that exist.
    """
    bundle_counts = bundle_counts if bundle_counts is not None else []
    bundle_counts[:] = [0, 0, 0, 0]
    vroot = versions_root(paths)
    if vroot is None:
        return
    # Index every bundle by the run_id its manifest names.  A manifest that
    # cannot be read cannot be joined to a row, so it is reported under its own
    # directory name instead: an unreadable witness is never a skip.
    by_run = {}
    mislabelled = set()
    try:
        names = sorted(os.listdir(vroot))
    except OSError as e:
        add(rep, "-", "ERROR", "A13-unscanned",
            f"the frozen-version root {vroot!r} cannot be read ({e}); the bundles "
            f"that witness accepted rows must not vanish from the report",
            vroot, "")
        return
    for name in names:
        dpath = os.path.join(vroot, name)
        if not (A13_VERSION_RE.match(name) and os.path.isdir(dpath)):
            continue
        mpath = os.path.join(dpath, "manifest.json")
        try:
            with open(mpath, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError) as e:
            add(rep, name, "ERROR", "A13-bundle-unreadable",
                f"{name}/manifest.json cannot be read as JSON ({e}); the frozen "
                f"copy of an accepted row is present-but-empty, and an unreadable "
                f"witness must not become a pass", mpath, "")
            bundle_counts[2] += 1
            continue
        if not isinstance(manifest, dict) or not manifest:
            add(rep, name, "ERROR", "A13-bundle-unreadable",
                f"{name}/manifest.json is not a non-empty JSON object "
                f"({type(manifest).__name__}); emptying the manifest must not "
                f"silence the binding", mpath, "")
            bundle_counts[2] += 1
            continue
        if manifest.get("version") != name:
            mislabelled.add(name)
            add(rep, name, "ERROR", "A13-bundle-layout",
                f"{name}/manifest.json says version {manifest.get('version')!r} "
                f"but the bundle directory is {name!r}; a slot renamed or a bundle "
                f"copied over another does not claim the version it holds",
                mpath, loc(mpath, '"version"'))
        rid = manifest.get("run_id")
        if isinstance(rid, str) and rid.strip():
            by_run.setdefault(rid, []).append((name, dpath, manifest))
    root = ledger_root(paths)
    if root is None:
        return  # A10-unscanned already refuses an index that cannot be read
    try:
        rows = sorted(os.listdir(root))
    except OSError:
        return  # A10-unscanned speaks for an index that cannot be listed
    for name in rows:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue  # ledger_integrity.py owns unreadable rows
        if not isinstance(row, dict) or str(row.get("decision") or "") != "accepted":
            continue
        cyc = str(row.get("run_id") or name[:-5])
        hits = by_run.get(cyc)
        if not hits:
            # check_release_state.py:201/:222 owns a missing slot, a wrong run_id
            # and the cumulative chain. A13 counts the skip and says nothing.
            bundle_counts[3] += 1
            continue
        try:
            with open(fp, "rb") as f:
                row_bytes = f.read()
        except OSError:
            row_bytes = None
        for bname, dpath, manifest in hits:
            bundle_counts[0] += 1
            drift = False
            # (1) the byte arm: ledger.jsonl is the row, copied, not re-serialized.
            lpath = os.path.join(dpath, "ledger.jsonl")
            try:
                with open(lpath, "rb") as f:
                    frozen = f.read()
            except OSError as e:
                add(rep, cyc, "ERROR", "A13-bundle-unreadable",
                    f"{cyc}: {bname}/ledger.jsonl cannot be read ({e}); the byte "
                    f"copy of the row is the one arm no other check makes, so its "
                    f"absence is an ERROR and not a skip", lpath, "")
                bundle_counts[2] += 1
                frozen = None
            if frozen is not None:
                if not frozen.strip():
                    add(rep, cyc, "ERROR", "A13-bundle-unreadable",
                        f"{cyc}: {bname}/ledger.jsonl is empty (0 byte(s)); a frozen "
                        f"copy that was emptied would silence the byte comparison, "
                        f"so it cannot pass", lpath, "")
                    bundle_counts[2] += 1
                else:
                    try:
                        parsed = json.loads(frozen)
                    except ValueError as e:
                        add(rep, cyc, "ERROR", "A13-bundle-unreadable",
                            f"{cyc}: {bname}/ledger.jsonl does not parse as one JSON "
                            f"object ({e}); the row's frozen copy is no longer the "
                            f"row", lpath, "")
                        bundle_counts[2] += 1
                    else:
                        if not isinstance(parsed, dict):
                            add(rep, cyc, "ERROR", "A13-bundle-unreadable",
                                f"{cyc}: {bname}/ledger.jsonl holds a "
                                f"{type(parsed).__name__}, not a ledger row object",
                                lpath, "")
                            bundle_counts[2] += 1
                        elif row_bytes is not None and frozen != row_bytes:
                            add(rep, cyc, "ERROR", "A13-ledger-bytes",
                                f"{cyc}: {bname}/ledger.jsonl is not a byte-for-byte "
                                f"copy of benchmarks/ledger/{cyc}.json "
                                f"({len(frozen)} vs {len(row_bytes)} byte(s)); "
                                f"version_snapshot.py:423 copies the row with "
                                f"shutil.copyfile, so any difference is a rewrite "
                                f"and not a re-serialization", lpath, "")
                            drift = True
            # (2b) the inventory arm: the manifest's own file list against the
            # directory.  This runs before the payload arm so a bundle that is
            # missing README.md is named as an incomplete bundle rather than as a
            # metrics.csv problem it may not have.
            for problem in _a13_bundle_files(manifest, dpath):
                add(rep, cyc, "ERROR", "A13-bundle-incomplete",
                    f"{cyc}: {bname} is not the bundle its manifest declares: "
                    f"{problem}", os.path.join(dpath, "manifest.json"), "")
                drift = True
            # (2) the manifest arm: nine copied scalars plus the case triples.
            out = _a13_manifest_drift(row, manifest, cyc)
            if out:
                add(rep, cyc, "ERROR", "A13-bundle-drift",
                    f"{cyc}: this accepted row and the frozen bundle that copied it "
                    f"({bname}) disagree on {len(out)} field(s): "
                    + "; ".join(out[:5])
                    + (f"; +{len(out) - 5} more" if len(out) > 5 else ""),
                    fp, loc(fp, '"perf_index"') or loc(fp, '"decision"'))
                drift = True
            # (3) the payload arm: metrics.csv against the manifest beside it.
            cpath = os.path.join(dpath, "metrics.csv")
            try:
                with open(cpath, newline="", encoding="utf-8") as f:
                    csv_rows = list(csv.DictReader(f))
            except OSError as e:
                add(rep, cyc, "ERROR", "A13-payload-drift",
                    f"{cyc}: {bname}/metrics.csv cannot be read ({e}); the bundle "
                    f"declares it in manifest['files']", cpath, "")
                drift = True
                csv_rows = None
            if csv_rows is not None:
                if not csv_rows:
                    add(rep, cyc, "ERROR", "A13-payload-drift",
                        f"{cyc}: {bname}/metrics.csv holds no data row (header only); "
                        f"an emptied payload must not pass while the manifest still "
                        f"declares the file", cpath, "")
                    drift = True
                else:
                    cells = _a13_csv_drift(manifest, csv_rows)
                    if cells:
                        add(rep, cyc, "ERROR", "A13-csv-drift",
                            f"{cyc}: {bname}/metrics.csv disagrees with the manifest "
                            f"beside it on {len(cells)} cell(s): "
                            + "; ".join(cells[:5])
                            + (f"; +{len(cells) - 5} more" if len(cells) > 5 else ""),
                            cpath, "")
                        drift = True
            # (2c/2d) the copy arms: trend.json and README.md are judged
            # against the *manifest*, and only when the manifest itself still
            # agrees with the row it was copied from.  A manifest that already
            # drifted makes every document beside it stale by construction, and
            # reporting that fan-out would be three ids for one defect -- the
            # bundle arm below owns it, and the layout arm owns a manifest whose
            # own version is not the directory it sits in.
            if not drift and bname not in mislabelled:
                # (2c) the curve arm: trend.json against the manifest it sits beside.
                tpath = os.path.join(dpath, "trend.json")
                try:
                    with open(tpath, encoding="utf-8") as f:
                        trend_payload = json.load(f, object_pairs_hook=_no_duplicate_keys)
                except (OSError, ValueError) as e:
                    add(rep, cyc, "ERROR", "A13-trend-unreadable",
                        f"{cyc}: {bname}/trend.json cannot be read ({e}); it is the "
                        f"version's place on the curve and the inventory arm only "
                        f"proves it is present", tpath, "")
                    drift = True
                    trend_payload = None
                if trend_payload is not None:
                    tdrift = _a13_trend_drift(manifest, trend_payload)
                    if tdrift:
                        add(rep, cyc, "ERROR", "A13-trend-drift",
                            f"{cyc}: {bname}/trend.json disagrees with the manifest "
                            f"beside it on {len(tdrift)} value(s): "
                            + "; ".join(tdrift[:5]), tpath, "")
                        drift = True
                # (2d) the prose arm: README.md against the manifest beside it.
                rpath = os.path.join(dpath, "README.md")
                try:
                    with open(rpath, encoding="utf-8") as f:
                        readme_text = f.read()
                except (OSError, ValueError) as e:
                    add(rep, cyc, "ERROR", "A13-readme-unreadable",
                        f"{cyc}: {bname}/README.md cannot be read ({e}); it is the "
                        f"bundle's own summary and the inventory arm only proves it is "
                        f"present", rpath, "")
                    drift = True
                    readme_text = None
                if readme_text is not None:
                    rdrift = _a13_readme_drift(manifest, readme_text)
                    if rdrift:
                        add(rep, cyc, "ERROR", "A13-readme-drift",
                            f"{cyc}: {bname}/README.md disagrees with the manifest "
                            f"beside it on {len(rdrift)} value(s): "
                            + "; ".join(rdrift[:5])
                            + (f"; +{len(rdrift) - 5} more" if len(rdrift) > 5 else ""),
                            rpath, "")
                        drift = True
                # (2e) the render arm: dashboard.html against the manifest beside it.
                hpath = os.path.join(dpath, "dashboard.html")
                try:
                    with open(hpath, encoding="utf-8", errors="replace") as f:
                        board_text = f.read()
                except OSError as e:
                    add(rep, cyc, "ERROR", "A13-dashboard-unreadable",
                        f"{cyc}: {bname}/dashboard.html cannot be read ({e}); it is "
                        f"the bundle's frozen board and the inventory arm only proves "
                        f"it is present", hpath, "")
                    drift = True
                    board_text = None
                if board_text is not None:
                    hdrift = _a13_dashboard_drift(manifest, board_text)
                    if hdrift:
                        add(rep, cyc, "ERROR", "A13-dashboard-drift",
                            f"{cyc}: {bname}/dashboard.html disagrees with the "
                            f"manifest beside it on {len(hdrift)} value(s): "
                            + "; ".join(hdrift[:5])
                            + (f"; +{len(hdrift) - 5} more" if len(hdrift) > 5 else ""),
                            hpath, "")
                        drift = True
            if drift:
                bundle_counts[1] += 1


A14_CITATION_ROOT = "benchmarks/results/gates/"


def check_ledger_identity(rep, paths, identity_counts=None):
    """A14: a cited gate artifact must belong to the cycle the row names.

    ``record_ledger.py`` stamps ``run_id`` from ``--run-id`` and copies the
    comparison verbatim: :283 parses the path, :322 takes the id from argv, :341
    writes ``"gate_artifact": str(args.comparison)``.  Nothing relates the two,
    so ``--comparison benchmarks/results/gates/172002/comparison.json --run-id
    160658`` writes a row for 160658 whose only witness measured 172002, and no
    existing arm objects: A10 only calls ``os.path.exists``, A12 compares a row
    with the artifact it cites -- a row *copied from* a foreign artifact agrees
    by construction, because ``A12_COPIED`` carries no cycle -- and A11 replays
    the row against itself while A13 joins the bundle by a manifest run_id that
    ``version_snapshot`` wrote from the row, so both inherit the identity instead
    of checking it.  ``prelease_publish.py:365-379`` already refuses a
    ``--run-id`` that does not match ``ledger/<run_id>.json`` and that file's own
    ``run_id``: the same binding is missing where the row is created.

    The witness is the citation's own location plus the cited record's ``cycle``,
    both of which are written anyway: A2-identity (:187-190) already binds a gate
    dir's ``cycle`` to its directory name, and ``record_ledger.py`` now refuses
    to create such a row at all.  The check keys on path and ``cycle``, NOT on
    the artifact's ``run_id``: ``gates/172002/comparison.json`` records
    ``run_id = "20261130-172115"``, a gate timestamp, and 24 archived comparisons
    carry no ``cycle`` field at all, so an absent field is skipped rather than
    guessed.

    Disjoint from A10 by construction: this arms only where A10 found a citation
    AND it resolved inside ``ARTIFACT_ROOTS`` AND it is still on disk.  Scoped to
    gate dirs, exactly as A10 is scoped to ``ARTIFACT_ROOTS``; a ledger-dir or
    ``/tmp`` citation is A10's finding, not this one's.

    Severity: ERROR on an accepted row (the chain multiplies by that number and
    it is frozen into ``versions/vNNN``, so the mis-filing can never be repaired,
    only propagated), WARN otherwise (a rejected row's number multiplies nothing;
    the row is still immutable, so it is advisory for A10-artifact-outside's
    reason).
    """
    identity_counts = identity_counts if identity_counts is not None else []
    identity_counts[:] = [0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return  # A10 already refuses an index that cannot be read
    for name in names:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue  # ledger_integrity.py owns unreadable rows
        if not isinstance(row, dict):
            continue
        ap = artifact_root(row.get("gate_artifact"))
        if ap is None or not ap.startswith(A14_CITATION_ROOT):
            continue  # A10-artifact-outside/undeclared owns every other citation
        apath = os.path.join(repo, ap)
        if not os.path.exists(apath):
            continue  # A10-artifact-missing owns an erased witness
        cyc = str(row.get("run_id") or name[:-5])
        accepted = str(row.get("decision") or "") == "accepted"
        level = "ERROR" if accepted else "WARN"
        identity_counts[0] += 1
        parent = os.path.basename(os.path.dirname(ap))
        if parent != cyc:
            identity_counts[1] += 1
            add(rep, cyc, level, "A14-row-cites-another-cycle",
                f"gate_artifact cites {ap!r}, which sits in gates/{parent}/, so the "
                f"evidence it names measures cycle {parent}, not this row's {cyc}; "
                f"the row is append-only, so the substitution can never be "
                f"repaired, only multiplied", fp, loc(fp, '"gate_artifact"'))
            continue
        try:
            with open(apath, encoding="utf-8") as f:
                art = json.load(f)
        except (OSError, ValueError):
            continue  # A12 owns a witness that cannot be parsed
        if not isinstance(art, dict) or "cycle" not in art:
            continue  # absent field: nothing to contradict, never guessed
        if str(art.get("cycle")) != cyc:
            identity_counts[1] += 1
            add(rep, cyc, level, "A14-row-cites-another-cycle",
                f"gate_artifact cites {ap!r}, whose own record names cycle "
                f"{art.get('cycle')!r}, not this row's {cyc}; the row is "
                f"append-only, so the substitution can never be repaired, only "
                f"multiplied", fp, loc(fp, '"gate_artifact"'))


# A16: an accepted row's witness must carry an accuracy certificate that is
# exact.  check_ledger_bind re-reads the cited comparison (A12) and
# check_ledger_identity relates its cycle (A14), but this file never opens
# accuracy.json at all.  The certificate is the only document proving the
# compared tokens were identical, and it sits in the gate dir the row already
# cites, so no new path resolution is needed.  Coverage is bounded by that
# citation, exactly as A14/A12 are: only an accepted row whose gate_artifact
# resolves inside ARTIFACT_ROOTS can be judged (3 of the 10 accepted rows
# today); the other 7 are the legacy v001-v007 rows with no citation, already
# reported by A10-artifact-undeclared, and are counted here only so the printed
# coverage line cannot claim more than was read.  The certificate's own ``ok``
# key is deliberately NOT probed: 85 accuracy.json files exist under
# benchmarks/results/gates and none carries an ``ok`` key, so reading it would
# fire A16 on all 85 instead of on the 3 rows that have a certificate at all.
A16_CERT_NAME = "accuracy.json"
# A17 re-applies the admission predicate record_ledger.accuracy_gate() uses
# (scripts/record_ledger.py:255-266), rather than a second copy of A16's
# summary-vs-summary comparison.  A17 deliberately does NOT re-test
# exact == total: that comparison is A16's, so an 11/12 square is reported
# once, by A16, and never twice.
A17_EXACT_MODES = (None, "exact")
A17_AGREEMENT = 1.0
A17_AGREEMENT_EPS = 1e-9


def accuracy_admission(acc):
    """A17: whether the certificate clears the predicate that admitted the row.

    ``record_ledger.accuracy_gate()`` refuses ``{"passed": true, "total": 0}``
    ("nothing was compared"), a non-int or bool count, ``token_agreement``
    other than 1.0, and a mode outside ``(None, "exact")``.  That is the
    contract the row was admitted under.  A16 re-reads the very same file but
    asks only whether two self-reported counters equal *each other* and
    whether ``passed`` is the bool True, so an emptied square (0/0), a
    ``"12"``/``"12"`` string pair, ``token_agreement: 0.5`` or
    ``mode: "approx"`` still reads as a certificate of exactness.  Returns a
    list of reasons; empty means admissible.

    ``exact == total`` is intentionally not checked here -- A16 owns that
    comparison, so one certificate is never reported under two ids.
    """
    reasons = []
    total, exact = acc.get("total"), acc.get("exact")
    for name, val in (("total", total), ("exact", exact)):
        if not isinstance(val, int) or isinstance(val, bool):
            reasons.append(f"{name}={val!r} is not an int")
    if not reasons and not 0 < total:
        reasons.append(f"total={total!r} compares nothing")
    agree = acc.get("token_agreement")
    if agree is not None:
        try:
            if abs(float(agree) - A17_AGREEMENT) > A17_AGREEMENT_EPS:
                reasons.append(f"token_agreement={agree!r} is not 1.0")
        except (TypeError, ValueError):
            reasons.append(f"token_agreement={agree!r} is not a number")
    mode = acc.get("mode")
    if mode not in A17_EXACT_MODES:
        reasons.append(f"mode={mode!r} is not exact")
    return reasons


def _no_duplicate_keys(pairs):
    """``object_pairs_hook`` refusing a document that carries a key twice.

    ``json.load`` without this hook is last-wins, so a certificate saying
    ``"passed": false, "passed": true`` re-reads as exact. A verdict-bearing
    document with two answers has no answer: raise ValueError so the existing
    ``except (OSError, ValueError)`` reports it as unreadable.
    """
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError(f"duplicate object key {key!r}")
        seen[key] = value
    return seen


def check_ledger_accuracy(rep, paths, accuracy_counts=None):
    """A16: an accepted row's certificate must certify exactness.

    Every accepted row's gate dir carries accuracy.json (082254, 091641 and
    172002 all record exact == total == 12, passed is True, mode == "exact"),
    yet nothing compares it with the row: a certificate can be deleted, emptied
    or regressed to exact 11/12 and A10-A15 stay green, because the comparison
    record A12 binds to does not contain the token counts.

    Silent where the citation itself is unusable (no gate_artifact, outside
    ARTIFACT_ROOTS, erased) -- A10 owns those and a second id for one defect is
    noise -- but the skip is counted so main() reports 3/7 coverage instead of
    implying the whole ledger was certified.  Severity is ERROR: the row is
    accepted, append-only and multiplies the release chain, and an unreadable or
    non-exact certificate must not be read as exact.
    """
    accuracy_counts = accuracy_counts if accuracy_counts is not None else []
    accuracy_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return  # A10 already refuses an index that cannot be read
    for name in names:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue  # ledger_integrity.py owns unreadable rows
        if not isinstance(row, dict) or str(row.get("decision") or "") != "accepted":
            continue
        cyc = str(row.get("run_id") or name[:-5])
        accuracy_counts[0] += 1
        ga = row.get("gate_artifact")
        if not isinstance(ga, str) or not ga.strip():
            accuracy_counts[2] += 1
            continue  # A10-artifact-undeclared: legacy row, nothing to open
        ap = artifact_root(ga)
        if ap is None or not ap.startswith(A14_CITATION_ROOT):
            accuracy_counts[2] += 1
            continue  # A10-artifact-outside owns out-of-archive citations
        apath = os.path.join(repo, ap)
        if not os.path.exists(apath):
            accuracy_counts[2] += 1
            continue  # A10-artifact-missing owns an erased witness
        accuracy_counts[1] += 1
        cert = os.path.join(os.path.dirname(apath), A16_CERT_NAME)
        if not os.path.exists(cert):
            add(rep, cyc, "ERROR", "A16-accuracy-missing",
                f"gate_artifact {ap!r} resolves but its directory carries no "
                f"{A16_CERT_NAME}; the comparison is cited as proof of exactness "
                f"and there is no certificate to re-read", cert, "")
            continue
        try:
            with open(cert, encoding="utf-8") as f:
                acc = json.load(f, object_pairs_hook=_no_duplicate_keys)
        except (OSError, ValueError) as e:
            add(rep, cyc, "ERROR", "A16-accuracy-unreadable",
                f"{A16_CERT_NAME} beside {ap!r} cannot be parsed ({e}); an "
                f"unreadable certificate must not be read as exact", cert, "")
            continue
        got = acc if isinstance(acc, dict) else {}
        if (not isinstance(acc, dict)
                or any(k not in got for k in ("exact", "total", "passed"))
                or got.get("exact") != got.get("total")
                or got.get("passed") is not True):
            add(rep, cyc, "ERROR", "A16-accuracy-not-exact",
                f"{A16_CERT_NAME} beside {ap!r} does not certify exactness: "
                f"exact={got.get('exact', '<absent>')!r}, "
                f"total={got.get('total', '<absent>')!r}, "
                f"passed={got.get('passed', '<absent>')!r}; this accepted row "
                f"multiplies the release chain", cert, "")

        poor = accuracy_admission(got)
        if poor:
            # One row, one id: A16 above owns a summary that contradicts
            # itself or carries no booleans; A17 owns a summary that is merely
            # vacuous or non-exact, which the writer already refuses.
            accuracy_counts[3] += 1
            add(rep, cyc, "ERROR", "A17-accuracy-unadmitted",
                f"{A16_CERT_NAME} beside {ap!r} carries an "
                f"exact={got.get('exact')!r}/total={got.get('total')!r} square "
                f"that record_ledger.accuracy_gate() would refuse to admit: "
                f"{'; '.join(poor)}; the counters only agree with each other, "
                f"so the row is multiplied by an accuracy claim its own "
                f"producer would not accept", cert, "")


def check_ledger_approval(rep, paths, approval_counts=None):
    """A17: a row's cited approval must be the one its decision file recorded.

    Every row states ``proposal_id`` -- the proposal the TL approved before
    construction -- and the release chain repeats it, but the only comparison in
    the tree lived in ``prelease_publish.proposal_approval_mismatch``, which
    refuses the row being published and then merely *reports* the archive on
    every later run.  A report in publish output is not a witness: the ledger is
    append-only, so a row that cites an approval its decision file never granted
    survives every green ``check_evidence``, which is how 151003 sat in the
    archive as a mismatch that nothing judged.

    Re-read here for every row: ``gates/<run_id>/proposals_decision.json``'s
    ``approved.id`` against the row's ``proposal_id``.  The legacy era names an
    approval ``<proposal>`` in the row and ``<run_id>-<proposal>`` in the file --
    151003 is exactly that pair -- so one prefix convention is accepted rather
    than reported as a defect of the row.  Under it the archive binds 20 rows and
    mismatches none.

    COVERAGE LIMIT, stated rather than implied: 339 rows cite a proposal whose
    ``gates/<run_id>/proposals_decision.json`` does not exist (the dirs predate
    the record, or the cycle filed none), and one decision file names no approved
    id.  Those rows are counted, not accused: there is nothing to bind them to,
    and inventing an error would blame the row for a document the archive never
    kept.  ``approval_counts`` is [rows, bindable, matched, mismatched].
    """
    approval_counts = approval_counts if approval_counts is not None else []
    approval_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return  # A10 already refuses an index that cannot be read
    for name in names:
        if not name.endswith(".json"):
            continue
        fp = os.path.join(root, name)
        try:
            with open(fp, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue  # ledger_integrity.py owns unreadable rows
        if not isinstance(row, dict):
            continue
        cyc = str(row.get("run_id") or name[:-5])
        approval_counts[0] += 1
        decision_path = os.path.join(gates, cyc, "proposals_decision.json")
        if not os.path.exists(decision_path):
            continue
        try:
            with open(decision_path, encoding="utf-8") as f:
                decision = json.load(f)
        except (OSError, ValueError):
            continue  # A10 owns an unreadable artifact
        approved = (decision.get("approved") or {}).get("id") \
            if isinstance(decision.get("approved"), dict) else None
        if not isinstance(approved, str) or not approved:
            continue
        approval_counts[1] += 1
        cited = str(row.get("proposal_id") or "")
        if cited == approved or approved == f"{cyc}-{cited}":
            approval_counts[2] += 1
            continue
        approval_counts[3] += 1
        add(rep, cyc, "ERROR", "A17-approval-unbound",
            f"row cites proposal {cited or '(blank)'} but "
            f"gates/{cyc}/proposals_decision.json approved {approved}; the ledger "
            f"is append-only, so this row would carry an approval nobody granted",
            decision_path, "")


def check_gate_approval(rep, paths, gate_counts=None):
    """A18: the TL's decision record must describe the artifact it approved.

    A17 binds a *row* to its approval.  It does not read the second document in
    the same gate directory: ``proposals_decision.json`` also freezes the base
    commit, the branch, the approved proposal id, the lanes filed and how many
    lanes there were, and the gate artifact beside it (``no_gate.json`` or
    ``comparison.json``) restates the same shape from the other side.  Neither
    file is written by the other's code, so nothing compared them: a decision
    record could name eight filed lanes over an artifact that filed one, or a
    different base commit than the one the work was built on, and every arm
    stayed green while the archive's account of "one variable per round" rested
    on two documents that never met.

    Compared here: ``run_id`` (against the directory and the artifact's
    ``cycle``), ``base_sha``, ``branch``, ``approved.id``,
    ``proposals.filed`` as a set, ``lane_count`` against the number of lanes it
    lists, and the artifact's ``proposals.record`` pointer back at this file.
    A decision file that predates the schema (no ``run_id`` or no ``filed``) is
    counted as legacy rather than accused -- 150001 is that case.  A directory
    with a decision file but no artifact is skipped: the gate never wrote one,
    so there is nothing to bind.

    ``gate_counts`` is [decision dirs, bindable, matched, legacy skipped].
    """
    gate_counts = gate_counts if gate_counts is not None else []
    gate_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    try:
        names = sorted(os.listdir(gates))
    except OSError:
        return  # A10 speaks for a gate root that cannot be listed
    for name in names:
        gdir = os.path.join(gates, name)
        dpath = os.path.join(gdir, "proposals_decision.json")
        if not os.path.isdir(gdir) or not os.path.exists(dpath):
            continue
        gate_counts[0] += 1
        try:
            with open(dpath, encoding="utf-8") as f:
                decision = json.load(f)
        except (OSError, ValueError):
            continue  # A10 owns an unreadable artifact
        if not isinstance(decision, dict):
            continue
        artifact = None
        for cand in ("no_gate.json", "comparison.json"):
            apath = os.path.join(gdir, cand)
            if os.path.exists(apath):
                try:
                    with open(apath, encoding="utf-8") as f:
                        loaded = json.load(f)
                except (OSError, ValueError):
                    loaded = None
                artifact = (cand, apath, loaded if isinstance(loaded, dict) else None)
                break
        if artifact is None or artifact[2] is None:
            continue
        cand, apath, art = artifact
        if not decision.get("run_id") or "filed" not in decision:
            gate_counts[3] += 1
            continue  # a decision record from before the schema
        gate_counts[1] += 1
        filed = decision.get("filed") or []
        filed = [str(x) for x in filed] if isinstance(filed, list) else None
        approved = decision.get("approved")
        approved = approved.get("id") if isinstance(approved, dict) else None
        props = art.get("proposals") if isinstance(art.get("proposals"), dict) else {}
        out = []
        if decision.get("run_id") != name:
            out.append(f"run_id {decision.get('run_id')!r} != gate dir {name!r}")
        if art.get("cycle") != name:
            out.append(f"{cand} cycle {art.get('cycle')!r} != gate dir {name!r}")
        if decision.get("base_sha") != art.get("base_sha"):
            out.append(f"base_sha {decision.get('base_sha')!r} != {cand} "
                       f"{art.get('base_sha')!r}")
        if decision.get("branch") != art.get("branch"):
            out.append(f"branch {decision.get('branch')!r} != {cand} "
                       f"{art.get('branch')!r}")
        if approved != props.get("approved"):
            out.append(f"approved {approved!r} != {cand} proposals.approved "
                       f"{props.get('approved')!r}")
        if filed is None:
            out.append("filed is not a list")
        else:
            want = props.get("filed")
            want = sorted(str(x) for x in want) if isinstance(want, list) else None
            if want is None:
                out.append(f"{cand} lists no proposals.filed, so the lanes it "
                           f"approved cannot be compared")
            elif sorted(filed) != want:
                out.append(f"filed {sorted(filed)!r} != {cand} {want!r}")
            if decision.get("lane_count") != len(filed):
                out.append(f"lane_count {decision.get('lane_count')!r} != "
                           f"{len(filed)} filed lane(s)")
        record = str(props.get("record") or "")
        want_record = os.path.join("benchmarks", "results", "gates", name,
                                   "proposals_decision.json")
        if record.replace("\\", "/") != want_record.replace("\\", "/"):
            out.append(f"{cand} proposals.record {record!r} does not point at "
                       f"{want_record!r}")
        if not out:
            gate_counts[2] += 1
            continue
        add(rep, name, "ERROR", "A18-gate-approval-drift",
            f"gates/{name}/proposals_decision.json and its {cand} disagree on "
            f"{len(out)} field(s): " + "; ".join(out[:5])
            + (f"; +{len(out) - 5} more" if len(out) > 5 else ""),
            dpath, "")


def check_landed_files(rep, paths, landed_counts=None):
    """A19: the files a decision says landed must appear in the cycle's record.

    ``proposals_decision.json`` closes with ``approved.landed.files`` -- the
    construction's own list of touched files -- and the cycle record beside it
    (``no_gate.json`` or ``comparison.json``) keeps ``changed_files``, the list
    the release check reads to prove the timed path was not touched.  Both
    describe the same commit and neither is written from the other, so a
    decision record could claim it landed a test file the cycle never lists, and
    the two accounts of what the round changed never met.  This is the same
    family as A18 one field further out: A18 compares the record's identity,
    A19 compares the work.

    Membership only, in one direction: every file the decision claims landed
    must appear in ``changed_files``.  A dir whose decision predates
    ``landed.files`` (150001, 151003) or whose cycle record keeps no
    ``changed_files`` is counted as legacy rather than accused -- the older
    records never made the claim, and inventing an error would blame them for a
    field they did not have.  Code: ``A19-landed-files-unlisted``.
    ``landed_counts`` is [dirs, bindable, matched, legacy skipped].
    """
    landed_counts = landed_counts if landed_counts is not None else []
    landed_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    try:
        names = sorted(os.listdir(gates))
    except OSError:
        return  # A10 speaks for a gate root that cannot be listed
    for name in names:
        gdir = os.path.join(gates, name)
        dpath = os.path.join(gdir, "proposals_decision.json")
        if not os.path.isdir(gdir) or not os.path.exists(dpath):
            continue
        landed_counts[0] += 1
        artifact = None
        for cand in ("no_gate.json", "comparison.json"):
            apath = os.path.join(gdir, cand)
            if os.path.exists(apath):
                try:
                    with open(apath, encoding="utf-8") as f:
                        loaded = json.load(f)
                except (OSError, ValueError):
                    loaded = None
                if isinstance(loaded, dict):
                    artifact = (cand, loaded)
                break
        if artifact is None:
            continue  # A18 reports a pair it cannot read
        cand, art = artifact
        try:
            with open(dpath, encoding="utf-8") as f:
                decision = json.load(f)
        except (OSError, ValueError):
            continue  # A10 owns an unreadable artifact
        approved = decision.get("approved")
        landed = approved.get("landed") if isinstance(approved, dict) else None
        claimed = landed.get("files") if isinstance(landed, dict) else None
        changed = art.get("changed_files")
        if not isinstance(claimed, list) or not claimed or not isinstance(changed, list):
            landed_counts[3] += 1
            continue  # a record from before the claim, or no changed-file list
        landed_counts[1] += 1
        changed_set = {str(x) for x in changed}
        missing = [str(f) for f in claimed if str(f) not in changed_set]
        if not missing:
            landed_counts[2] += 1
            continue
        add(rep, name, "ERROR", "A19-landed-files-unlisted",
            f"gates/{name}/proposals_decision.json says the construction landed "
            f"{len(missing)} file(s) its {cand} does not list in changed_files: "
            + ", ".join(repr(m) for m in missing[:5])
            + (f" (+{len(missing) - 5} more)" if len(missing) > 5 else "")
            + "; the release check reads changed_files to prove the timed path "
              "was not touched, so a file missing there is work the round does "
              "not admit it did",
            dpath, "")


def check_bundle_contract(rep, paths, contract_counts=None):
    """A20: a bundle's ``contract`` must match the row's recorded environment.

    Every frozen bundle carries ``contract`` -- model, dtype, device, threads --
    and every one of those four values is a writer constant: ``version_snapshot``
    types them in.  The accepted row beside it does record the environment the
    gate actually ran in: ``model.path``, ``config.threads`` and
    ``provenance.torch_version`` (a wheel tagged ``+cpu`` is the CPU build).  No
    arm read them together, so a bundle could claim eight threads over a row
    that ran with four, or name a model the gate never loaded.

    Bound here: ``contract.model`` against the basename of the row's model path,
    ``contract.threads`` against ``config.threads``, and ``contract.device``
    against the device tag on ``provenance.torch_version``.  STATED LIMIT:
    ``contract.dtype`` stays unbound -- the row records no dtype at all, so it
    remains the writer's assertion and this arm does not pretend otherwise.  A
    row predating ``config``/``provenance`` (v001-v007) is counted as legacy
    rather than accused.  Code: ``A20-contract-drift``.

    ``contract_counts`` is [bundles, bindable, matched, legacy skipped].
    """
    contract_counts = contract_counts if contract_counts is not None else []
    contract_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    try:
        names = sorted(os.listdir(vroot))
    except OSError:
        return
    for name in names:
        dpath = os.path.join(vroot, name, "manifest.json")
        if not os.path.exists(dpath):
            continue
        contract_counts[0] += 1
        try:
            with open(dpath, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue  # A13 owns an unreadable manifest
        if not isinstance(manifest, dict):
            continue
        contract = manifest.get("contract")
        run_id = manifest.get("run_id")
        if not isinstance(contract, dict) or not run_id:
            contract_counts[3] += 1
            continue
        rpath = os.path.join(root, f"{run_id}.json")
        try:
            with open(rpath, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        cfg = row.get("config") if isinstance(row.get("config"), dict) else None
        prov = row.get("provenance") if isinstance(row.get("provenance"), dict) else None
        if not cfg and not prov:
            contract_counts[3] += 1
            continue  # the era that predates config/provenance (v001-v007)
        contract_counts[1] += 1
        out = []
        model = row.get("model") if isinstance(row.get("model"), dict) else {}
        base = os.path.basename(str(model.get("path") or ""))
        if base and base != contract.get("model"):
            out.append(f"contract.model {contract.get('model')!r} != row "
                       f"model.path basename {base!r}")
        if cfg is not None and cfg.get("threads") is not None:
            if cfg.get("threads") != contract.get("threads"):
                out.append(f"contract.threads {contract.get('threads')!r} != "
                           f"row config.threads {cfg.get('threads')!r}")
        if prov is not None:
            tag = str(prov.get("torch_version") or "")
            wheel = tag.split("+", 1)[1] if "+" in tag else ""
            if wheel:
                want_dev = "cpu" if "cpu" in wheel else None
                if want_dev and want_dev != contract.get("device"):
                    out.append(f"contract.device {contract.get('device')!r} != "
                               f"{want_dev!r} implied by torch_version {tag!r}")
        if not out:
            contract_counts[2] += 1
            continue
        add(rep, str(run_id), "ERROR", "A20-contract-drift",
            f"versions/{name}/manifest.json contract disagrees with its row: "
            + "; ".join(out),
            dpath, "")
    # dtype is deliberately absent above; say so where a reader will see it.
    return


def _a21_fmt(value, digits=2):
    """The board's own number rule, copied from make_dashboard._fmt_num."""
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    return f"{value:.{digits}f}"


def _a21_cells(text):
    """The KPI block's value cells, keyed by their own label when present."""
    out = {}
    marker = '<div class="kpi-value">'
    for chunk in text.split(marker)[1:]:
        cell = chunk.split("</div>", 1)[0]
        cell = cell.split("<span", 1)[0].strip()
        out.setdefault("cells", []).append(cell)
    return out.get("cells", [])


def check_dashboard_kpi(rep, paths, kpi_counts=None):
    """A21: the board's headline KPI block must restate the latest bundle.

    A13 reads the *version card* and the header badge, which are per-release.
    The block a reader meets first -- B1 decode, B8 decode, prefill 512, the
    cumulative chain, merged/cycles and the current prerelease sha -- is
    regenerated from ``summary`` on every publish and was read by nothing, so
    the six numbers a human actually quotes could drift from the manifest the
    same page carries without a single arm speaking.

    Every value is compared at the precision the page prints, using the board's
    own rule (``_fmt_num``: 0dp at >=100, 1dp at >=10, else 2dp; the chain at
    3dp) against the newest bundle's manifest and its trend's last point:
    ``cases.<case>.candidate`` for the three case cells, ``cumulative`` for the
    chain, ``int(version[1:])`` and the last point's ``n`` for merged/cycles,
    and ``candidate_sha`` for the current prerelease.  The chain cell is found
    by its ``x`` suffix rather than by label, because the label was renamed
    once and the eight boards that predate the rename are not wrong.  Codes:
    ``A21-kpi-unreadable`` (a cell is missing) and ``A21-kpi-drift``.

    ``kpi_counts`` is [boards, cells compared, matched, unreadable].
    """
    kpi_counts = kpi_counts if kpi_counts is not None else []
    kpi_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    try:
        names = sorted(n for n in os.listdir(vroot)
                       if os.path.exists(os.path.join(vroot, n, "manifest.json")))
    except OSError:
        return
    for name in names:
        dpath = os.path.join(vroot, name, "dashboard.html")
        mpath = os.path.join(vroot, name, "manifest.json")
        if not os.path.exists(dpath):
            continue
        kpi_counts[0] += 1
        try:
            with open(dpath, encoding="utf-8", errors="replace") as f:
                text = f.read()
            with open(mpath, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue  # A13 speaks for an unreadable bundle
        if not isinstance(manifest, dict):
            continue  # a truncated or overwritten manifest is A13's finding
        cases = manifest.get("cases") if isinstance(manifest.get("cases"), dict) else {}
        try:
            with open(os.path.join(vroot, name, "trend.json"), encoding="utf-8") as f:
                trend = json.load(f)
        except (OSError, ValueError):
            trend = {}
        points = trend.get("points") if isinstance(trend.get("points"), list) else []
        n = points[-1].get("n") if points and isinstance(points[-1], dict) else None
        try:
            index = int(str(manifest.get("version", ""))[1:])
        except ValueError:
            index = None
        want = []
        for case, label, unit, digits in (("decode_b1", "B1 decode", " tok/s", 2),
                                          ("decode_b8", "B8 decode", " tok/s", 2),
                                          ("prefill_512", "prefill 512", " ms", 0)):
            cand = (cases.get(case) or {}).get("candidate")
            if isinstance(cand, (int, float)):
                want.append((label, _a21_fmt(float(cand), digits) + unit))
        cum = manifest.get("cumulative")
        if isinstance(cum, (int, float)):
            want.append(("cumulative", f"{float(cum):.3f}\u00d7"))
        if index is not None and isinstance(n, int):
            want.append(("merged/cycles", f"{index} / {n}"))
        sha = manifest.get("candidate_sha")
        if isinstance(sha, str) and sha:
            want.append(("prerelease", sha))
        cells = _a21_cells(text)
        if len(cells) != 6 or len(want) < 4:
            kpi_counts[3] += 1
            continue
        # The block's order is fixed by the writer: chain, B1, B8, prefill,
        # merged/cycles, current prerelease.  Compare by position so a wrong
        # number is a *drift*, never "a cell we could not find".
        slot = {"cumulative": 0, "B1 decode": 1, "B8 decode": 2,
                "prefill 512": 3, "merged/cycles": 4, "prerelease": 5}
        out = []
        for label, value in want:
            got = cells[slot[label]]
            kpi_counts[1] += 1
            if got != value:
                out.append(f"{label}: board prints {got!r}, manifest implies {value!r}")
            else:
                kpi_counts[2] += 1
        if not out:
            continue
        add(rep, name, "ERROR", "A21-kpi-drift",
            f"versions/{name}/dashboard.html headline KPIs disagree with the "
            f"manifest beside it: " + "; ".join(out[:5]),
            dpath, "")


def _a22_num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _a22_case(entry, case, key, alt=None):
    """The candidate value make_dashboard projects into the compact board."""
    metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
    block = metrics.get(case) if isinstance(metrics.get(case), dict) else {}
    cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
    value = _a22_num(cand.get(key))
    if value is None and alt is not None:
        value = _a22_num(cand.get(alt))
    return value


def check_dashboard_projection(rep, paths, projection_counts=None):
    """A22: the machine-readable board must be a projection of the ledger.

    ``benchmarks/results/dashboard/dashboard.json`` is what the tooling reads --
    ``check_release_state.py:180`` takes its ``summary`` as the release's own
    account of itself -- and every one of its numbers is derived from the ledger
    rows by ``make_dashboard.build_model``.  Nothing re-derived them: a board
    whose per-cycle series was written from a different ledger (or edited, or
    left behind by a failed publish) still summed to a plausible page.

    A22 walks ``cycles[]`` and matches each row to the ledger entry that names
    the same ``run_id`` -- by name, not by position, because the board's order
    is ``(created_at, run_id)`` and a re-sort is not a defect -- and compares
    ``decision``, ``perf_index``, ``b1``, ``b8`` and ``prefill_ms`` with that
    entry's own fields.  Three summary numbers get an independent witness:
    ``summary.cycles`` against the number of ledger rows, ``summary.accepted``
    against the number of frozen bundles (only accepted cycles get one), and
    ``summary.cumulative`` against the newest bundle's ``cumulative``.
    Codes: ``A22-dashboard-drift`` and ``A22-dashboard-unreadable``.

    ``projection_counts`` is [boards, values compared, matched, unreadable].
    """
    projection_counts = projection_counts if projection_counts is not None else []
    projection_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    bpath = os.path.join(repo, "benchmarks", "results", "dashboard", "dashboard.json")
    if not os.path.exists(bpath):
        return
    entries = {}
    try:
        names = os.listdir(root)
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(entry, dict):
            continue
        rid = entry.get("run_id") or fname[:-5]
        entries[str(rid)] = entry
    try:
        with open(bpath, encoding="utf-8") as f:
            board = json.load(f)
    except (OSError, ValueError):
        projection_counts[3] += 1
        return
    if not isinstance(board, dict):
        projection_counts[3] += 1
        return
    rows = board.get("cycles")
    summary = board.get("summary") if isinstance(board.get("summary"), dict) else {}
    if not isinstance(rows, list) or not isinstance(summary, dict):
        projection_counts[3] += 1
        return
    projection_counts[0] = 1
    out = []

    def compare(where, got, want, fmt="{!r}"):
        projection_counts[1] += 1
        if got == want:
            projection_counts[2] += 1
        else:
            out.append(f"{where}: board prints {fmt.format(got)}, ledger implies {fmt.format(want)}")

    for row in rows:
        if not isinstance(row, dict):
            projection_counts[3] += 1
            continue
        rid = str(row.get("run_id") or "")
        entry = entries.get(rid)
        if entry is None:
            projection_counts[1] += 1
            out.append(f"cycles[{rid or '?'}]: board names a cycle the ledger does not have")
            continue
        compare(f"{rid}.decision", str(row.get("decision") or "unknown"),
                str(entry.get("decision") or "unknown"))
        for field, case, key, alt in (("perf_index", None, "perf_index", None),
                                      ("b1", "decode_b1", "primary_tok_s", "out_tok_s"),
                                      ("b8", "decode_b8", "primary_tok_s", "out_tok_s"),
                                      ("prefill_ms", "prefill_512", "ttft_p50_ms", None)):
            got = _a22_num(row.get(field))
            want = _a22_num(entry.get(key)) if case is None else _a22_case(entry, case, key, alt)
            projection_counts[1] += 1
            if got is None and want is None:
                projection_counts[2] += 1
            elif got is not None and want is not None and abs(got - want) <= 1e-9 * max(1.0, abs(want)):
                projection_counts[2] += 1
            else:
                out.append(f"{rid}.{field}: board prints {got!r}, ledger row implies {want!r}")

    compare("summary.cycles", _a22_num(summary.get("cycles")), float(len(entries)), "{:g}")
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    bundles = []
    try:
        bundles = sorted(n for n in os.listdir(vroot)
                         if os.path.exists(os.path.join(vroot, n, "manifest.json")))
    except OSError:
        pass
    if bundles:
        compare("summary.accepted", _a22_num(summary.get("accepted")), float(len(bundles)), "{:g}")
        try:
            with open(os.path.join(vroot, bundles[-1], "manifest.json"), encoding="utf-8") as f:
                newest = json.load(f)
        except (OSError, ValueError):
            newest = {}
        want = _a22_num(newest.get("cumulative")) if isinstance(newest, dict) else None
        got = _a22_num(summary.get("cumulative"))
        projection_counts[1] += 1
        if got is not None and want is not None and abs(got - want) <= 1e-9 * max(1.0, abs(want)):
            projection_counts[2] += 1
        else:
            out.append(f"summary.cumulative: board prints {got!r}, "
                       f"newest bundle ({bundles[-1]}) implies {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A22-dashboard-drift",
        "benchmarks/results/dashboard/dashboard.json disagrees with the ledger it "
        "is projected from: " + "; ".join(out[:5]), bpath, "")

def check_dashboard_versions(rep, paths, versions_counts=None):
    """A24: the board's frozen-version inventory is a projection of the bundles.

    ``dashboard.json``'s ``versions[]`` is the release's own list of frozen
    snapshots -- one row per ``benchmarks/results/versions/vNNN/manifest.json``
    -- and, like the per-cycle series A22 binds, every cell in it is derived
    from a manifest on disk.  Nothing re-derived them: a dropped version, a
    version whose row still names an older candidate, or a summary "latest"
    pointing at a cycle the board itself does not show all read as a coherent
    inventory.

    A24 requires one row per bundle directory, matched by ``version`` name, and
    compares ``run_id``, ``created_at``, ``perf_index``, ``cumulative`` and
    ``candidate_sha`` with the manifest that names it.  Three summary numbers
    get a witness the board cannot supply itself: ``summary.latest_cycle`` and
    ``latest_perf_index`` against the last ``cycles[]`` row that measured any
    case (``make_dashboard.latest_measured``), and the latest ``b1``/``b8``/
    ``prefill_ms`` against that same row.  Codes:
    ``A24-dashboard-versions-drift`` and ``A24-dashboard-versions-unreadable``.

    ``versions_counts`` is [boards, values compared, matched, unreadable].
    """
    versions_counts = versions_counts if versions_counts is not None else []
    versions_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    bpath = os.path.join(repo, "benchmarks", "results", "dashboard", "dashboard.json")
    if not os.path.exists(bpath):
        return
    try:
        with open(bpath, encoding="utf-8") as f:
            board = json.load(f)
    except (OSError, ValueError):
        versions_counts[3] += 1
        return
    if not isinstance(board, dict):
        versions_counts[3] += 1
        return
    rows = board.get("versions")
    cycles = board.get("cycles")
    summary = board.get("summary") if isinstance(board.get("summary"), dict) else {}
    if not isinstance(rows, list) or not isinstance(summary, dict):
        versions_counts[3] += 1
        return
    versions_counts[0] = 1
    out = []

    def compare(where, got, want):
        versions_counts[1] += 1
        if got == want:
            versions_counts[2] += 1
        else:
            out.append(f"{where}: board prints {got!r}, bundle implies {want!r}")

    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    bundles = {}
    try:
        names = sorted(n for n in os.listdir(vroot)
                       if os.path.exists(os.path.join(vroot, n, "manifest.json")))
    except OSError:
        names = []
    for name in names:
        try:
            with open(os.path.join(vroot, name, "manifest.json"), encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict):
            bundles[name] = manifest
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            versions_counts[3] += 1
            continue
        name = str(row.get("version") or "")
        manifest = bundles.get(name)
        if manifest is None:
            versions_counts[1] += 1
            out.append(f"versions[{name or '?'}]: board names a version with no frozen bundle on disk")
            continue
        seen.add(name)
        compare(f"{name}.run_id", str(row.get("run_id") or ""),
                str(manifest.get("run_id") or ""))
        compare(f"{name}.created_at", str(row.get("created_at") or ""),
                str(manifest.get("created_at") or ""))
        for field in ("perf_index", "cumulative"):
            got = _a22_num(row.get(field))
            want = _a22_num(manifest.get(field))
            versions_counts[1] += 1
            if got is not None and want is not None and abs(got - want) <= 1e-9 * max(1.0, abs(want)):
                versions_counts[2] += 1
            else:
                out.append(f"{name}.{field}: board prints {got!r}, bundle implies {want!r}")
        got = str(row.get("candidate_sha") or "")
        want = str(manifest.get("candidate_sha") or manifest.get("candidate_sha_full") or "")
        versions_counts[1] += 1
        if got and want and (got == want or want.startswith(got) or got.startswith(want)):
            versions_counts[2] += 1
        else:
            out.append(f"{name}.candidate_sha: board prints {got!r}, bundle implies {want!r}")
    missing = sorted(set(bundles) - seen)
    if missing:
        versions_counts[1] += len(missing)
        out.append("versions[] omits frozen bundle(s) on disk: " + ", ".join(missing[:5]))

    latest = None
    if isinstance(cycles, list):
        for row in cycles:
            if not isinstance(row, dict):
                continue
            if any(_a22_num(row.get(k)) is not None for k in ("b1", "b8", "prefill_ms")):
                latest = row
    if latest is not None:
        compare("summary.latest_cycle", str(summary.get("latest_cycle") or ""),
                str(latest.get("run_id") or ""))
        compare("summary.latest_perf_index", _a22_num(summary.get("latest_perf_index")),
                _a22_num(latest.get("perf_index")))
        for field in ("b1", "b8", "prefill_ms"):
            compare(f"summary.{field}", _a22_num(summary.get(field)), _a22_num(latest.get(field)))
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A24-dashboard-versions-drift",
        "benchmarks/results/dashboard/dashboard.json version inventory disagrees with "
        "the frozen bundles it lists: " + "; ".join(out[:5]), bpath, "")


def check_live_cycles_data(rep, paths, live_counts=None):
    """A25: the static live page's data bundle is a projection of the ledger.

    ``benchmarks/results/dashboard/live-cycles-data.js`` is what the static
    per-cycle board renders: ``window.__CYCLES__`` inlines every cycle, with the
    numbers a reader sees for each one.  ``make_live_cycles.py`` derives it from
    ``ledger/*.json`` on every publish, and nothing re-read it -- a bundle left
    behind by a failed publish, or one hand-edited, still rendered a coherent
    history because the page has no second opinion.

    A25 parses the payload (no JS evaluation: the JSON after the assignment),
    requires one cycle per ledger row in the writer's ``(created_at, run_id)``
    order, and compares ``n``, ``run_id``, ``created_at``, ``decision``,
    ``perf_index``, ``proposal_id``, ``accuracy.exact/total`` and each case's
    ``baseline``/``candidate`` with the row that names it.  The payload's
    ``gate`` must equal the gate bar and ``ledger_dir`` must name the ledger
    directory actually scanned.  Codes: ``A25-live-cycles-drift`` and
    ``A25-live-cycles-unreadable``.

    ``live_counts`` is [bundles, values compared, matched, unreadable].
    """
    live_counts = live_counts if live_counts is not None else []
    live_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    dpath = os.path.join(repo, "benchmarks", "results", "dashboard",
                         "live-cycles-data.js")
    if not os.path.exists(dpath):
        return
    try:
        with open(dpath, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        live_counts[3] += 1
        return
    start = text.find("window.__CYCLES__")
    if start < 0:
        live_counts[3] += 1
        return
    start = text.find("{", start)
    if start < 0:
        live_counts[3] += 1
        return
    body = text[start:].rstrip()
    while body.endswith(";"):
        body = body[:-1].rstrip()
    try:
        payload = json.loads(body)
    except ValueError:
        live_counts[3] += 1
        return
    if not isinstance(payload, dict) or not isinstance(payload.get("cycles"), list):
        live_counts[3] += 1
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    live_counts[0] = 1
    out = []

    def same(got, want):
        live_counts[1] += 1
        if got == want:
            live_counts[2] += 1
            return True
        return False

    rows = payload["cycles"]
    if len(rows) != len(entries):
        live_counts[1] += 1
        out.append(f"payload inlines {len(rows)} cycle(s), the ledger has {len(entries)}")
    gate = _a22_num(payload.get("gate"))
    live_counts[1] += 1
    if gate == BAR:
        live_counts[2] += 1
    else:
        out.append(f"payload gate: prints {gate!r}, the archived bar is {BAR!r}")
    ldir = str(payload.get("ledger_dir") or "")
    live_counts[1] += 1
    if os.path.basename(os.path.abspath(root)) == os.path.basename(ldir.rstrip("/")):
        live_counts[2] += 1
    else:
        out.append(f"payload ledger_dir: prints {ldir!r}, scanned {root!r}")
    for row, entry in zip(rows, entries):
        if not isinstance(row, dict):
            live_counts[3] += 1
            continue
        rid = str(entry["run_id"])
        if not same(str(row.get("run_id") or ""), rid):
            out.append(f"{rid}: payload names run_id {row.get('run_id')!r}")
            continue
        for field in ("created_at", "decision", "proposal_id"):
            same(str(row.get(field) or ""), str(entry.get(field) or ""))
        got, want = _a22_num(row.get("perf_index")), _a22_num(entry.get("perf_index"))
        live_counts[1] += 1
        if (got is None and want is None) or (
                got is not None and want is not None
                and abs(got - want) <= 1e-9 * max(1.0, abs(want))):
            live_counts[2] += 1
        else:
            out.append(f"{rid}.perf_index: payload prints {got!r}, row implies {want!r}")
        acc = row.get("accuracy") if isinstance(row.get("accuracy"), dict) else {}
        want_acc = entry.get("accuracy") if isinstance(entry.get("accuracy"), dict) else {}
        for key in ("exact", "total"):
            same(_a22_num(acc.get(key)), _a22_num(want_acc.get(key)))
        cases = row.get("cases") if isinstance(row.get("cases"), dict) else {}
        for case, key in (("decode_b1", "primary_tok_s"), ("decode_b8", "primary_tok_s"),
                          ("prefill_512", "ttft_p50_ms")):
            block = cases.get(case) if isinstance(cases.get(case), dict) else {}
            for side in ("baseline", "candidate"):
                got = _a22_num(block.get(side))
                want = _a23_metric(entry, case, side, key, "out_tok_s"
                                   if key == "primary_tok_s" else None)
                live_counts[1] += 1
                if (got is None and want is None) or (
                        got is not None and want is not None
                        and abs(got - want) <= 1e-9 * max(1.0, abs(want))):
                    live_counts[2] += 1
                else:
                    out.append(f"{rid}.{case}.{side}: payload prints {got!r}, "
                               f"row implies {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A25-live-cycles-drift",
        "benchmarks/results/dashboard/live-cycles-data.js disagrees with the ledger "
        "it is projected from: " + "; ".join(out[:5]), dpath, "")


def check_ledger_index(rep, paths, index_counts=None):
    """A26: the board's directory listing is a projection of the ledger.

    ``benchmarks/results/dashboard/ledger-index.json`` is the listing the live
    page fetches over http before it reads a single row: ``make_live_cycles.py``
    writes ``count`` and ``runs`` from the same model that builds the page, and
    ``runs`` decides which ledgers the page fetches at all.  Nothing re-read it,
    so an index left behind by a failed publish -- or edited -- silently drops
    rows from the page or claims cycles that are not on disk, and the page still
    renders.

    A26 requires ``count`` to equal the number of ledger rows, ``runs`` to equal
    the run_ids in the writer's ``(created_at, run_id)`` order (the same order
    the cycles themselves use -- a listing is read by name, but the writer's
    order is what the page fingerprints), and ``gate`` to equal the archived
    1.03 bar.  Codes: ``A26-ledger-index-drift`` and
    ``A26-ledger-index-unreadable``.

    ``index_counts`` is [indexes, values compared, matched, unreadable].
    """
    index_counts = index_counts if index_counts is not None else []
    index_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "ledger-index.json")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        index_counts[3] += 1
        return
    if not isinstance(index, dict):
        index_counts[3] += 1
        return
    found = []
    try:
        names = os.listdir(root)
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            found.append(entry)
    found.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    want_runs = [str(e["run_id"]) for e in found]
    index_counts[0] = 1
    out = []
    got_runs = index.get("runs")
    if not isinstance(got_runs, list):
        index_counts[3] += 1
        return
    id_bad = 0
    for i in range(max(len(got_runs), len(want_runs))):
        got = got_runs[i] if i < len(got_runs) else None
        want = want_runs[i] if i < len(want_runs) else None
        index_counts[1] += 1
        if got == want:
            index_counts[2] += 1
        elif id_bad < 3:
            id_bad += 1
            out.append(f"runs[{i}]: index lists {got!r}, the ledger's order has {want!r}")
    if len(got_runs) != len(want_runs):
        out.append(f"runs: index lists {len(got_runs)} run_id(s) for "
                   f"{len(want_runs)} ledger row(s)")
    index_counts[1] += 1
    if _a22_num(index.get("count")) == float(len(found)):
        index_counts[2] += 1
    else:
        out.append(f"count: index claims {index.get('count')!r}, the ledger has {len(found)}")
    index_counts[1] += 1
    if _a22_num(index.get("gate")) == BAR:
        index_counts[2] += 1
    else:
        out.append(f"gate: index claims {index.get('gate')!r}, the archived bar is {BAR!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A26-ledger-index-drift",
        "benchmarks/results/dashboard/ledger-index.json disagrees with the ledger it "
        "lists: " + "; ".join(out[:5]), ipath, "")


def check_index_board(rep, paths, board_counts=None):
    """A27: the front board's six headline cells must be re-derivable.

    ``benchmarks/results/dashboard/index.html`` is the page a reader opens
    first, and ``make_dashboard`` fills its KPI strip from the same build model
    that writes ``dashboard.json``.  A21 binds the same six cells on each
    *version* card page (``versions/vNNN/dashboard.html``) but nothing read the
    front board, so the page a reader meets first was the one page whose numbers
    had no witness -- a stale publish, or an edit, still read as a correct board.

    A27 extracts the ``kpi-value`` cells inside ``<section class="kpis">`` and
    re-derives five of them from the archive itself: the cumulative chain from
    the newest bundle (``:.3f`` + ``×``), the accepted/total pair from the
    bundle count and the ledger row count, and B1/B8/prefill from the newest
    *measured* ledger row using make_dashboard's own number rule.  The sixth
    cell names the publish commit and is deliberately not bound (its witness is
    git, not the archive); it is stated in the print line.  Codes:
    ``A27-index-board-drift`` and ``A27-index-board-unreadable``.

    ``board_counts`` is [boards, values compared, matched, unreadable].
    """
    board_counts = board_counts if board_counts is not None else []
    board_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        board_counts[3] += 1
        return
    section = page.split('<section class="kpis">', 1)
    if len(section) != 2:
        board_counts[3] += 1
        return
    cells = re.findall(r'<div class="kpi-value">(.*?)</div>',
                       section[1].split("</section>", 1)[0], re.S)
    if len(cells) < 5:
        board_counts[3] += 1
        return
    # Each cell may carry a trailing <span class="delta ..."> badge; the drift
    # witness is the headline figure, not the comparison badge.
    plain = [re.sub(r"<[^>]+>", "", re.sub(
        r'<span class="delta[^"]*">.*?</span>', "", c, flags=re.S)).strip()
        for c in cells]
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    bundles = []
    try:
        bundles = sorted(n for n in os.listdir(vroot)
                         if os.path.exists(os.path.join(vroot, n, "manifest.json")))
    except OSError:
        bundles = []
    board_counts[0] = 1
    out = []

    def compare(where, got, want):
        board_counts[1] += 1
        if got == want:
            board_counts[2] += 1
        else:
            out.append(f"{where}: board prints {got!r}, the archive implies {want!r}")

    newest = {}
    if bundles:
        try:
            with open(os.path.join(vroot, bundles[-1], "manifest.json"), encoding="utf-8") as f:
                newest = json.load(f)
        except (OSError, ValueError):
            newest = {}
    cum = _a22_num(newest.get("cumulative")) if isinstance(newest, dict) else None
    compare("cumulative", plain[0], "\u2014" if cum is None else f"{cum:.3f}\u00d7")
    compare("accepted / total", plain[4], f"{len(bundles)} / {len(entries)}")
    latest = None
    for entry in entries:
        if any(_a22_case(entry, c, k, "out_tok_s" if k == "primary_tok_s" else None)
               is not None for c, k in (("decode_b1", "primary_tok_s"),
                                        ("decode_b8", "primary_tok_s"),
                                        ("prefill_512", "ttft_p50_ms"))):
            latest = entry
    if latest is not None:
        b1 = _a22_case(latest, "decode_b1", "primary_tok_s", "out_tok_s")
        b8 = _a22_case(latest, "decode_b8", "primary_tok_s", "out_tok_s")
        pf = _a22_case(latest, "prefill_512", "ttft_p50_ms")
        compare("B1 decode", plain[1],
                "\u2014" if b1 is None else _a21_fmt(b1, 2) + " tok/s")
        compare("B8 decode", plain[2],
                "\u2014" if b8 is None else _a21_fmt(b8, 2) + " tok/s")
        compare("prefill 512", plain[3],
                "\u2014" if pf is None else _a21_fmt(pf, 0) + " ms")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A27-index-board-drift",
        "benchmarks/results/dashboard/index.html headline KPIs disagree with the "
        "archive behind them: " + "; ".join(out[:5]), ipath, "")


def check_index_heat(rep, paths, heat_counts=None):
    """A28: the front board's cycle axis must be a projection of the ledger.

    Below the headline strip, ``index.html`` opens with a heat table whose column
    headers are the board's cycle axis: ``<th title="<run_id> · <MM-DD HH:MM>">#<n></th>``
    for the last 40 cycles.  ``make_dashboard`` derives all three parts -- the
    ordinal from ``enumerate(entries, start=1)``, the stamp from ``_stamp`` on the
    row's ``created_at``, the id from the row itself -- and nothing re-read them,
    so a board built from a shorter or reordered run of the ledger could still
    render: every cell would keep its colour, and the axis would quietly relabel
    which cycle each column belongs to.

    A28 binds the shown window length (``min(40, rows)``), every header's run_id,
    its ``_stamp`` and its 1-based global ordinal.  Codes:
    ``A28-index-heat-drift`` and ``A28-index-heat-unreadable``.

    ``heat_counts`` is [tables, headers, values compared, matched, unreadable].
    """
    heat_counts = heat_counts if heat_counts is not None else []
    heat_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        heat_counts[4] += 1
        return
    if '<table class="heat">' not in page:
        heat_counts[4] += 1
        return
    head = page.split('<table class="heat">', 1)[1].split("</thead>", 1)[0]
    heads = re.findall(
        r'<th title="([^"]*)">#(\d+)</th>', head)
    if not heads:
        heat_counts[4] += 1
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    shown = entries[-40:]
    heat_counts[0] = 1
    heat_counts[1] = len(heads)
    out = []
    if len(heads) != len(shown):
        out.append(f"board shows {len(heads)} column(s), the ledger implies {len(shown)}")
    offset = len(entries) - len(shown)
    for k, (title, ordinal) in enumerate(heads):
        heat_counts[2] += 1
        if k >= len(shown):
            continue
        entry = shown[k]
        run_id = str(entry["run_id"])
        stamp = str(entry.get("created_at") or "")
        stamp = stamp[5:16].replace("T", " ") if len(stamp) >= 16 else (stamp or "\u2014")
        want_n = offset + k + 1
        got_title = title.split(" \u00b7 ")[0] if " \u00b7 " in title else title
        got_stamp = title.split(" \u00b7 ", 1)[1] if " \u00b7 " in title else ""
        if got_title == run_id and got_stamp == stamp and int(ordinal) == want_n:
            heat_counts[3] += 1
            continue
        out.append(f"column {k + 1}: board prints #{ordinal} {got_title!r} {got_stamp!r}, "
                   f"the ledger implies #{want_n} {run_id!r} {stamp!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A28-index-heat-drift",
        "benchmarks/results/dashboard/index.html cycle axis disagrees with the "
        "ledger behind it: " + "; ".join(out[:5]), ipath, "")


def check_index_table(rep, paths, table_counts=None):
    """A29: the front board's per-cycle table must be a projection of the ledger.

    ``index.html`` carries the table a reader scrolls to when the strip and the
    heat axis are not enough: one row per cycle, newest first, with ``#``,
    ``cycle``, ``时间``, ``决策``, ``perf_index`` and ``精度``.  ``make_dashboard``
    writes every cell from ``reversed(cycles)`` -- the ordinal from
    ``enumerate(entries, start=1)``, the stamp from ``_stamp``, the decision from
    the row's own field, ``perf_index`` at 3dp and accuracy as ``exact/total`` --
    and no arm read a single cell of it.  A board rebuilt over a shorter run, or
    edited, would keep its shape and its colours while asserting the wrong cycle,
    the wrong verdict or the wrong number for every row it shows.

    A29 binds the row count, the newest-first order, and each row's ordinal,
    run_id, ``_stamp``, ``perf_index`` and accuracy cell.  Codes:
    ``A29-index-table-drift`` and ``A29-index-table-unreadable``.

    ``table_counts`` is [tables, rows, values compared, matched, unreadable].
    """
    table_counts = table_counts if table_counts is not None else []
    table_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        table_counts[4] += 1
        return
    if '<table class="cycles">' not in page:
        table_counts[4] += 1
        return
    body = page.split('<table class="cycles">', 1)[1].split("<tbody>", 1)
    if len(body) != 2:
        table_counts[4] += 1
        return
    body = body[1].split("</tbody>", 1)[0]
    rows = re.findall(r"<tr id=\"cycle-([^\"]+)\"[^>]*>(.*?)</tr>", body, re.S)
    if not rows:
        table_counts[4] += 1
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    table_counts[0] = 1
    table_counts[1] = len(rows)
    table_counts[2] += 1
    if len(rows) == len(entries):
        table_counts[3] += 1
    out = []
    if len(rows) != len(entries):
        out.append(f"board lists {len(rows)} row(s), the ledger holds {len(entries)}")
    for k, (run_id, html_row) in enumerate(rows):
        if k >= len(entries):
            continue
        entry = entries[len(entries) - 1 - k]
        want_id = str(entry["run_id"])
        cells = re.findall(r"<td[^>]*>(.*?)</td>", html_row, re.S)

        def plain(idx):
            if idx >= len(cells):
                return None
            text = re.sub(r"<[^>]+>", "", cells[idx])
            return text.strip()

        stamp = str(entry.get("created_at") or "")
        stamp = stamp[5:16].replace("T", " ") if len(stamp) >= 16 else (stamp or "\u2014")
        perf = _a22_num(entry.get("perf_index"))
        acc = entry.get("accuracy") if isinstance(entry.get("accuracy"), dict) else {}
        exact, total = _a22_num(acc.get("exact")), _a22_num(acc.get("total"))
        want = {
            "ordinal": str(len(entries) - k),
            "run_id": want_id,
            "stamp": stamp,
            "perf_index": "\u2014" if perf is None else f"{perf:.3f}",
            "accuracy": "\u2014" if exact is None else f"{int(exact)}/{int(total or 0)}",
        }
        got = {
            "ordinal": plain(0),
            "run_id": run_id,
            "stamp": plain(2),
            "perf_index": plain(4),
            "accuracy": plain(9),
        }
        for key, want_val in want.items():
            table_counts[2] += 1
            got_val = got[key]
            if got_val == want_val:
                table_counts[3] += 1
            else:
                out.append(f"row {k + 1} ({want_id}) {key}: board prints {got_val!r}, "
                           f"the ledger implies {want_val!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A29-index-table-drift",
        "benchmarks/results/dashboard/index.html per-cycle table disagrees with "
        "the ledger behind it: " + "; ".join(out[:5]), ipath, "")


def _a30_side(entry, case, side, key, alt=None):
    """One side of a metric triple, read the way make_dashboard reads it."""
    metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
    block = metrics.get(case) if isinstance(metrics.get(case), dict) else {}
    half = block.get(side) if isinstance(block.get(side), dict) else {}
    value = _a22_num(half.get(key))
    if value is None and alt is not None:
        value = _a22_num(half.get(alt))
    return value


def check_index_table_ranges(rep, paths, range_counts=None):
    """A30: the per-cycle table's measured cells must be re-derivable too.

    A29 binds the identity and verdict columns of ``index.html``'s cycle table.
    The three cells beside them -- ``B1 tok/s``, ``B8 tok/s`` and ``prefill TTFT``
    -- are the row's measurement, written by ``_range`` as
    ``<muted>baseline</muted> → <span>candidate</span>`` at 2dp (0dp for TTFT) and
    ``—`` when either side is missing.  No arm read them, so a row could keep its
    correct cycle id and verdict while showing a number the ledger never held.

    A30 re-derives each cell from ``metrics.<case>.{baseline,candidate}`` using
    make_dashboard's own number rule.  The row's ``max CV`` and ``原因`` cells stay
    unbound: CV needs the writer's cross-case max and the reason cell is HTML
    -escaped and truncated at 150 chars, and that exception is stated here rather
    than silently skipped.  Codes: ``A30-index-range-drift`` and
    ``A30-index-range-unreadable``.

    ``range_counts`` is [tables, rows, values compared, matched, unreadable].
    """
    range_counts = range_counts if range_counts is not None else []
    range_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        range_counts[4] += 1
        return
    if '<table class="cycles">' not in page:
        range_counts[4] += 1
        return
    body = page.split('<table class="cycles">', 1)[1].split("<tbody>", 1)
    if len(body) != 2:
        range_counts[4] += 1
        return
    body = body[1].split("</tbody>", 1)[0]
    rows = re.findall(r"<tr id=\"cycle-([^\"]+)\"[^>]*>(.*?)</tr>", body, re.S)
    if not rows:
        range_counts[4] += 1
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    range_counts[0] = 1
    range_counts[1] = len(rows)
    out = []
    spec = (("B1 tok/s", "decode_b1", "primary_tok_s", "out_tok_s", 2, 5),
            ("B8 tok/s", "decode_b8", "primary_tok_s", "out_tok_s", 2, 6),
            ("prefill TTFT", "prefill_512", "ttft_p50_ms", None, 0, 7))
    for k, (run_id, html_row) in enumerate(rows):
        if k >= len(entries):
            continue
        entry = entries[len(entries) - 1 - k]
        cells = re.findall(r"<td[^>]*>(.*?)</td>", html_row, re.S)
        for label, case, key, alt, digits, idx in spec:
            range_counts[2] += 1
            if idx >= len(cells):
                out.append(f"row {k + 1} ({run_id}) {label}: cell is missing")
                continue
            got = re.sub(r"<[^>]+>", "", cells[idx]).strip()
            base = _a30_side(entry, case, "baseline", key, alt)
            cand = _a30_side(entry, case, "candidate", key, alt)
            if base is None or cand is None:
                want = "\u2014"
            else:
                want = f"{_a21_fmt(base, digits)} \u2192 {_a21_fmt(cand, digits)}"
            if got == want:
                range_counts[3] += 1
            else:
                out.append(f"row {k + 1} ({run_id}) {label}: board prints {got!r}, "
                           f"the ledger implies {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A30-index-range-drift",
        "benchmarks/results/dashboard/index.html measured cells disagree with the "
        "ledger behind them: " + "; ".join(out[:5]), ipath, "")


def check_index_table_cv_reason(rep, paths, cv_counts=None):
    """A31: the cycle table's last two claims must be re-derivable too.

    A29 bound the row's identity and verdict, A30 its three measured cells.  Two
    cells stayed unbound and are closed here, because both are values the row
    asserts about itself and both are wrong in a way a reader cannot see:

    * ``max CV`` is the writer's *cross-case* maximum -- for every case the larger
      of the baseline and candidate CV, then the max over the three cases -- so it
      cannot be read off any single metric block and no arm recomputed it.
    * ``原因`` carries the row's own ``reason`` twice: HTML-escaped in a ``title``
      attribute as the full text, and as its first 150 characters plus ``…`` in the
      cell body.  A truncated or stale reason is the cycle's argument, restated.

    A31 recomputes the CV maximum with make_dashboard's rule and compares both
    reason renderings after unescaping.  A cycle whose row names no reason must
    print an empty cell.  On today's archive the two reason slots bind vacuously:
    every row stores ``reason`` as "" (the text lives in ``notes``), so the max-CV
    slot is the one carrying signal while the reason slots stand ready for the
    first row that fills one.  Codes: ``A31-index-cv-reason-drift`` and
    ``A31-index-cv-reason-unreadable``.

    ``cv_counts`` is [tables, rows, values compared, matched, unreadable].
    """
    cv_counts = cv_counts if cv_counts is not None else []
    cv_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        cv_counts[4] += 1
        return
    if '<table class="cycles">' not in page:
        cv_counts[4] += 1
        return
    body = page.split('<table class="cycles">', 1)[1].split("<tbody>", 1)
    if len(body) != 2:
        cv_counts[4] += 1
        return
    body = body[1].split("</tbody>", 1)[0]
    rows = re.findall(r"<tr id=\"cycle-([^\"]+)\"[^>]*>(.*?)</tr>", body, re.S)
    if not rows:
        cv_counts[4] += 1
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    cv_counts[0] = 1
    cv_counts[1] = len(rows)
    out = []
    for k, (run_id, html_row) in enumerate(rows):
        if k >= len(entries):
            continue
        entry = entries[len(entries) - 1 - k]
        # Cells are (attributes, inner) pairs: the reason lives in a title attr.
        cells = re.findall(r"<td([^>]*)>(.*?)</td>", html_row, re.S)
        # max CV: the larger side per case, then the max over the cases present.
        cv_max = None
        for case, key in (("decode_b1", "primary_tok_s_cv"),
                          ("decode_b8", "primary_tok_s_cv"),
                          ("prefill_512", "ttft_cv")):
            for side in ("baseline", "candidate"):
                cv = _a30_side(entry, case, side, key)
                if cv is not None:
                    cv_max = cv if cv_max is None else max(cv_max, cv)
        want_cv = "\u2014" if cv_max is None else f"{cv_max * 100:.1f}%"
        want = {"max CV": want_cv}
        got = {}
        if len(cells) > 8:
            got["max CV"] = re.sub(r"<[^>]+>", "", cells[8][1]).strip()
        else:
            got["max CV"] = None
        # reason: title attribute is the full text, the body is 150 chars + …
        reason = str(entry.get("reason") or "").strip()
        if len(cells) > 10:
            attrs, inner = cells[10]
            title = re.search(r'title="([^"]*)"', attrs)
            got["reason"] = _html.unescape(
                re.sub(r"<[^>]+>", "", inner).strip())
            got["reason title"] = (_html.unescape(title.group(1))
                                   if title else None)
        else:
            got["reason"] = got["reason title"] = None
        want["reason"] = (reason[:150] + "\u2026") if len(reason) > 150 else reason
        want["reason title"] = reason
        for label, want_val in want.items():
            cv_counts[2] += 1
            got_val = got[label]
            if got_val == want_val:
                cv_counts[3] += 1
            else:
                if label == "reason" or label == "reason title":
                    out.append(f"row {k + 1} ({run_id}) {label}: board prints "
                               f"{(got_val or '')[:60]!r}, the ledger implies "
                               f"{(want_val or '')[:60]!r}")
                else:
                    out.append(f"row {k + 1} ({run_id}) {label}: board prints "
                               f"{got_val!r}, the ledger implies {want_val!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A31-index-cv-reason-drift",
        "benchmarks/results/dashboard/index.html max-CV and reason cells disagree "
        "with the ledger behind them: " + "; ".join(out[:5]), ipath, "")

def _a32_case(entry, case):
    """The heat cell's (ratio, baseline, candidate) triple, as make_dashboard reads it."""
    metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
    block = metrics.get(case) if isinstance(metrics.get(case), dict) else {}
    base = block.get("baseline") if isinstance(block.get("baseline"), dict) else {}
    cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
    if case == "prefill_512":
        low = _a22_num(base.get("ttft_p50_ms"))
        high = _a22_num(cand.get("ttft_p50_ms"))
        ratio = _a22_num(block.get("ratio_ttft_base_over_candidate"))
        if ratio is None and low and high:
            ratio = low / high
        return ratio, low, high
    low = _a22_num(base.get("primary_tok_s")) or _a22_num(base.get("out_tok_s"))
    high = _a22_num(cand.get("primary_tok_s")) or _a22_num(cand.get("out_tok_s"))
    return _a22_num(block.get("ratio_tok_s")), low, high


CASE_LABELS = {"decode_b1": "B1 decode", "decode_b8": "B8 decode",
               "prefill_512": "prefill 512 TTFT"}


def check_index_heat_cells(rep, paths, cell_counts=None):
    """A32: the heat table's coloured cells must restate the ledger's triples.

    A28 bound the axis above the heat table -- the column ordinals, ids and
    stamps.  The body underneath is the board's actual comparison: one row per
    case, one coloured cell per cycle, each carrying the ratio at 2dp and a
    ``data-tip`` that restates the metric pair
    (``#n <run_id> \u00b7 <case> \u00b7 <base> \u2192 <candidate>``).
    ``make_dashboard`` builds the tip from raw floats including ``None`` for a
    cycle that measured nothing, so the tip is a claim about the row; nothing read
    it.  A rewritten ratio or a tip left over from a different row kept its colour
    and still read as the comparison.  The trailing decision-dot row is skipped:
    its claim is a colour and a label, not a number.

    Codes: ``A32-index-heat-cell-drift`` and ``A32-index-heat-cell-unreadable``.

    ``cell_counts`` is [tables, cells, values compared, matched, unreadable].
    """
    cell_counts = cell_counts if cell_counts is not None else []
    cell_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        cell_counts[4] += 1
        return
    if '<table class="heat">' not in page:
        cell_counts[4] += 1
        return
    table = page.split('<table class="heat">', 1)[1].split("</table>", 1)[0]
    if "<tbody>" not in table:
        cell_counts[4] += 1
        return
    body = table.split("<tbody>", 1)[1]
    rows = re.findall(r"<tr>(.*?)</tr>", body, re.S)
    case_rows = []
    for html_row in rows:
        head = re.search(r'<th class="rowhead">([^<]*)</th>', html_row)
        if head and head.group(1) in CASE_LABELS.values():
            case_rows.append((head.group(1), html_row))
    if not case_rows:
        cell_counts[4] += 1
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    shown = entries[-40:]
    label_to_case = {v: k for k, v in CASE_LABELS.items()}
    cell_counts[0] = 1
    out = []
    for label, html_row in case_rows:
        case = label_to_case[label]
        cells = re.findall(r'<td[^>]*data-tip="([^"]*)"[^>]*>(.*?)</td>', html_row, re.S)
        for k, (tip, inner) in enumerate(cells):
            if k >= len(shown):
                continue
            entry = shown[k]
            cell_counts[1] += 1
            ratio, low, high = _a32_case(entry, case)
            want_text = "\u2014" if ratio is None else f"{ratio:.2f}"
            got_text = re.sub(r"<[^>]+>", "", inner).strip()
            n = len(entries) - len(shown) + k + 1
            want_tip = (f"#{n} {entry['run_id']} \u00b7 {label} \u00b7 "
                        f"{low} \u2192 {high}")
            for what, got, want in (("ratio", got_text, want_text),
                                    ("tip", _html.unescape(tip), want_tip)):
                cell_counts[2] += 1
                if got == want:
                    cell_counts[3] += 1
                else:
                    out.append(f"{case} column {k + 1} {what}: board prints {got!r}, "
                               f"the ledger implies {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A32-index-heat-cell-drift",
        "benchmarks/results/dashboard/index.html heat cells disagree with the "
        "ledger behind them: " + "; ".join(out[:5]), ipath, "")

A33_GATE = 1.03


def check_dashboard_chain(rep, paths, chain_counts=None):
    """A33: dashboard.json's per-row cumulative chain is a product of its own rows.

    ``summary.cumulative`` is the release's headline -- "11 versions multiplied,
    2.84x" -- and ``check_release_state.py`` reads it as the release's account of
    itself.  A22 ties that one number to the newest frozen bundle, so the endpoint
    has a witness.  The 425 per-row ``cumulative`` cells that produce it did not:
    each row states "this is the chain after me", ``n`` states "this is my
    position", and ``perf_ok`` states "this row cleared the bar", all written by
    ``build_model`` in one pass.

    The chain is checked without re-implementing ``accepted_cycle`` -- a copy of
    the writer's predicate would witness only that the copy still matches it.
    Each step must be either no change or exactly ``previous * perf_index``, and
    a step that multiplies must be a row whose ``decision`` says accepted.  That
    is what the chain *means*: some subset of the rows, all of them accepted,
    multiplied in board order.  A chain carried over from another ledger, a row
    multiplied twice, or an unaccepted row folded in breaks it; the endpoint
    stays reachable either way.  ``perf_ok`` is the same row's claim about the
    bar, re-derived at the writer's 1.03.

    Codes: ``A33-dashboard-chain-drift`` and ``A33-dashboard-chain-unreadable``.

    ``chain_counts`` is [boards, rows, values, matched, unreadable].
    """
    chain_counts = chain_counts if chain_counts is not None else []
    chain_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    bpath = os.path.join(repo, "benchmarks", "results", "dashboard", "dashboard.json")
    if not os.path.exists(bpath):
        return
    try:
        with open(bpath, encoding="utf-8") as f:
            board = json.load(f)
    except (OSError, ValueError):
        chain_counts[4] += 1
        return
    rows = board.get("cycles") if isinstance(board, dict) else None
    if not isinstance(rows, list) or not rows:
        chain_counts[4] += 1
        return
    chain_counts[0] = 1
    out = []
    previous = 1.0
    for position, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            chain_counts[4] += 1
            continue
        chain_counts[1] += 1
        run_id = row.get("run_id")
        got = row.get("cumulative")
        perf_index = _a22_num(row.get("perf_index"))
        step = 1.0
        if perf_index is not None:
            step = perf_index
        # Which of the two legitimate continuations does this row claim?
        if got == previous:
            want = previous
        elif perf_index is not None and got == previous * perf_index:
            want = previous * perf_index
            if str(row.get("decision") or "") != "accepted":
                out.append(f"{run_id}: the chain multiplies by {perf_index!r} but the "
                           f"row's decision is {row.get('decision')!r}, not 'accepted'")
        else:
            want = previous if perf_index is None else previous * perf_index
            out.append(f"{run_id}: cumulative is {got!r}; the row above implies "
                       f"{previous!r} and this row's perf_index implies "
                       f"{previous!r} or {previous * perf_index!r}"
                       if perf_index is not None else
                       f"{run_id}: cumulative is {got!r}; the row above implies {previous!r}")
        for what, value, expected in (("n", row.get("n"), position),
                                      ("cumulative", got, want),
                                      ("perf_ok", row.get("perf_ok"),
                                       perf_index is not None and perf_index >= A33_GATE)):
            chain_counts[2] += 1
            if value == expected:
                chain_counts[3] += 1
            elif what != "cumulative" or got == want:
                out.append(f"{run_id}: {what} is {value!r}, the board's own rows imply "
                           f"{expected!r}")
        previous = got if isinstance(got, (int, float)) else previous
    summary = board.get("summary") if isinstance(board.get("summary"), dict) else {}
    final = rows[-1].get("cumulative") if isinstance(rows[-1], dict) else None
    chain_counts[2] += 1
    if summary.get("cumulative") == final:
        chain_counts[3] += 1
    else:
        out.append(f"summary.cumulative is {summary.get('cumulative')!r} but the last "
                   f"row ends the chain at {final!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A33-dashboard-chain-drift",
        "benchmarks/results/dashboard/dashboard.json's cumulative chain disagrees "
        "with its own rows: " + "; ".join(out[:5]), bpath, "")

def _a34_delta(now, before):
    """The board's own delta text, '%+.1f%% vs #1', or '' when either side is null."""
    if not now or not before:
        return ""
    return f"{(now / before - 1.0) * 100:+.1f}% vs #1"


def check_dashboard_summary(rep, paths, summary_counts=None):
    """A34: dashboard.json's summary names the row it summarises, and how far it came.

    ``build_model`` picks ``measured`` by walking the board backwards to the newest
    row where *any* case has a candidate value -- a different row from the newest
    row, and from the newest accepted one -- then quotes that row's ``perf_index``,
    its ``run_id``, its three candidate values, and three deltas computed against
    the *first* row in board order (``+198.9% vs #1``).  A22 binds the summary's
    counts and A27 the KPI cells above them, but nothing re-derived which row the
    summary was speaking about or the deltas it reports: a board summarising its
    previous publish would still look complete, and the delta text is the page's
    only claim about how far the release has travelled.

    A34 re-walks the board for ``measured`` with the writer's rule, ties
    ``latest_cycle``/``latest_perf_index``/``b1``/``b8``/``prefill_ms`` to that row,
    and recomputes each delta at the writer's ``%+.1f%% vs #1`` against the board's
    own first row -- an empty string when either side is unmeasured.
    Codes: ``A34-dashboard-summary-drift`` and ``A34-dashboard-summary-unreadable``.

    ``summary_counts`` is [boards, values, matched, unreadable].
    """
    summary_counts = summary_counts if summary_counts is not None else []
    summary_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    bpath = os.path.join(repo, "benchmarks", "results", "dashboard", "dashboard.json")
    if not os.path.exists(bpath):
        return
    try:
        with open(bpath, encoding="utf-8") as f:
            board = json.load(f)
    except (OSError, ValueError):
        summary_counts[3] += 1
        return
    rows = board.get("cycles") if isinstance(board, dict) else None
    summary = board.get("summary") if isinstance(board, dict) else None
    if not isinstance(rows, list) or not rows or not isinstance(summary, dict):
        summary_counts[3] += 1
        return
    summary_counts[0] = 1
    measured = None
    for row in reversed(rows):
        if not isinstance(row, dict):
            continue
        if any(_a22_num(row.get(key)) is not None
               for key in ("b1", "b8", "prefill_ms")):
            measured = row
            break
    first = rows[0] if isinstance(rows[0], dict) else {}
    out = []
    wants = [("latest_cycle", measured.get("run_id") if measured else None),
             ("latest_perf_index", measured.get("perf_index") if measured else None)]
    for key, delta_key in (("b1", "b1_delta"), ("b8", "b8_delta"),
                           ("prefill_ms", "prefill_delta")):
        now = measured.get(key) if measured else None
        before = first.get(key)
        wants.append((key, now))
        wants.append((delta_key, _a34_delta(now, before)))
    for key, want in wants:
        summary_counts[1] += 1
        got = summary.get(key)
        if got == want:
            summary_counts[2] += 1
        else:
            where = (f"row {measured.get('run_id')!r}" if measured and key in
                     ("latest_cycle", "latest_perf_index") else "the board's own rows")
            out.append(f"summary.{key} is {got!r}; {where} imply {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A34-dashboard-summary-drift",
        "benchmarks/results/dashboard/dashboard.json's summary disagrees with the "
        "row it summarises: " + "; ".join(out[:5]), bpath, "")

A35_LABELS = {
    "accepted": "\u5408\u5165",
    "rejected": "\u5426\u51b3",
    "inconclusive": "\u4e0d\u786e\u5b9a",
    "timeout": "\u8d85\u65f6",
    "skipped": "\u8df3\u8fc7",
}

A35_CHIP = re.compile(
    r'<a class="chip ([^"]*)" href="([^"]*)" data-tip="([^"]*)" style="[^"]*">'
    r"<b>([^<]*)</b><span>([^<]*)</span></a>")


def check_index_timeline(rep, paths, timeline_counts=None):
    """A35: the timeline chips are one pass over the ledger, newest first, and link home.

    ``make_dashboard._timeline`` renders the whole history as a strip of chips,
    one per cycle, ``reversed(cycles)``.  Each chip is a link: its ``href`` is
    ``#cycle-<run_id>`` and the row it points at is the only place the cycle's
    numbers live -- the panel header promises "click to jump to the detail row".
    The chip's own text is the cycle name and its perf_index at 3dp, and its
    ``data-tip`` restates the ordinal, the run_id, the decision label and the
    same perf_index.

    A29 binds the table's rows and A28 the heat table's axis; nothing read the
    strip between them.  A chip pointing at a renamed or dropped row is a dead
    link the reader only discovers by clicking, and a stale strip still renders
    as a timeline.  A35 walks the strip in the writer's order, requires one chip
    per ledger row, binds the class, the href, the id the href names, the two
    text runs and the tip, and re-derives the label from the row's decision.
    Codes: ``A35-index-timeline-drift`` and ``A35-index-timeline-unreadable``.

    ``timeline_counts`` is [pages, chips, values compared, matched, unreadable].
    """
    timeline_counts = timeline_counts if timeline_counts is not None else []
    timeline_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        timeline_counts[4] += 1
        return
    if '<div class="chips">' not in page:
        timeline_counts[4] += 1
        return
    strip = page.split('<div class="chips">', 1)[1].split("</div>", 1)[0]
    chips = A35_CHIP.findall(strip)
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    defined = set(re.findall(r'id="([^"]+)"', page))
    timeline_counts[0] = 1
    timeline_counts[1] = len(chips)
    out = []
    if len(chips) != len(entries):
        out.append(f"the strip has {len(chips)} chip(s) for {len(entries)} ledger row(s)")
    for position, chip in enumerate(chips):
        css, href, tip, name, perf_text = chip
        if position >= len(entries):
            break
        entry = entries[len(entries) - 1 - position]
        run_id = str(entry["run_id"])
        decision = str(entry.get("decision") or "unknown")
        label = A35_LABELS.get(decision, decision)
        index = _a22_num(entry.get("perf_index"))
        perf = "\u2014" if index is None else f"{index:.3f}"
        href = _html.unescape(href)
        want_href = f"#cycle-{run_id}"
        for what, got, want in (
                ("class", css, decision),
                ("href", href, want_href),
                ("id", want_href[1:] in defined, True),
                ("name", _html.unescape(name), run_id),
                ("perf", _html.unescape(perf_text), perf),
                ("tip", _html.unescape(tip),
                 f"#{len(entries) - position} {run_id} \u00b7 {label} \u00b7 "
                 f"perf_index {perf}")):
            timeline_counts[2] += 1
            if got == want:
                timeline_counts[3] += 1
            else:
                out.append(f"chip {position + 1} ({run_id}) {what}: board prints "
                           f"{got!r}, the ledger implies {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A35-index-timeline-drift",
        "benchmarks/results/dashboard/index.html's timeline strip disagrees with the "
        "ledger behind it: " + "; ".join(out[:5]), ipath, "")


A36_QUOTE = re.compile(r"(\d\.\d{2})\u00d7")
A36_CI = re.compile(r"95% CI\s*(\d\.\d{2})\s*[\u2013\u2014~\-]\s*(\d\.\d{2})")
A36_GATE = re.compile(r"gates/(\d{6})")


def check_endpoint_claim(rep, counts=None, root=None):
    """A36: the endpoint sentence above the trend table is bound to its measurement.

    ``CHAIN_NOTE`` tells the reader the 8-version chain product is not an
    end-to-end number, and offers gate ``204001`` as the one run that measured
    the base against the tip.  That sentence is prose: a reader has no way to
    tell whether 2.01x and the 1.90-2.11 interval still describe the run they
    cite.  ``tests/test_chain_label.py`` re-asserts the same literals, so it
    pins the note to itself.  This arm reads the rendered ``PERF_TREND.md``
    line, the gate's own ``endpoint_ab.comparison.json`` and the record's
    ``endpoint_ab`` block, and requires the three to agree: the quoted ratio
    rounds from the measured ``perf_index`` (not from the record's restatement
    of it), the interval is the record's ``ci95`` rounded the way the note
    rounds, the interval brackets the measurement, and the gate the sentence
    names exists, is a gate comparison, and measured the commit the record
    says it did.

    ``counts`` is [documents, values compared, matched, unreadable].
    """
    counts = counts if counts is not None else []
    counts[:] = [0, 0, 0, 0]
    base = root if root is not None else ROOT
    trend = os.path.join(base, "benchmarks", "results", "PERF_TREND.md")
    if not os.path.exists(trend):
        return
    with open(trend, "r", encoding="utf-8") as fh:
        lines = [ln for ln in fh.read().splitlines() if "\u7aef\u70b9\u5b9e\u6d4b" in ln]
    if not lines:
        return
    note = lines[0]
    counts[0] += 1
    quoted = A36_QUOTE.findall(note)
    interval = A36_CI.search(note)
    gate_id = A36_GATE.search(note)
    out = []
    if not quoted or interval is None or gate_id is None:
        counts[3] += 1
        add(rep, "dashboard", "ERROR", "A36-endpoint-claim-unreadable",
            "PERF_TREND.md's endpoint sentence no longer states a ratio, a 95% "
            "interval and the gate it comes from, so nothing below can be "
            "checked against it: " + note[:180], trend, "")
        return
    gdir = os.path.join(base, "benchmarks", "results", "gates", gate_id.group(1))
    cmp_path = os.path.join(gdir, "endpoint_ab.comparison.json")
    rec_path = os.path.join(gdir, "no_gate.json")
    payload = record = None
    try:
        with open(cmp_path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        counts[0] += 1
    except Exception:
        counts[3] += 1
        out.append(f"gates/{gate_id.group(1)}/endpoint_ab.comparison.json is "
                   f"unreadable or absent, so the sentence's own citation cannot "
                   f"be audited")
    try:
        with open(rec_path, "r", encoding="utf-8") as fh:
            record = (json.load(fh) or {}).get("endpoint_ab") or {}
        counts[0] += 1
    except Exception:
        counts[3] += 1
        out.append(f"gates/{gate_id.group(1)}/no_gate.json has no readable "
                   f"endpoint_ab block")
    if payload is None or not record:
        add(rep, "dashboard", "ERROR", "A36-endpoint-claim-unreadable",
            "PERF_TREND.md's endpoint sentence cites evidence that is not there: "
            + "; ".join(out[:3]), trend, "")
        return
    measured = _a22_num(payload.get("perf_index"))
    stated = _a22_num(record.get("chain_ratio"))
    ci = record.get("ci95") or []
    lo = _a22_num(ci[0]) if len(ci) > 0 else None
    hi = _a22_num(ci[1]) if len(ci) > 1 else None
    want_ratio = f"{measured:.2f}" if measured is not None else None
    want_lo = f"{lo:.2f}" if lo is not None else None
    want_hi = f"{hi:.2f}" if hi is not None else None
    checks = [
        ("ratio", quoted[0], want_ratio,
         f"the note quotes {quoted[0]}x but gates/{gate_id.group(1)} measured "
         f"perf_index {measured!r}"),
        ("lo", interval.group(1), want_lo,
         f"the note quotes a lower bound of {interval.group(1)} but the record's "
         f"ci95 starts at {lo!r}"),
        ("hi", interval.group(2), want_hi,
         f"the note quotes an upper bound of {interval.group(2)} but the record's "
         f"ci95 ends at {hi!r}"),
        ("brackets", True,
         bool(measured is not None and lo is not None and hi is not None
              and lo < measured < hi),
         f"gates/{gate_id.group(1)}'s measured perf_index {measured!r} is not "
         f"inside its own ci95 {ci!r}"),
        ("restated", f"{stated:.3f}" if stated is not None else None,
         f"{measured:.3f}" if measured is not None else None,
         f"the record's endpoint_ab.chain_ratio restates {stated!r} but the "
         f"comparison file measured {measured!r}"),
        ("kind", str(payload.get("kind") or ""), "gate_comparison",
         f"gates/{gate_id.group(1)}/endpoint_ab.comparison.json is not a gate "
         f"comparison"),
    ]
    candidate = (record.get("candidate_sha") or "").strip()
    seen = ((payload.get("candidate") or {}).get("sha") or "").strip()
    checks.append(("candidate", seen[:12], candidate[:12],
                   f"the record says the endpoint gate measured {candidate[:12]!r} "
                   f"but its comparison file measured {seen[:12]!r}"))
    for what, got, want, msg in checks:
        counts[1] += 1
        if got == want:
            counts[2] += 1
        else:
            out.append(f"{what}: {msg}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A36-endpoint-claim-drift",
        "PERF_TREND.md's endpoint sentence no longer matches the run it cites: "
        + "; ".join(out[:5]), trend, "")


A37_DOT = re.compile(
    r'<span class="mini-dot" style="--c:([^"]*)" title="([^"]*)"')
A37_CHIP = re.compile(
    r'<a class="chip [^"]*" href="[^"]*" data-tip="[^"]*" style="--c:([^"]*)">'
    r"<b>([^<]*)</b>")


def check_index_heat_decisions(rep, paths, dot_counts=None):
    """A37: the heat table's decision row is bound to the decisions it colours.

    ``_heatmap`` renders the last 40 cycles as three ratio rows plus a trailing
    row of one dot per cycle, each carrying the decision's colour and its label
    as a ``title``.  A28 binds the axis, A32 every ratio cell; the dot row was
    left as "a colour and a label, not a number", so a row that was re-decided,
    or a decision that lost its palette entry and fell back to neutral grey,
    still renders as a decision row.  The point of the row is that a reader
    reads a decision off it, which is exactly a claim about the ledger.

    A37 takes the dot row in the writer's order (the same newest-40 window the
    axis and the ratio rows cover), requires one dot per axis column, and binds
    each dot's ``title`` to the label the ledger's ``decision`` implies and its
    colour to the colour the page's own timeline chip uses for that same
    ``run_id``.  That second half needs no palette: it only asks the page to
    agree with itself about which colour stands for which decision.

    ``dot_counts`` is [pages, cells, values compared, matched, unreadable].
    """
    dot_counts = dot_counts if dot_counts is not None else []
    dot_counts[:] = [0, 0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    ipath = os.path.join(repo, "benchmarks", "results", "dashboard", "index.html")
    if not os.path.exists(ipath):
        return
    try:
        with open(ipath, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        dot_counts[4] += 1
        return
    if '<table class="heat">' not in page:
        return
    heat = page.split('<table class="heat">', 1)[1].split("</table>", 1)[0]
    thead = heat.split("</thead>", 1)[0]
    columns = len(re.findall(r'<th title="', thead))
    body = heat.split("<tbody>", 1)[1] if "<tbody>" in heat else heat
    tail = [tr for tr in body.split("</tr>") if 'class="rowhead">\u51b3\u7b56</th>' in tr]
    if not tail:
        dot_counts[4] += 1
        return
    dots = A37_DOT.findall(tail[-1])
    dot_counts[0] = 1
    dot_counts[1] = len(dots)
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    # The chip's colour is its ``style``; A35_CHIP does not capture it, so the
    # raw anchors are read again here rather than re-matching the stripped list.
    chip_colour = {}
    if '<div class="chips">' in page:
        strip = page.split('<div class="chips">', 1)[1].split("</div>", 1)[0]
        for colour, name in A37_CHIP.findall(strip):
            chip_colour[_html.unescape(name)] = colour
    out = []
    if columns and len(dots) != columns:
        out.append(f"the decision row has {len(dots)} dot(s) for {columns} axis "
                   f"column(s), so some cycle is drawn with no decision or the "
                   f"window and the axis disagree")
    window = entries[len(entries) - len(dots):] if len(dots) <= len(entries) else entries
    dot_counts[2] += 2
    if len(dots) == columns:
        dot_counts[3] += 1
    if len(window) == len(dots):
        dot_counts[3] += 1
    for position, (colour, title) in enumerate(dots):
        if position >= len(window):
            break
        entry = window[position]
        run_id = str(entry["run_id"])
        decision = str(entry.get("decision") or "unknown")
        want_title = A35_LABELS.get(decision, decision)
        for what, got, want, msg in (
                ("label", _html.unescape(title), want_title,
                 f"dot {position + 1} ({run_id}) is titled {_html.unescape(title)!r} "
                 f"but the ledger says the cycle is {decision!r}"),
                ("colour", colour, chip_colour.get(run_id),
                 f"dot {position + 1} ({run_id}) is drawn {colour!r} while the "
                 f"page's own chip for that cycle is {chip_colour.get(run_id)!r}")):
            dot_counts[2] += 1
            if got == want:
                dot_counts[3] += 1
            else:
                out.append(msg)
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A37-index-heat-decision-drift",
        "benchmarks/results/dashboard/index.html's heat decision row disagrees with "
        "the ledger or with the page's own chips: " + "; ".join(out[:5]), ipath, "")


def check_live_cycles_chain(rep, paths, livechain_counts=None):
    """A38: the live bundle's per-cycle chain and stamps agree with the board.

    A25 compares the ``live-cycles-data.js`` payload with the ledger field by
    field, but stops at the numbers a row *carries*: ``perf_index``, the case
    values, accuracy and the identifiers.  Three fields it never reads are the
    ones the live page navigates by.  ``cumulative`` is a second, independent
    computation of the release chain -- the static board derives the same
    figure in ``build_model`` and A33 re-derives it there -- so the two
    artifacts can disagree about what the archive multiplies to while each is
    internally coherent.  ``accepted`` is a boolean that restates ``decision``
    and can be left behind when a row is re-decided.  ``stamp`` is the
    ``MM-DD HH:MM`` the page labels a cycle with, formatted from ``created_at``.

    A38 reads the same payload and the board's ``dashboard.json``, and binds,
    per cycle, ``accepted`` to ``decision == "accepted"``, ``stamp`` to
    ``created_at[5:16]``, and ``cumulative`` to the figure the board prints for
    that same ``run_id``.  Codes: ``A38-live-chain-drift`` and
    ``A38-live-chain-unreadable``.

    ``livechain_counts`` is [bundles, values compared, matched, unreadable].
    """
    livechain_counts = livechain_counts if livechain_counts is not None else []
    livechain_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    dpath = os.path.join(repo, "benchmarks", "results", "dashboard",
                         "live-cycles-data.js")
    bpath = os.path.join(repo, "benchmarks", "results", "dashboard",
                         "dashboard.json")
    if not os.path.exists(dpath) or not os.path.exists(bpath):
        return
    try:
        with open(dpath, encoding="utf-8") as f:
            text = f.read()
        with open(bpath, encoding="utf-8") as f:
            board = json.load(f)
    except (OSError, ValueError):
        livechain_counts[3] += 1
        return
    start = text.find("window.__CYCLES__")
    if start < 0:
        livechain_counts[3] += 1
        return
    start = text.find("{", start)
    if start < 0:
        livechain_counts[3] += 1
        return
    body = text[start:].rstrip()
    while body.endswith(";"):
        body = body[:-1].rstrip()
    try:
        payload = json.loads(body)
    except ValueError:
        livechain_counts[3] += 1
        return
    rows = payload.get("cycles") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        livechain_counts[3] += 1
        return
    known = {}
    for row in (board.get("cycles") or []) if isinstance(board, dict) else []:
        if isinstance(row, dict) and row.get("run_id"):
            known[str(row["run_id"])] = row
    livechain_counts[0] = 1
    out = []
    for row in rows:
        if not isinstance(row, dict):
            livechain_counts[3] += 1
            continue
        rid = str(row.get("run_id") or "")
        decision = str(row.get("decision") or "unknown")
        accepted = row.get("accepted")
        livechain_counts[1] += 1
        if accepted is (decision == "accepted"):
            livechain_counts[2] += 1
        else:
            out.append(f"{rid}.accepted prints {accepted!r} while the same row's "
                       f"decision is {decision!r}")
        created = str(row.get("created_at") or "")
        want_stamp = created[5:16].replace("T", " ") if len(created) >= 16 else ""
        livechain_counts[1] += 1
        if str(row.get("stamp") or "") == want_stamp:
            livechain_counts[2] += 1
        else:
            out.append(f"{rid}.stamp prints {row.get('stamp')!r} but created_at "
                       f"{created!r} labels the cycle {want_stamp!r}")
        board_row = known.get(rid)
        if board_row is None:
            livechain_counts[1] += 1
            out.append(f"{rid} is in the live bundle but the board has no row for it")
            continue
        got = _a22_num(row.get("cumulative"))
        want = _a22_num(board_row.get("cumulative"))
        livechain_counts[1] += 1
        if (got is None and want is None) or (
                got is not None and want is not None
                and abs(got - want) <= 1e-9 * max(1.0, abs(want))):
            livechain_counts[2] += 1
        else:
            out.append(f"{rid}.cumulative: the live bundle prints {got!r}, the "
                       f"board prints {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A38-live-chain-drift",
        "benchmarks/results/dashboard/live-cycles-data.js disagrees with the board "
        "about the chain, the decisions or the stamps it publishes: "
        + "; ".join(out[:5]), dpath, "")


def check_version_trend(rep, paths, vtrend_counts=None):
    """A39: each frozen version's ``trend.json`` must be the archive prefix it froze.

    ``version_snapshot.py`` writes, beside the manifest, a ``trend.json``: the
    ledger as it stood at the cut, one point per cycle with the running
    ``cumulative``, plus the scalars the version README quotes.  A13 binds the
    manifest's copied scalars, the case triples and the README's numbers; its
    ``A13_UNOWNED_FILES`` says outright that ``trend.json`` and
    ``dashboard.html`` are never opened by any arm.  ``trend.json`` is the one
    that carries numbers: a reader comparing two versions' curves is reading a
    document nothing re-derives, so a snapshot taken after a re-decision, or one
    whose chain was accumulated with a different rule, still draws a curve.

    A39 walks every ``versions/vNNN`` bundle, requires ``points`` to be the
    ledger's first ``manifest["cycle"]`` rows in the writer's order, binds each
    point's ``run_id``/``created_at``/``decision``/``perf_index`` to that row and
    its ``cumulative`` to the chain the checker re-accumulates over those same
    points (a row multiplies only when it was accepted), and binds the bundle's
    ``gate``, ``this_version_perf_index`` and ``cumulative`` to the bar and to
    the manifest it sits beside.  Codes: ``A39-version-trend-drift`` and
    ``A39-version-trend-unreadable``.

    ``vtrend_counts`` is [bundles, values compared, matched, unreadable].
    """
    vtrend_counts = vtrend_counts if vtrend_counts is not None else []
    vtrend_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    vroot = versions_root(paths)
    if vroot is None or not os.path.isdir(vroot):
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    out = []
    for version in sorted(os.listdir(vroot)):
        vdir = os.path.join(vroot, version)
        man_path = os.path.join(vdir, "manifest.json")
        tr_path = os.path.join(vdir, "trend.json")
        if not os.path.isdir(vdir) or not os.path.exists(tr_path):
            continue
        if not os.path.exists(man_path):
            vtrend_counts[3] += 1
            out.append(f"{version}: no manifest beside its trend.json")
            continue
        try:
            with open(tr_path, encoding="utf-8") as f:
                trend = json.load(f)
        except (OSError, ValueError):
            vtrend_counts[3] += 1
            out.append(f"{version}: trend.json will not parse")
            continue
        try:
            with open(man_path, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            # A13 already names a manifest that will not parse; the trend beside it
            # cannot be judged without the prefix the manifest states.
            vtrend_counts[3] += 1
            continue
        if not isinstance(trend, dict):
            vtrend_counts[3] += 1
            out.append(f"{version}: trend.json is not an object")
            continue
        if not isinstance(manifest, dict):
            vtrend_counts[3] += 1
            continue
        points = trend.get("points")
        if not isinstance(points, list):
            vtrend_counts[3] += 1
            out.append(f"{version}: trend.json has no points list")
            continue
        vtrend_counts[0] += 1
        cut = _a22_num(manifest.get("cycle"))
        if cut is None:
            # A manifest that no longer states how many cycles it froze cannot say
            # which prefix its trend claims to be; A13 owns the manifest's own
            # readability, so this bundle is counted unreadable rather than accused.
            vtrend_counts[3] += 1
            continue
        vtrend_counts[1] += 1
        if len(points) == int(cut):
            vtrend_counts[2] += 1
        else:
            out.append(f"{version}: trend.json holds {len(points)} point(s) but the "
                       f"manifest froze the archive at cycle {manifest.get('cycle')!r}")
        vtrend_counts[1] += 1
        if _a22_num(trend.get("gate")) == BAR:
            vtrend_counts[2] += 1
        else:
            out.append(f"{version}: trend.json gate is {trend.get('gate')!r}, the "
                       f"archived bar is {BAR!r}")
        by_run = {str(e["run_id"]): e for e in entries}
        anchor = by_run.get(str(manifest.get("run_id") or ""))
        if anchor is None:
            vtrend_counts[3] += 1
            continue
        # The version's headline index is the row the manifest names, not the
        # manifest's own copy of it -- A13 already binds that copy, and reading it
        # here would report the same edit twice under two ids.
        got = _a22_num(trend.get("this_version_perf_index"))
        want = _a22_num(anchor.get("perf_index"))
        vtrend_counts[1] += 1
        if (got is None and want is None) or (
                got is not None and want is not None
                and abs(got - want) <= 1e-9 * max(1.0, abs(want))):
            vtrend_counts[2] += 1
        else:
            out.append(f"{version}: trend.json this_version_perf_index is {got!r}, "
                       f"row {anchor['run_id']} says {want!r}")
        unbound = [p for p in points
                   if not isinstance(p, dict) or str(p.get("run_id") or "") not in by_run]
        if unbound:
            # A bundle copied into a partial checkout (or frozen when its prefix
            # included rows this archive no longer holds) cannot be judged: the
            # chain cannot be re-accumulated and the point's row cannot be named.
            # Counting it unreadable is the honest answer; inventing a mismatch by
            # comparing against whatever row happens to sit at that position is not.
            vtrend_counts[3] += 1
            continue
        chain = 1.0
        for index, point in enumerate(points):
            entry = by_run[str(point.get("run_id") or "")]
            rid = str(entry["run_id"])
            for field in ("run_id", "created_at", "decision"):
                got = str(point.get(field) or "") if isinstance(point, dict) else ""
                vtrend_counts[1] += 1
                if got == str(entry.get(field) or ""):
                    vtrend_counts[2] += 1
                else:
                    out.append(f"{version}: point {index + 1} {field} is {got!r}, "
                               f"row {rid} says {entry.get(field)!r}")
            index_perf = _a22_num(entry.get("perf_index"))
            if str(entry.get("decision")) == "accepted" and index_perf:
                chain *= index_perf
            got = _a22_num(point.get("perf_index")) if isinstance(point, dict) else None
            want = index_perf
            vtrend_counts[1] += 1
            if (got is None and want is None) or (
                    got is not None and want is not None
                    and abs(got - want) <= 1e-9 * max(1.0, abs(want))):
                vtrend_counts[2] += 1
            else:
                out.append(f"{version}: point {index + 1} ({rid}) perf_index is "
                           f"{got!r}, the row says {want!r}")
            got = _a22_num(point.get("cumulative")) if isinstance(point, dict) else None
            vtrend_counts[1] += 1
            if got is not None and abs(got - chain) <= 1e-9 * max(1.0, abs(chain)):
                vtrend_counts[2] += 1
            else:
                out.append(f"{version}: point {index + 1} ({rid}) cumulative is "
                           f"{got!r}, the accepted points re-accumulate to {chain!r}")
        got = _a22_num(trend.get("cumulative"))
        vtrend_counts[1] += 1
        if got is not None and abs(got - chain) <= 1e-9 * max(1.0, abs(chain)):
            vtrend_counts[2] += 1
        else:
            out.append(f"{version}: trend.json cumulative is {got!r}, the accepted "
                       f"points re-accumulate to {chain!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A39-version-trend-drift",
        "a frozen version's trend.json is not the archive prefix it froze: "
        + "; ".join(out[:5]), vroot, "")


def _snapshot_copies_row(manifest, row):
    """True when the manifest still restates the row, so its README may be read."""
    if str(manifest.get("created_at") or "") != str(row.get("created_at") or ""):
        return False
    got, want = _a22_num(manifest.get("perf_index")), _a22_num(row.get("perf_index"))
    if got is None or want is None or abs(got - want) > 1e-9 * max(1.0, abs(want)):
        return False
    cand = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
    base = row.get("baseline") if isinstance(row.get("baseline"), dict) else {}
    for key, blob in (("candidate_sha", cand), ("baseline_sha", base)):
        sha = manifest.get(key)
        if isinstance(sha, str) and sha and isinstance(blob.get("sha"), str):
            if blob["sha"][:len(sha)] != sha:
                return False
    mcases = manifest.get("cases") if isinstance(manifest.get("cases"), dict) else {}
    rcases = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    for key, field in (("decode_b1", "primary_tok_s"), ("decode_b8", "primary_tok_s"),
                       ("prefill_512", "ttft_p50_ms")):
        mcase = mcases.get(key) if isinstance(mcases.get(key), dict) else {}
        rcase = rcases.get(key) if isinstance(rcases.get(key), dict) else {}
        for side in ("baseline", "candidate"):
            block = rcase.get(side) if isinstance(rcase.get(side), dict) else {}
            a = _a22_num(mcase.get(side))
            b = _a22_num(block.get(field))
            if a is not None and b is not None and abs(a - b) > 1e-9 * max(1.0, abs(b)):
                return False
    return True


def check_version_readme(rep, paths, vreadme_counts=None):
    """A40: each bundle's README must restate the archive row it froze.

    ``versions/vNNN/README.md`` is what a reader opens first: the version, the run,
    both commits, the gate index, the cumulative chain and a three-case table,
    each printed to a fixed number of digits.  A13 owns the manifest, A39 the
    trend; ``A13_UNOWNED_FILES`` says the README and ``dashboard.html`` are opened
    by no arm at all, so a hand-readable page could keep a superseded index, name
    yesterday's commit, or print a case value the snapshot never measured and
    still read perfectly.  Nothing re-derived a single number on it.

    A40 binds the page to the row, not to the manifest's copy of it: the title's
    version to the directory it sits in and its run to the row, the landing time,
    both commit prefixes and the baseline ref, the four-digit gate index, the
    three-digit cumulative chain (re-accumulated here over the accepted rows up to
    that cycle, so the page and the archive must agree rather than the page and
    one file), and each case's baseline/candidate (two digits) and ratio (four
    digits).  A value the archive does not carry, or a line the page stopped
    printing, counts unreadable instead of passing.

    ``vreadme_counts`` is [bundles, values compared, matched, unreadable].
    """
    vreadme_counts = vreadme_counts if vreadme_counts is not None else []
    vreadme_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    vroot = versions_root(paths)
    if vroot is None or not os.path.isdir(vroot):
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    out = []
    for version in sorted(os.listdir(vroot)):
        vdir = os.path.join(vroot, version)
        rm_path = os.path.join(vdir, "README.md")
        if not os.path.isdir(vdir) or not os.path.exists(rm_path):
            continue
        try:
            with open(rm_path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            vreadme_counts[3] += 1
            continue
        brand = re.search(r"#\s*mini-vllm\s+(\S+)\s*·\s*run\s+`([^`]+)`", text)
        run_id = brand.group(2) if brand else None
        row = next((e for e in entries if str(e["run_id"]) == str(run_id)), None)
        if row is None:
            vreadme_counts[3] += 1
            continue
        try:
            with open(os.path.join(vdir, "manifest.json"), encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            manifest = None
        # An orphan bundle (its manifest names another run) or a snapshot whose own
        # copies already disagree with the row is A13's and check_release_state's
        # finding; reading the page against a disputed row would report one defect
        # under two ids.
        if (not isinstance(manifest, dict)
                or str(manifest.get("run_id") or "") != str(run_id)
                or not _snapshot_copies_row(manifest, row)):
            vreadme_counts[3] += 1
            continue
        vreadme_counts[0] += 1

        def take(pattern):
            m = re.search(pattern, text)
            return m.group(1) if m else None

        def num(pattern):
            return _a22_num(take(pattern))

        checked = [("title version", brand.group(1) if brand else None, version),
                   ("title run", run_id, row["run_id"]),
                   ("landing time", take(r"合入时间：(\S+)"),
                    str(row.get("created_at") or "")),
                   ("gate index", num(r"门禁 ≥ ([0-9.]+)"), BAR)]
        cand = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
        base = row.get("baseline") if isinstance(row.get("baseline"), dict) else {}
        sha = cand.get("sha")
        checked.append(("candidate commit", take(r"候选 commit：`([^`]+)`"),
                        sha[:8] if isinstance(sha, str) else None))
        bsha = base.get("sha")
        checked.append(("baseline commit", take(r"基线 commit：`([^`]+)`"),
                        bsha[:8] if isinstance(bsha, str) else None))
        # The very first accepted row was cut from a worktree named prerelease~1;
        # the page prints the ref the round was measured against, so the worktree
        # suffix is a naming era, not a disagreement.
        ref = base.get("ref")
        checked.append(("baseline ref", take(r"基线 commit：`[^`]+`（ref `([^`]+)`）"),
                        ref.split("~")[0] if isinstance(ref, str) else None))
        want = _a22_num(row.get("perf_index"))
        checked.append(("perf_index 4dp", num(r"perf_index：\*\*([0-9.]+)×\*\*"),
                        round(want, 4) if want is not None else None))
        # The chain is only re-derivable over the rows the bundle froze: a bundle
        # copied into a partial checkout (or read beside a pruned ledger) cannot
        # have its cumulative judged, so it is counted unreadable rather than
        # accused of printing whatever the remaining rows multiply to.
        chain, cut, cycle = 1.0, str(row.get("created_at") or ""), None
        man_path = os.path.join(vdir, "manifest.json")
        try:
            with open(man_path, encoding="utf-8") as f:
                cycle = _a22_num((json.load(f) or {}).get("cycle"))
        except (OSError, ValueError, AttributeError):
            cycle = None
        frozen = int(cycle) if cycle is not None else 0
        for entry in entries:
            if str(entry.get("created_at") or "") > cut:
                break
            value = _a22_num(entry.get("perf_index"))
            if str(entry.get("decision")) == "accepted" and value:
                chain *= value
        checked.append(("cumulative 3dp", num(r"累计[^*]*：\*\*([0-9.]+)×\*\*"),
                        round(chain, 3) if frozen and len(entries) >= frozen else None))
        metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
        for label, key, field in (("B1 decode", "decode_b1", "primary_tok_s"),
                                  ("B8 decode", "decode_b8", "primary_tok_s"),
                                  ("prefill 512 TTFT", "prefill_512", "ttft_p50_ms")):
            case = metrics.get(key) if isinstance(metrics.get(key), dict) else {}
            mbase = case.get("baseline") if isinstance(case.get("baseline"), dict) else {}
            mcand = case.get("candidate") if isinstance(case.get("candidate"), dict) else {}
            b = _a22_num(mbase.get(field))
            c = _a22_num(mcand.get(field))
            pat = (r"\| " + re.escape(label) +
                   r" \| ([0-9.]+) (?:tok/s|ms) \| ([0-9.]+) (?:tok/s|ms) \| ×([0-9.]+) \|")
            m = re.search(pat, text)
            got = m.groups() if m else (None, None, None)
            # TTFT is a latency: the page prints baseline/candidate so the ratio
            # stays "above 1 means faster" for all three cases.
            ratio = None
            if b and c:
                ratio = (b / c) if key == "prefill_512" else (c / b)
            for slot, seen, truth in (
                    ("baseline 2dp", got[0], round(b, 2) if b is not None else None),
                    ("candidate 2dp", got[1], round(c, 2) if c is not None else None),
                    ("ratio 4dp", got[2], round(ratio, 4) if ratio is not None else None)):
                checked.append((f"{label} {slot}", _a22_num(seen), truth))
        # The accuracy line is the page's own claim that the candidate was
        # checked, and it was read by nothing: a frozen version could print 12/12
        # beside a row that recorded 9/12 and still ship.
        acc = row.get("accuracy") if isinstance(row.get("accuracy"), dict) else {}
        a_exact, a_total = _a22_num(acc.get("exact")), _a22_num(acc.get("total"))
        checked.append(("accuracy",
                        take(r"\u7cbe\u5ea6\uff1a([0-9]+/[0-9]+)"),
                        (f"{int(a_exact)}/{int(a_total)}"
                         if a_exact is not None and a_total is not None else None)))
        for name, seen, truth in checked:
            if truth is None or seen is None:
                vreadme_counts[3] += 1
                continue
            vreadme_counts[1] += 1
            if isinstance(truth, str) or isinstance(seen, str):
                if str(seen) == str(truth):
                    vreadme_counts[2] += 1
                else:
                    out.append(f"{version}: README {name} is {seen!r}, the row says "
                               f"{truth!r}")
            elif abs(float(seen) - float(truth)) <= 1e-9 * max(1.0, abs(float(truth))):
                vreadme_counts[2] += 1
            else:
                out.append(f"{version}: README {name} prints {seen!r}, the row says "
                           f"{truth!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A40-version-readme-drift",
        "a frozen version's README is not the row it froze: "
        + "; ".join(out[:5]), vroot, "")


def _version_rows(root):
    """The ledger rows the version arms read, sorted the way the archive orders them."""
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry["run_id"] = entry.get("run_id") or fname[:-5]
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e["run_id"])))
    return entries


A41_ROW = re.compile(r'<tr id="cycle-([^"]+)" class="row ([a-z]+)" '
                     r'data-decision="([a-z]+)"')
A41_PERF = re.compile(r'<td class="num (?:ok|bad|na)?">([0-9]+\.[0-9]+|\u2014)</td>')
A41_CV = re.compile(r'<td class="num([^"]*)">([0-9.]+%|\u2014)</td>'
                     r'(?=<td class="num[^"]*">(?:[0-9]+/[0-9]+|\u2014)</td>'
                     r'(?=<td class="reason"|</tr>))')
A41_ACC = re.compile(r'<td class="num[^"]*">([0-9]+/[0-9]+|\u2014)</td>'
                     r'(?=<td class="reason"|</tr>)')
# The reason cell carries the row's own prose twice: the full text in the title
# and the first 150 characters (plus an ellipsis) in the body.
A41_REASON = re.compile(r'<td class="reason"(?: title="([^"]*)")?>(.*?)</td>', re.S)
# The first cell is the row's ordinal: its 1-based place in the archive order.
A41_N = re.compile(r'<td class="num">([0-9]+)</td>')
A41_TOTAL = re.compile(r'合入 / 总轮次</div><div class="kpi-value">([0-9]+)\s*/\s*'
                       r'([0-9]+)</div>')
A41_BADGE = re.compile(r'<span class="badge">([0-9A-Za-z_-]+) · ×([0-9.]+) · '
                       r'截至第 ([0-9]+) 轮</span>')
A41_CHAIN = re.compile(r'累计链乘（非端到端）</div><div class="kpi-value">'
                       r'([0-9.]+)×')


def _a41_fmt(value, digits=2):
    """The writer's number format: two decimals below 10, one below 100, none above."""
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    return f"{value:.{digits}f}"


A41_CASE_CELLS = (("decode_b1", "tok_s", 2), ("decode_b8", "tok_s", 2),
                  ("prefill_512", "ttft", 0))


def _a41_range(row, case, kind, digits):
    """The 'before → after' cell a frozen row prints for one gate case."""
    metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    block = metrics.get(case) if isinstance(metrics.get(case), dict) else {}
    base = block.get("baseline") if isinstance(block.get("baseline"), dict) else {}
    cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
    if kind == "tok_s":
        before = _a13_float(base.get("primary_tok_s")) or _a13_float(base.get("out_tok_s"))
        after = _a13_float(cand.get("primary_tok_s")) or _a13_float(cand.get("out_tok_s"))
        ratio = _a13_float(block.get("ratio_tok_s"))
    else:
        before = _a13_float(base.get("ttft_p50_ms"))
        after = _a13_float(cand.get("ttft_p50_ms"))
        ratio = _a13_float(block.get("ratio_ttft_base_over_candidate"))
        if ratio is None and before and after:
            ratio = before / after
    if before is None or after is None:
        return "\u2014"
    cls = "" if ratio is None else ("up" if ratio > 1.001 else
                                    ("down" if ratio < 0.999 else ""))
    return (f'<span class="muted">{_a41_fmt(before, digits)}</span> \u2192 '
            f'<span class="{cls}">{_a41_fmt(after, digits)}</span>')


def _a41_reason(row):
    """The prose a frozen row prints for itself: body at 150 chars, full title."""
    reason = str(row.get("reason") or "").strip()
    return (reason[:150] + "\u2026" if len(reason) > 150 else reason), reason


def _a41_case_cells(cells):
    """The three 'before → after' cells, found just before the CV and accuracy cells.

    A frozen row's columns before the CV cell have changed shape across bundles
    (the ordinal, the run link and the stamp were added once), so the cells are
    located from the right -- the last two cells are the CV and accuracy pair --
    rather than by a fixed offset from the left.
    """
    for i in range(len(cells) - 2, 2, -1):
        if (re.fullmatch(r"[0-9.]+%|\u2014", cells[i].strip())
                and re.fullmatch(r"[0-9]+/[0-9]+|\u2014", cells[i + 1].strip())):
            return cells[i - 3:i]
    return None


def _a41_cv_max(row):
    """The CV ceiling the writer printed in a frozen row, re-derived.

    ``make_dashboard`` takes, for each gate case, the larger of the two sides'
    CV under that case's own key (``primary_tok_s_cv`` for the token-rate cases,
    ``ttft_cv`` for prefill) and then the largest of those three, printing it at
    one decimal of a percent, or a dash when no case recorded one.  A41 read the
    decision, the gate index and the accuracy cell; this cell sat between the
    last two and was read by nothing.
    """
    metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
    cv = None
    for case, kind in A13_BUNDLE_CASES:
        block = metrics.get(case)
        if not isinstance(block, dict):
            continue
        key = "primary_tok_s_cv" if kind == "tok_s" else "ttft_cv"
        for side in (block.get("baseline"), block.get("candidate")):
            if not isinstance(side, dict):
                continue
            value = _a13_float(side.get(key))
            if value is not None and (cv is None or value > cv):
                cv = value
    return cv


def check_version_dashboard(rep, paths, vdash_counts=None):
    """A41: each bundle's frozen dashboard must restate the archive rows it froze.

    ``versions/vNNN/dashboard.html`` is the whole board as it looked when vNNN was
    cut: 300-odd table rows, one per cycle, each naming its run_id, its decision
    and its gate index, plus the header badge and the cumulative KPI.  A13 owns
    the manifest, A39 the trend, A40 the README, and ``A13_UNOWNED_FILES`` still
    named this file as opened by no arm -- the largest frozen document in a bundle
    was the one nothing re-read, so a page regenerated from a different window (or
    edited by hand) could disagree with the very rows it claims to summarise.

    A41 resolves every row it lists by run_id -- never by position -- and checks
    the decision it prints (both the CSS class and data-decision) and the gate
    index at its three printed digits against the archive row.  It then binds the
    page's own summary to its own body: the "合入 / 总轮次" KPI to the counts of the
    rows it prints, the header badge's run, four-digit index and cycle count to the
    newest row it prints, and the three-digit cumulative chain to the product over
    the accepted rows it lists.  A page whose rows the archive cannot resolve (a
    partial checkout, a pruned ledger) is counted unreadable rather than accused.

    ``vdash_counts`` is [bundles, values compared, matched, unreadable].
    """
    vdash_counts = vdash_counts if vdash_counts is not None else []
    vdash_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    vroot = versions_root(paths)
    if vroot is None or not os.path.isdir(vroot):
        return
    index = {str(e["run_id"]): e for e in _version_rows(root)}
    order = {run_id: k + 1 for k, run_id in enumerate(index)}
    try:
        versions = sorted(os.listdir(vroot))
    except OSError:
        return
    out = []
    for version in versions:
        vdir = os.path.join(vroot, version)
        page = os.path.join(vdir, "dashboard.html")
        if not os.path.isdir(vdir) or not os.path.exists(page):
            continue
        try:
            with open(page, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            vdash_counts[3] += 1
            continue
        found = list(A41_ROW.finditer(text))
        if not found:
            vdash_counts[3] += 1
            continue
        rows = []
        for i, m in enumerate(found):
            tail = found[i + 1].start() if i + 1 < len(found) else len(text)
            chunk = text[m.start():tail]
            perf = A41_PERF.search(chunk)
            acc = A41_ACC.search(chunk)
            cv = A41_CV.search(chunk)
            cells = [m.group(1) for m in re.finditer(r"<td[^>]*>(.*?)</td>", chunk, re.S)]
            rc = A41_REASON.search(chunk)
            ordinal = A41_N.search(chunk)
            rows.append((m.group(1), m.group(2), m.group(3),
                         ordinal.group(1) if ordinal else None,
                         perf.group(1) if perf else None,
                         acc.group(1) if acc else None,
                         (cv.group(1), cv.group(2)) if cv else None,
                         _a41_case_cells(cells),
                         (rc.group(1) or "", rc.group(2)) if rc else None))
        if [r[0] for r in rows if r[0] not in index]:
            vdash_counts[3] += 1
            continue
        vdash_counts[0] += 1
        for run_id, cls, dec, ordinal, perf, acc, cv, cells, reason_cell in rows:
            row = index[run_id]
            truth = str(row.get("decision") or "")
            for name, seen in (("row class", cls), ("data-decision", dec)):
                vdash_counts[1] += 1
                if seen == truth:
                    vdash_counts[2] += 1
                else:
                    out.append(f"{version}: {run_id} {name} is {seen!r}, the row says "
                               f"{truth!r}")
            # The row's number is a claim about its own place in the archive.
            want_n = order.get(run_id)
            vdash_counts[1] += 1
            if ordinal is not None and want_n is not None and int(ordinal) == want_n:
                vdash_counts[2] += 1
            else:
                out.append(f"{version}: {run_id} is numbered {ordinal!r}, the archive "
                           f"orders it {want_n}")
            want = _a22_num(row.get("perf_index"))
            vdash_counts[1] += 1
            # The writer prints an em dash for a cycle that measured nothing, so a
            # row without a gate index must print a dash and a dash must not hide one.
            if perf is None:
                out.append(f"{version}: {run_id} prints no gate index, the row says "
                           f"{want!r}")
            elif want is None:
                if perf == "\u2014":
                    vdash_counts[2] += 1
                else:
                    out.append(f"{version}: {run_id} prints {perf!r}, the row measured "
                               f"no gate index")
            elif perf == "\u2014":
                out.append(f"{version}: {run_id} prints a dash, the row says "
                           f"{round(want, 3)!r}")
            elif abs(float(perf) - round(want, 3)) <= 1e-9:
                vdash_counts[2] += 1
            else:
                out.append(f"{version}: {run_id} prints {perf!r}, the row says "
                           f"{round(want, 3)!r}")
            # The accuracy cell is the tenth frozen value in the row and the last
            # one this arm leaves unread: the page prints the exact/total pair the
            # row recorded, or a dash where the row measured no accuracy.
            ainfo = row.get("accuracy")
            acc_want = None
            if isinstance(ainfo, dict) and ainfo.get("exact") is not None \
                    and ainfo.get("total") is not None:
                acc_want = f"{ainfo['exact']}/{ainfo['total']}"
            # The CV cell is the ninth value of the row and the last numeric one:
            # the writer prints the largest per-case CV at one decimal of a
            # percent, marks it bad above the frozen 8% ceiling, and prints a dash
            # where no case recorded a CV.
            cw = _a41_cv_max(row)
            cv_want = "\u2014" if cw is None else f"{cw * 100:.1f}%"
            cv_cls_want = "bad" if cw is not None and cw > 0.08 else ""
            # The three 'before → after' cells are the values a reader actually
            # reads off the page: each is the row's own baseline and candidate in
            # the writer's format, with the arrow coloured by the row's ratio.
            for (case, kind, digits), seen in zip(A41_CASE_CELLS, cells or [None] * 3):
                want = _a41_range(row, case, kind, digits)
                vdash_counts[1] += 1
                if seen == want:
                    vdash_counts[2] += 1
                else:
                    out.append(f"{version}: {run_id} prints {case} as {seen!r}, the row "
                               f"says {want!r}")
            # The reason cell is the row's own prose, printed twice: the body
            # truncates at 150 characters with an ellipsis, the title keeps it all.
            want_short, want_full = _a41_reason(row)
            if reason_cell is None:
                vdash_counts[1] += 2
                out.append(f"{version}: {run_id} prints no reason cell, the row's own "
                           f"reason is {want_full[:60]!r}")
            else:
                for label, seen, want_text in (
                        ("reason", _html.unescape(reason_cell[1]).strip(), want_short),
                        ("reason title", _html.unescape(reason_cell[0]), want_full)):
                    vdash_counts[1] += 1
                    if seen == want_text:
                        vdash_counts[2] += 1
                    else:
                        out.append(f"{version}: {run_id} prints {label} {seen[:60]!r}, "
                                   f"the row says {want_text[:60]!r}")
            vdash_counts[1] += 1
            if cv is None:
                out.append(f"{version}: {run_id} prints no CV cell, the row's cases say "
                           f"{cv_want!r}")
            elif cv[1] == cv_want and cv[0].strip() == cv_cls_want:
                vdash_counts[2] += 1
            else:
                out.append(f"{version}: {run_id} prints CV {cv[1]!r} class {cv[0].strip()!r}, the "
                           f"row's cases say {cv_want!r} class {cv_cls_want!r}")
            vdash_counts[1] += 1
            if acc is None:
                out.append(f"{version}: {run_id} prints no accuracy cell, the row says "
                           f"{acc_want!r}")
            elif acc_want is None:
                if acc == "\u2014":
                    vdash_counts[2] += 1
                else:
                    out.append(f"{version}: {run_id} prints accuracy {acc!r}, the row "
                               f"measured none")
            elif acc == acc_want:
                vdash_counts[2] += 1
            else:
                out.append(f"{version}: {run_id} prints accuracy {acc!r}, the row says "
                           f"{acc_want!r}")
        accepted = [r[0] for r in rows if index[r[0]].get("decision") == "accepted"]
        total = A41_TOTAL.search(text)
        for name, seen, truth in (
                ("accepted count", _a22_num(total.group(1)) if total else None,
                 len(accepted)),
                ("cycle count", _a22_num(total.group(2)) if total else None,
                 len(rows))):
            vdash_counts[1] += 1
            if seen is not None and int(seen) == truth:
                vdash_counts[2] += 1
            else:
                out.append(f"{version}: KPI {name} is {seen!r}, the page prints "
                           f"{truth} such row(s)")
        badge = A41_BADGE.search(text)
        vdash_counts[1] += 1
        by = _a22_num(index[rows[0][0]].get("perf_index"))
        if (badge is not None and badge.group(1) == rows[0][0]
                and _a22_num(badge.group(3)) == len(rows) and by is not None
                and abs(_a22_num(badge.group(2)) - round(by, 4)) <= 1e-9):
            vdash_counts[2] += 1
        else:
            out.append(f"{version}: header badge says "
                       f"{badge.groups() if badge else None}, its newest row is "
                       f"{rows[0][0]} at \u00d7{round(by, 4) if by is not None else None} "
                       f"of {len(rows)} rows")
        # v001-v008 predate the cumulative KPI (a layout era, not a finding), so
        # the chain is only read where the page prints one.
        printed = A41_CHAIN.search(text)
        if printed is not None:
            chain = 1.0
            for run_id in accepted:
                value = _a22_num(index[run_id].get("perf_index"))
                chain *= value if value is not None else 1.0
            vdash_counts[1] += 1
            if abs(_a22_num(printed.group(1)) - round(chain, 3)) <= 1e-9:
                vdash_counts[2] += 1
            else:
                out.append(f"{version}: KPI cumulative chain prints "
                           f"{printed.group(1)!r}, its accepted rows multiply to "
                           f"{round(chain, 3)!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A41-version-dashboard-drift",
        "a frozen version's dashboard is not the archive it froze: "
        + "; ".join(out[:5]), vroot, "")


A42_CLAIM = re.compile(r"Measured after publish, on (\d+) rows")


def check_artifact_row_claim(rep, paths, rowclaim_counts=None):
    """A42: a cycle's own artifact must state the row count the archive held.

    Every recent artifact opens its measurement sentence with "Measured after
    publish, on N rows", and N is a claim about the archive at that moment: the
    ledger rows up to and including this cycle's own.  Nothing re-read it -- the
    sentence is prose, so no arm touched it, and the two most recent cycles each
    stated the count from *before* their own row was written (433 where the
    archive held 434, then 434 where it held 435).  The number is not decoration:
    it is how a reader knows which archive the numbers beside it were measured
    on, and an off-by-one there makes every following figure ambiguous.

    A42 resolves each artifact's cycle (``cycle``, else ``run_id``, else the
    directory name) to its row and compares N with that row's 1-based place in
    the archive order ``(created_at, run_id)`` -- the same order A39/A41 read.
    An artifact whose cycle has no row, or that states no such sentence, is
    skipped rather than accused (A10/A16 own a missing row).

    Severity: WARN.  A ledger row is immutable -- ``record_ledger.py`` refuses to
    rewrite one -- so a wrong count can never be repaired, only reported.  The
    enforcement is timing: this arm runs before ``git add -A``, so a writer that
    wants a clean archive has to state the count its own publish will produce.

    ``rowclaim_counts`` is [artifacts with a claim, values compared, matched,
    unresolved].
    """
    rowclaim_counts = rowclaim_counts if rowclaim_counts is not None else []
    rowclaim_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    entries = _version_rows(root)
    place = {str(e["run_id"]): i + 1 for i, e in enumerate(entries)}
    gate_dirs = []
    for given in paths:
        if not given or not os.path.isdir(given):
            continue
        if any(os.path.exists(os.path.join(given, c))
               for c in ("no_gate.json", "comparison.json")):
            gate_dirs.append(given)
            continue
        try:
            gate_dirs += [os.path.join(given, n) for n in sorted(os.listdir(given))
                          if os.path.isdir(os.path.join(given, n))]
        except OSError:
            continue
    for gdir in gate_dirs:
        payload, name = None, None
        for cand in ("no_gate.json", "comparison.json"):
            path = os.path.join(gdir, cand)
            if not os.path.exists(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    loaded = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(loaded, dict):
                payload, name = loaded, cand
                break
        if payload is None:
            continue
        text = " ".join(str(payload.get(k) or "")
                        for k in ("notes", "reason", "approved_proposal"))
        claim = A42_CLAIM.search(text)
        if claim is None:
            continue
        cycle = str(payload.get("cycle") or payload.get("run_id")
                    or os.path.basename(gdir))
        truth = place.get(cycle)
        if truth is None:
            rowclaim_counts[3] += 1
            continue
        rowclaim_counts[0] += 1
        rowclaim_counts[1] += 1
        claimed = int(claim.group(1))
        if claimed == truth:
            rowclaim_counts[2] += 1
            continue
        add(rep, cycle, "WARN", "A42-artifact-row-count",
            f"{os.path.basename(gdir)}/{name} says its numbers were measured after "
            f"publish on {claimed} rows; this cycle's own row is number {truth} in the "
            f"archive order, so the statement is off by {truth - claimed:+d} -- the "
            f"row is immutable, so it stays advisory", gdir, "")


A43_CASES = {
    "decode_b1": ("B1 decode", "tok/s", "higher_is_better"),
    "decode_b8": ("B8 decode", "tok/s", "higher_is_better"),
    "prefill_512": ("prefill 512 TTFT", "ms", "lower_is_better"),
}


def check_test_suite_arithmetic(rep, paths, tsarith_counts=None):
    """A48: a record's own suite numbers must agree with each other.

    A modern artifact states its suite result four ways in ``test_suite``: the
    integer ``passed``, the integer ``baseline`` it was measured against, the
    ``delta`` between them, and the prose ``raw`` ("N passed").  E1-E4 read the
    legacy ``result`` string and the ``failed``/``errors`` counts, so on the
    schema the last two hundred cycles actually use -- int ``passed``, no
    ``result`` -- the prose and the arithmetic were read by nothing.  A record
    could print ``delta`` that is not its own subtraction, or ``raw`` that says
    a different number than the ``passed`` beside it, and the run ended PASS.
    These are the record's claims about its own run: they need no benchmark and
    no bar, only its own arithmetic, so any contradiction is refused.

    The same block also restates ``pytest.json``'s ``passed`` count from the
    other side.  That pair disagreed four times in the archive -- three rows
    that recorded ``passed: 0`` with ``raw: PENDING`` beside a real run, and one
    that recorded 1291 where its shipped pytest.json says 1278.  Those rows are
    immutable, so the cross-document comparison is advisory; the intra-document
    ones are errors.  An artifact with ``passed: 0`` and no stated count in
    ``raw`` claims nothing and is skipped, the same way A17 skips a row with no
    decision file to bind.

    ``tsarith_counts`` is [artifacts stating suite numbers, values compared,
    matched, unreadable].
    """
    tsarith_counts = tsarith_counts if tsarith_counts is not None else []
    tsarith_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    gate_dirs = []
    for given in paths:
        if not given or not os.path.isdir(given):
            continue
        if any(os.path.exists(os.path.join(given, c))
               for c in ("no_gate.json", "comparison.json")):
            gate_dirs.append(given)
            continue
        try:
            gate_dirs += [os.path.join(given, n) for n in sorted(os.listdir(given))
                          if os.path.isdir(os.path.join(given, n))]
        except OSError:
            continue
    for gate_dir in gate_dirs:
        rec = os.path.join(gate_dir, "no_gate.json")
        if not os.path.exists(rec):
            rec = os.path.join(gate_dir, "comparison.json")
        try:
            with open(rec, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(d, dict):
            continue
        ts = d.get("test_suite") if isinstance(d.get("test_suite"), dict) else {}
        passed = ts.get("passed")
        if not num(passed):
            continue
        cyc = str(d.get("cycle") or d.get("run_id") or os.path.basename(gate_dir))
        tsarith_counts[0] += 1
        out = []
        base = ts.get("baseline")
        delta = ts.get("delta")
        if num(base) and num(delta):
            tsarith_counts[1] += 1
            if passed - base == delta:
                tsarith_counts[2] += 1
            else:
                add(rep, cyc, "WARN", "A48-suite-delta",
                    f"test_suite.delta says {delta!r} but passed-baseline "
                    f"({passed!r}-{base!r}) is {passed - base}; the row is immutable, "
                    f"so the arithmetic stays advisory", rec, loc(rec, '"delta"'))
        m = re.search(r"(\d+)\s+passed", str(ts.get("raw") or ""))
        if m:
            tsarith_counts[1] += 1
            if int(m.group(1)) == passed:
                tsarith_counts[2] += 1
            else:
                out.append(f"test_suite.raw says {m.group(1)} passed but "
                           f"test_suite.passed is {passed!r}")
        shipped = os.path.join(gate_dir, "pytest.json")
        try:
            with open(shipped, encoding="utf-8") as f:
                pt = json.load(f)
        except (OSError, ValueError, AttributeError):
            pt = None
        if isinstance(pt, dict) and num(pt.get("passed")):
            tsarith_counts[1] += 1
            if pt.get("passed") == passed:
                tsarith_counts[2] += 1
            else:
                add(rep, cyc, "WARN", "A48-suite-pair",
                    f"test_suite.passed is {passed!r} but the pytest.json beside it "
                    f"says {pt.get('passed')!r}; the row is immutable, so the pair "
                    f"stays advisory", rec, loc(rec, '"passed"'))
        if out:
            add(rep, cyc, "ERROR", "A48-suite-arithmetic",
                f"{os.path.basename(gate_dir)}: " + "; ".join(out), rec,
                loc(rec, '"test_suite"'))


def check_artifact_changed_files(rep, paths, cfexist_counts=None):
    """A50: a record's changed_files must name paths that are really there.

    ``changed_files`` is the record's statement of what it touched: A19 reads it
    to prove the landed files are listed, A10 to find the gate artifact, and the
    cycle contract reads it to prove no timed path was touched.  All three read
    the list as a claim; none re-reads the list against the tree.  An artifact
    can therefore list a module or a test file that was never created -- or was
    created on a branch that was later discarded -- and every arm stays green,
    because a listed path is only ever compared with other lists.  This arm
    resolves each listed path against the repository and reports the ones that
    no longer exist, so an unlandable claim cannot outlive the tree it describes.
    The rows are immutable, so a miss is advisory: a path pruned by a later
    refactor is history, not a live defect.

    ``cfexist_counts`` is [artifacts stating changed_files, paths listed,
    resolved on disk, unreadable].
    """
    cfexist_counts = cfexist_counts if cfexist_counts is not None else []
    cfexist_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gate_dirs = []
    for given in paths:
        if not given or not os.path.isdir(given):
            continue
        if any(os.path.exists(os.path.join(given, c))
               for c in ("no_gate.json", "comparison.json")):
            gate_dirs.append(given)
            continue
        try:
            gate_dirs += [os.path.join(given, n) for n in sorted(os.listdir(given))
                          if os.path.isdir(os.path.join(given, n))]
        except OSError:
            continue
    for gate_dir in gate_dirs:
        rec = os.path.join(gate_dir, "no_gate.json")
        if not os.path.exists(rec):
            rec = os.path.join(gate_dir, "comparison.json")
        if not os.path.exists(rec):
            rec = os.path.join(gate_dir, "gate.json")
        if not os.path.exists(rec):
            continue
        try:
            with open(rec, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, AttributeError):
            cfexist_counts[3] += 1
            continue
        if not isinstance(d, dict):
            continue
        listed = d.get("changed_files")
        if not isinstance(listed, list):
            continue
        cfexist_counts[0] += 1
        cyc = str(d.get("cycle") or d.get("run_id") or os.path.basename(gate_dir))
        for entry in listed:
            if not isinstance(entry, str) or not entry.strip():
                continue
            name = entry.strip()
            if any(ch in name for ch in "*?["):
                continue
            cfexist_counts[1] += 1
            target = name if os.path.isabs(name) else os.path.join(repo, name)
            if os.path.exists(target):
                cfexist_counts[2] += 1
                continue
            add(rep, cyc, "WARN", "A50-changed-file-missing",
                f"{os.path.basename(gate_dir)} lists {name!r} among the files it "
                f"changed, but no such path is in the tree; the row is immutable, "
                f"so the miss stays advisory", rec, loc(rec, '"changed_files"'))


def check_ledger_artifact_perf_index(rep, paths, laperf_counts=None):
    """A51: the number a ledger row reports must be the one its artifact reports.

    ``perf_index`` is the archive's headline number: every trend line, every
    version snapshot and the cumulative multiplier read it off the ledger row.
    The row is written from the artifact at record time and the artifact is kept
    beside it for exactly this reason, yet no arm ever put the two side by side.
    A10 binds the citation to a file that exists, A13 to a bundle that owns it,
    A19 to the files the cycle declares -- none reads the number itself, so a row
    can carry 1.0 while the artifact it cites carries a real measurement, or the
    reverse, and both stay green.  This arm compares the row's ``perf_index``
    with its artifact's, treating ``null`` and a number as different claims: an
    artifact that measured nothing and a row that records a multiplier cannot
    both be true.  Rows are immutable, so a disagreement is advisory.

    ``laperf_counts`` is [rows resolved to an artifact, values compared, matched,
    unreadable].
    """
    laperf_counts = laperf_counts if laperf_counts is not None else []
    laperf_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    try:
        names = sorted(n for n in os.listdir(root) if n.endswith(".json"))
    except OSError:
        laperf_counts[3] += 1
        return
    for name in names:
        try:
            with open(os.path.join(root, name), encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError, AttributeError):
            laperf_counts[3] += 1
            continue
        if not isinstance(row, dict):
            continue
        cited = row.get("gate_artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        target = cited if os.path.isabs(cited) else os.path.join(repo, cited)
        try:
            with open(target, encoding="utf-8") as f:
                art = json.load(f)
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(art, dict):
            continue
        laperf_counts[0] += 1
        laperf_counts[1] += 1
        claimed = row.get("perf_index")
        stated = art.get("perf_index")
        if (claimed is None and stated is None) or (
                num(claimed) and num(stated) and abs(claimed - stated) <= 1e-9):
            laperf_counts[2] += 1
            continue
        cyc = str(row.get("run_id") or name[:-5])
        add(rep, cyc, "WARN", "A51-ledger-artifact-perf-index",
            f"the ledger row records perf_index={claimed!r} but the artifact it "
            f"cites ({cited}) states {stated!r}; the row is immutable, so the "
            f"disagreement stays advisory", target, loc(target, '"perf_index"'))


def check_ledger_artifact_decision(rep, paths, ladec_counts=None):
    """A52: the verdict a ledger row records must be the verdict its artifact states.

    ``decision`` is what the archive says the cycle concluded, and it is stored
    twice for every row that cites a gate artifact: once in the artifact, as the
    record the cycle wrote at the time, and once in the ledger row, as what the
    archive files it under.  A10 binds the citation to a file that exists, A19 to
    the files the cycle declares, A51 to the measured number -- the verdict itself
    was never compared, so a row can file as ``rejected`` an artifact that says
    ``inconclusive``, or as ``timeout`` one that says ``rejected``, and the two
    documents disagree in silence.  Rows written by hand annotate the verdict in
    the row alone (``rejected (gate-inert correctness landing, no gate burned)``),
    so only the leading word is compared: the first token, lower-cased, is the
    claim.  Rows are immutable, so a disagreement is advisory.

    ``ladec_counts`` is [rows resolved to an artifact, verdicts compared, matched,
    unreadable].
    """
    ladec_counts = ladec_counts if ladec_counts is not None else []
    ladec_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    try:
        names = sorted(n for n in os.listdir(root) if n.endswith(".json"))
    except OSError:
        ladec_counts[3] += 1
        return
    for name in names:
        try:
            with open(os.path.join(root, name), encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError, AttributeError):
            ladec_counts[3] += 1
            continue
        if not isinstance(row, dict):
            continue
        cited = row.get("gate_artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        target = cited if os.path.isabs(cited) else os.path.join(repo, cited)
        try:
            with open(target, encoding="utf-8") as f:
                art = json.load(f)
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(art, dict):
            continue
        filed = row.get("decision")
        stated = art.get("decision")
        if not isinstance(filed, str) or not isinstance(stated, str):
            continue
        ladec_counts[0] += 1
        ladec_counts[1] += 1
        head = filed.strip().split()[0].lower() if filed.strip() else ""
        said = stated.strip().split()[0].lower() if stated.strip() else ""
        if head == said:
            ladec_counts[2] += 1
            continue
        cyc = str(row.get("run_id") or name[:-5])
        add(rep, cyc, "WARN", "A52-ledger-artifact-decision",
            f"the ledger row files this cycle as {filed!r} but the artifact it "
            f"cites ({cited}) states {stated!r}; the row is immutable, so the "
            f"disagreement stays advisory", target, loc(target, '"decision"'))


def check_suite_artifact_declared(rep, paths, sudecl_counts=None):
    """A53: an artifact that names a pytest.json must list it as a file it changed.

    A modern artifact ships its suite result beside it and points at it with
    ``test_suite.artifact``; the same artifact also enumerates what the cycle
    touched in ``changed_files``, which A19 reads to prove the landed files are
    listed and A50 to prove the listed paths exist.  Nothing connects the two:
    an artifact can cite a pytest.json it does not declare, so the one file that
    carries the numbers the release gate reads is the one file missing from the
    cycle's own account of what it wrote.  The arm resolves the citation and
    accepts a declared entry for the file itself or for a directory that contains
    it, since declaring ``benchmarks/results/gates/<id>/`` is how several rows
    name the whole gate directory.  Rows are immutable, so a miss is advisory.

    ``sudecl_counts`` is [artifacts naming a suite artifact, citations resolved,
    declared, unreadable].
    """
    sudecl_counts = sudecl_counts if sudecl_counts is not None else []
    sudecl_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gate_dirs = []
    for given in paths:
        if not given or not os.path.isdir(given):
            continue
        if any(os.path.exists(os.path.join(given, c))
               for c in ("no_gate.json", "comparison.json")):
            gate_dirs.append(given)
            continue
        try:
            gate_dirs += [os.path.join(given, n) for n in sorted(os.listdir(given))
                          if os.path.isdir(os.path.join(given, n))]
        except OSError:
            continue
    for gate_dir in gate_dirs:
        rec = None
        for cand in ("no_gate.json", "comparison.json", "gate.json"):
            if os.path.exists(os.path.join(gate_dir, cand)):
                rec = os.path.join(gate_dir, cand)
                break
        if rec is None:
            continue
        try:
            with open(rec, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, AttributeError):
            sudecl_counts[3] += 1
            continue
        if not isinstance(d, dict):
            continue
        ts = d.get("test_suite")
        if not isinstance(ts, dict):
            continue
        cited = ts.get("artifact")
        if not isinstance(cited, str) or not cited.strip():
            continue
        name = os.path.normpath(cited.strip())
        listed = [os.path.normpath(e.strip().rstrip("/"))
                  for e in (d.get("changed_files") or []) if isinstance(e, str) and e.strip()]
        sudecl_counts[0] += 1
        sudecl_counts[1] += 1
        if any(name == e or name.startswith(e + os.sep) for e in listed):
            sudecl_counts[2] += 1
            continue
        cyc = str(d.get("cycle") or d.get("run_id") or os.path.basename(gate_dir))
        add(rep, cyc, "WARN", "A53-suite-artifact-undeclared",
            f"{os.path.basename(gate_dir)} names {cited} as the pytest.json its "
            f"test_suite was read from, but changed_files does not declare that "
            f"file or a directory containing it; the row is immutable, so the miss "
            f"stays advisory", rec, loc(rec, '"test_suite"'))


_DOC_CITE = re.compile(
    r"([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|md|json|sh)):(\d+)(?:\s*[-\u2013]\s*(\d+))?")
_DOC_SKIP = {".git", "__pycache__", "node_modules", ".orchestrator", ".venv",
             "dsh_output", ".dsh-ppt", ".mypy_cache", ".pytest_cache", "htmlcov"}


def _doc_basename_index(repo):
    """Every source file under `repo` keyed by basename, for bare citations."""
    index = {}
    for base, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in _DOC_SKIP]
        for name in files:
            if name.endswith((".py", ".md", ".json", ".sh")):
                index.setdefault(name, []).append(os.path.join(base, name))
    return index


def _doc_line_count(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def check_doc_line_citations(rep, paths, doccite_counts=None):
    """A54: a document's ``file.py:NNN`` must point at lines that are there.

    The runbook argues its own rules by citing the code by line number -- the
    cube root at ``run_gate.py:235``, the consistency window at ``:501-511``, the
    sentinel filter at ``:105-107``.  Those citations are the reason a reader
    trusts the prose, and nothing re-reads them: an arm that checks numbers
    checks the *archive*, never the docs, and a refactor that shifts
    ``run_gate.py`` by sixty lines leaves every citation pointing at unrelated
    code while the whole suite stays green.  This arm resolves each citation in
    ``docs/**/*.md`` against the tree -- a bare basename only when exactly one
    file carries that name -- and reports the ones whose file cannot be found
    unambiguously or whose line range runs past the end of the file.  It reads
    only line counts, so it cannot judge whether the cited line still *says* what
    the prose claims; it catches the citation that no longer addresses the file
    at all, which is the failure a moved line produces.

    ``doccite_counts`` is [documents citing code, citations found, resolved
    inside the file, unresolved or out of range].
    """
    doccite_counts = doccite_counts if doccite_counts is not None else []
    doccite_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    docs = os.path.join(repo, "docs")
    if not os.path.isdir(docs):
        return
    index = None
    for base, dirs, files in os.walk(docs):
        dirs[:] = [d for d in dirs if d not in _DOC_SKIP]
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            doc = os.path.join(base, name)
            try:
                with open(doc, encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            if not any(_DOC_CITE.search(line) for line in lines):
                continue
            doccite_counts[0] += 1
            for lineno, text in enumerate(lines, 1):
                for m in _DOC_CITE.finditer(text):
                    cited = m.group(1)
                    first = int(m.group(2))
                    doccite_counts[1] += 1
                    target = cited if os.path.isabs(cited) else os.path.join(repo, cited)
                    if not os.path.exists(target):
                        if index is None:
                            index = _doc_basename_index(repo)
                        cands = index.get(os.path.basename(cited)) or []
                        if len(cands) != 1:
                            doccite_counts[3] += 1
                            add(rep, os.path.basename(doc), "WARN",
                                "A54-citation-unresolved",
                                f"{os.path.relpath(doc, repo)} cites {m.group(0)!r} "
                                f"at line {lineno}, but {cited!r} is not in the tree "
                                f"and {len(cands)} file(s) carry that basename, so "
                                f"the reader is sent nowhere; documentation is not "
                                f"frozen evidence, so the miss stays advisory",
                                doc, f":{lineno}")
                            continue
                        target = cands[0]
                    hi = int(m.group(3)) if m.group(3) else first
                    have = _doc_line_count(target)
                    if first < 1 or hi > have:
                        doccite_counts[3] += 1
                        add(rep, os.path.basename(doc), "WARN",
                            "A54-citation-out-of-range",
                            f"{os.path.relpath(doc, repo)} line {lineno} cites "
                            f"{m.group(0)!r}, but "
                            f"{os.path.relpath(target, repo)} has only {have} "
                            f"line(s), so the citation addresses code that moved; "
                            f"documentation is not frozen evidence, so the miss "
                            f"stays advisory", doc, f":{lineno}")
                        continue
                    doccite_counts[2] += 1


def _git_refs(repo):
    """Every local branch name under `repo`'s git dir, or None when there is none."""
    git = os.path.join(repo, ".git")
    if os.path.isfile(git):
        try:
            with open(git, encoding="utf-8") as f:
                line = f.read().strip()
        except OSError:
            return None
        if not line.startswith("gitdir:"):
            return None
        git = line.split(":", 1)[1].strip()
        if not os.path.isabs(git):
            git = os.path.join(repo, git)
    if not os.path.isdir(git):
        return None
    names = set()
    heads = os.path.join(git, "refs", "heads")
    for base, dirs, files in os.walk(heads):
        for name in files:
            full = os.path.join(base, name)
            names.add(os.path.relpath(full, heads).replace(os.sep, "/"))
    packed = os.path.join(git, "packed-refs")
    if os.path.exists(packed):
        try:
            with open(packed, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith(("#", "^")):
                        continue
                    parts = line.split(None, 1)
                    if len(parts) == 2 and parts[1].startswith("refs/heads/"):
                        names.add(parts[1][len("refs/heads/"):])
        except OSError:
            pass
    return names


def check_ledger_branch_exists(rep, paths, brcount_counts=None):
    """A55: a row that names the branch it worked on must name one that exists.

    Every row records ``branch``, and the cycle contract's promise to a failed
    round is that the branch is *kept*: the work stays reviewable even when the
    gate refuses it.  Nothing re-reads that field -- A19 reads the row's landed
    files, A22 reads its numbers, the dashboards print its id -- so a branch can
    be deleted, or recorded under the wrong name, and the archive still tells a
    reader to fetch something that is not there.  This arm resolves each cited
    ``bench-dev-improved-*`` branch against the repository's local refs and
    reports the names no ref carries.  The rows are immutable and a branch may
    legitimately have been dropped by a human, so every miss is advisory.

    ``brcount_counts`` is [rows stating a branch, cycle branches cited, present,
    missing].
    """
    brcount_counts = brcount_counts if brcount_counts is not None else []
    brcount_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    refs = _git_refs(repo)
    if refs is None:
        return
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for name in names:
        if not name.endswith(".json"):
            continue
        row = os.path.join(root, name)
        try:
            with open(row, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        branch = d.get("branch")
        if not isinstance(branch, str) or not branch.strip():
            continue
        brcount_counts[0] += 1
        branch = branch.strip()
        if not branch.startswith("bench-dev-improved-"):
            continue
        brcount_counts[1] += 1
        if branch in refs:
            brcount_counts[2] += 1
            continue
        brcount_counts[3] += 1
        add(rep, str(d.get("run_id") or name[:-5]), "WARN",
            "A55-branch-missing",
            f"{name[:-5]} records branch {branch!r}, but no local ref carries it; "
            f"the contract keeps a failed cycle's branch so its work stays "
            f"reviewable, so a name that resolves to nothing sends the reader "
            f"nowhere -- the row is immutable, so the miss stays advisory",
            row, loc(row, '"branch"'))


def check_decision_landed_commit(rep, paths, landc_counts=None):
    """A56: a decision's landed.commit must be a commit a reader can resolve.

    ``proposals_decision.json`` records what actually landed with
    ``approved.landed.commit``.  A19 proves the landed *files* are among the
    artifact's changed files, but nothing reads the commit: 52 rows park the
    placeholder ``"PENDING"`` there and the rest spell a seven-character
    abbreviation, so the one field that says "this is the object that carries
    the work" is either empty of meaning or too short to hand to any tool.  The
    arm therefore asks only what a reader can check without trusting the writer:
    a full forty-character lowercase SHA.  Resolving that object against the
    repository is left to the reader; a spelling that cannot even be looked up
    is the defect.  Rows are immutable, so every miss stays advisory.

    ``landc_counts`` is [decision files with an approved block, landed blocks
    stating a commit, full SHAs, flagged].
    """
    landc_counts = landc_counts if landc_counts is not None else []
    landc_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    sha = re.compile(r'[0-9a-f]{40}\Z')
    for name in sorted(os.listdir(gates)):
        rec = os.path.join(gates, name, 'proposals_decision.json')
        if not os.path.isfile(rec):
            continue
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        approved = d.get('approved')
        if not isinstance(approved, dict):
            continue
        landc_counts[0] += 1
        landed = approved.get('landed')
        if not isinstance(landed, dict) or 'commit' not in landed:
            continue
        value = landed.get('commit')
        landc_counts[1] += 1
        if isinstance(value, str) and sha.match(value.strip()):
            landc_counts[2] += 1
            continue
        landc_counts[3] += 1
        spelled = value.strip() if isinstance(value, str) else value
        add(rep, name, 'WARN', 'A56-landed-commit-unresolvable',
            f"{name} records approved.landed.commit as {spelled!r}; a reader "
            f"cannot resolve a placeholder or an abbreviation to the object "
            f"that carried the work, so the decision's own account of what "
            f"landed is unverifiable as spelled -- the row is immutable, so "
            f"the miss stays advisory", rec, loc(rec, '"landed"'))


def check_pytest_new_tests(rep, paths, newt_counts=None):
    """A57: the test files a cycle says it added must still be in the tree.

    ``pytest.json`` carries the numbers the release gate reads and, beside
    them, ``new_tests`` -- the files and node ids the cycle claims it added.
    A53 binds the artifact's citation of this file and A48 its arithmetic, but
    nothing re-reads ``new_tests``: 101 files name 422 entries and 126 of the
    paths they spell are not in the tree at all, so an artifact can credit its
    suite growth to tests a reader cannot find.  The arm reads the path part
    before ``::`` and asks only whether that file exists; a missing one is
    advisory, since a later cycle may legitimately rename or retire a test file
    and rows are immutable.

    ``newt_counts`` is [pytest.json files naming new tests, entries, present,
    missing].
    """
    newt_counts = newt_counts if newt_counts is not None else []
    newt_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        rec = os.path.join(gates, name, 'pytest.json')
        if not os.path.isfile(rec):
            continue
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        new_tests = d.get('new_tests')
        if not isinstance(new_tests, list) or not new_tests:
            continue
        newt_counts[0] += 1
        for entry in new_tests:
            if not isinstance(entry, str) or not entry.strip():
                continue
            path = entry.split('::')[0].strip()
            if not path:
                continue
            newt_counts[1] += 1
            if os.path.exists(os.path.join(repo, path)):
                newt_counts[2] += 1
                continue
            newt_counts[3] += 1
            add(rep, name, 'WARN', 'A57-new-test-file-missing',
                f"{name}/pytest.json credits its suite growth to {entry!r}, but "
                f"{path} is not in the tree; the artifact records the tests it "
                f"added as evidence, so a path that resolves to nothing leaves "
                f"that evidence unreadable -- the row is immutable, so the miss "
                f"stays advisory", rec, loc(rec, '"new_tests"'))


def check_new_test_names(rep, paths, newtn_counts=None):
    """A58: the test a cycle says it added must still be defined in its file.

    A57 asks whether the file a ``pytest.json`` ``new_tests`` entry names is
    still in the tree; it stops at the path.  The node id carries the other
    half of the claim -- which test was added -- and nothing read it: 288
    entries point into a file that exists and 33 name a ``def`` that file no
    longer has (``..._is_delayed_not_dropped`` where the file now defines
    ``..._is_ignored``, ``test_headline_kpi_is_the_newest_accepted_sample``
    after the dashboard tests were rewritten).  The arm strips a parametrize
    suffix, takes the last ``::`` segment and asks whether the file contains
    ``def <name>``; a miss is advisory, since a later cycle may legitimately
    rename a test and rows are immutable.

    ``newtn_counts`` is [entries naming a file and a node, file present, name
    defined there, name absent].
    """
    newtn_counts = newtn_counts if newtn_counts is not None else []
    newtn_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        rec = os.path.join(gates, name, 'pytest.json')
        if not os.path.isfile(rec):
            continue
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        new_tests = d.get('new_tests')
        if not isinstance(new_tests, list):
            continue
        for entry in new_tests:
            if not isinstance(entry, str) or '::' not in entry:
                continue
            path, _, node = entry.partition('::')
            path = path.strip()
            test = node.split('[')[0].split('::')[-1].strip()
            if not path or not test:
                continue
            newtn_counts[0] += 1
            full = os.path.join(repo, path)
            if not os.path.isfile(full):
                continue
            newtn_counts[1] += 1
            try:
                with open(full, encoding='utf-8', errors='replace') as f:
                    src = f.read()
            except OSError:
                continue
            if f'def {test}' in src:
                newtn_counts[2] += 1
                continue
            newtn_counts[3] += 1
            add(rep, name, 'WARN', 'A58-new-test-name-absent',
                f"{name}/pytest.json credits its suite growth to {entry!r}, but "
                f"{path} no longer defines {test}; the artifact records the "
                f"tests it added as evidence, so a node id that names a "
                f"renamed or retired test leaves that evidence unreadable -- "
                f"the row is immutable, so the miss stays advisory",
                rec, loc(rec, '"new_tests"'))


def check_suite_count_matches_artifact(rep, paths, suitec_counts=None):
    """A59: the suite count a gate states must be the one its pytest.json holds.

    A48 binds the arithmetic inside ``pytest.json`` and A53 proves the artifact
    is declared among the changed files, but the two artifacts a gate writes
    were never compared: ``no_gate.json`` repeats the passing count in
    ``test_suite.passed`` and nothing asked whether the ``pytest.json`` in the
    same directory says the same number.  247 gate directories state both, 243
    agree and 4 do not (001511 and 010139 say 0 beside 992 and 991; 024007 says
    1291 beside 1278; 214206 says 0 beside 1295), so a reader can be given two
    different answers for the same run inside one directory.

    ``suitec_counts`` is [gate dirs stating both counts, agree, disagree].
    """
    suitec_counts = suitec_counts if suitec_counts is not None else []
    suitec_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        gate = os.path.join(gates, name)
        stated = os.path.join(gate, 'no_gate.json')
        held = os.path.join(gate, 'pytest.json')
        if not os.path.isfile(stated) or not os.path.isfile(held):
            continue
        try:
            with open(stated, encoding='utf-8') as f:
                d = json.load(f)
            with open(held, encoding='utf-8') as f:
                a = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not isinstance(a, dict):
            continue
        ts = d.get('test_suite')
        if not isinstance(ts, dict):
            continue
        said = ts.get('passed')
        if not isinstance(said, int) or isinstance(said, bool):
            continue
        kept = a.get('passed')
        if not isinstance(kept, int) or isinstance(kept, bool):
            continue
        suitec_counts[0] += 1
        if said == kept:
            suitec_counts[1] += 1
            continue
        suitec_counts[2] += 1
        add(rep, name, 'WARN', 'A59-suite-count-mismatch',
            f"{name}/no_gate.json states test_suite.passed={said}, but "
            f"{name}/pytest.json records passed={kept}; the two artifacts a "
            f"gate writes disagree about the same run, and the release gate "
            f"reads whichever one its check happens to open -- the row is "
            f"immutable, so the disagreement stays advisory",
            stated, loc(stated, '"test_suite"'))


def check_accuracy_claim_backed(rep, paths, accb_counts=None):
    """A60: a row that states an accuracy result must be able to show it.

    A ledger row carries ``accuracy.passed``/``accuracy.exact`` beside its
    ``gate_artifact``, and A51/A52 bind the row's index and verdict to that
    artifact -- but the accuracy claim itself was never traced to the file that
    recorded it.  116 rows state an accuracy result and 19 of them have no
    ``accuracy.json`` anywhere in their gate directory (011820, 015004, 021011,
    023005, 025005, 031005, 033007, 034009 among them), so the archive can
    report 12/12 for a run whose accuracy record no longer exists.  The arm
    accepts either ``passed`` true or a positive ``exact`` as the claim and
    asks only whether the artifact is there; a miss is advisory, since those
    rows are immutable and their directories are long gone.

    ``accb_counts`` is [rows claiming accuracy, backed, unbacked].
    """
    accb_counts = accb_counts if accb_counts is not None else []
    accb_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        acc = d.get('accuracy')
        if not isinstance(acc, dict):
            continue
        passed = acc.get('passed')
        exact = acc.get('exact')
        claims = passed is True or (isinstance(exact, int)
                                    and not isinstance(exact, bool)
                                    and exact > 0)
        if not claims:
            continue
        run_id = d.get('run_id')
        if not isinstance(run_id, str) or not run_id:
            continue
        accb_counts[0] += 1
        if os.path.isfile(os.path.join(gates, run_id, 'accuracy.json')):
            accb_counts[1] += 1
            continue
        accb_counts[2] += 1
        add(rep, run_id, 'WARN', 'A60-accuracy-claim-unbacked',
            f"{run_id} states an accuracy result (passed={passed!r}, "
            f"exact={exact!r}) but benchmarks/results/gates/{run_id}/accuracy.json "
            f"is not in the archive; the row reports the check it says it ran "
            f"and the record that would let a reader confirm it is missing -- "
            f"the row is immutable, so the miss stays advisory",
            rec, loc(rec, '"accuracy"'))


def check_perf_claim_backed(rep, paths, perfb_counts=None):
    """A61: a row that states a measured index must have the comparison behind it.

    A51 and A52 bind the row's ``perf_index`` to the artifact it names, but only
    when that artifact is there: nothing asked whether the comparison that
    produced the index survived.  90 rows state an index other than the 1.0 a
    ``no_gate`` row records, 69 have ``gates/<run_id>/comparison.json`` and 21 do
    not -- seven of them accepted (011820, 031005, 040006, 042006, 044012,
    081008 and 20261130-004831) -- so the archive reports a number that decided a
    release and keeps no record of how it was measured.  A miss is advisory,
    since those rows are immutable and their directories are long gone.

    ``perfb_counts`` is [rows stating a measured index, backed, unbacked].
    """
    perfb_counts = perfb_counts if perfb_counts is not None else []
    perfb_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        pi = d.get('perf_index')
        if not isinstance(pi, (int, float)) or isinstance(pi, bool):
            continue
        if pi == 1.0:
            continue
        run_id = d.get('run_id')
        if not isinstance(run_id, str) or not run_id:
            continue
        perfb_counts[0] += 1
        if os.path.isfile(os.path.join(gates, run_id, 'comparison.json')):
            perfb_counts[1] += 1
            continue
        perfb_counts[2] += 1
        add(rep, run_id, 'WARN', 'A61-perf-claim-unbacked',
            f"{run_id} states perf_index={pi!r} ({d.get('decision')}) but "
            f"benchmarks/results/gates/{run_id}/comparison.json is not in the "
            f"archive; the row reports the measurement that decided it and the "
            f"file that would let a reader recheck the ratio is missing -- the "
            f"row is immutable, so the miss stays advisory",
            rec, loc(rec, '"perf_index"'))


def check_accuracy_claim_content(rep, paths, accc_counts=None):
    """A62: a row's accuracy claim must match the record that produced it.

    A60 asks only whether ``gates/<run_id>/accuracy.json`` is there; it never
    opens it, so the row's own ``accuracy.mode``/``exact``/``total`` were never
    compared with the file it points at.  A reader who trusts the row's 12/12
    has no arm that would notice the artifact saying 11/12.  122 rows have the
    artifact and 259 of their fields are asserted; every one agrees today, so
    this arm is a floor rather than a finding: it fails the first row whose
    claim and record part company.  A row that leaves a field null states
    nothing and is not counted against it.

    ``accc_counts`` is [rows compared, fields compared, fields contradicted].
    """
    accc_counts = accc_counts if accc_counts is not None else []
    accc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        acc = d.get('accuracy')
        if not isinstance(acc, dict):
            continue
        run_id = d.get('run_id')
        if not isinstance(run_id, str) or not run_id:
            continue
        art = os.path.join(gates, run_id, 'accuracy.json')
        if not os.path.isfile(art):
            continue
        try:
            with open(art, encoding='utf-8') as f:
                said = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(said, dict):
            continue
        fields = [(k, acc.get(k), said.get(k)) for k in ('mode', 'exact', 'total')
                  if acc.get(k) is not None]
        if not fields:
            continue
        accc_counts[0] += 1
        bad = [(k, a, b) for k, a, b in fields if a != b]
        accc_counts[1] += len(fields)
        if not bad:
            continue
        accc_counts[2] += len(bad)
        desc = ', '.join(f"{k}: row={a!r} artifact={b!r}" for k, a, b in bad)
        add(rep, run_id, 'WARN', 'A62-accuracy-claim-contradicted',
            f"{run_id} states accuracy {{{desc}}} but "
            f"benchmarks/results/gates/{run_id}/accuracy.json records the "
            f"opposite; the row and the record it cites disagree about the "
            f"check a release decision rests on -- the row is immutable, so "
            f"the disagreement stays advisory",
            rec, loc(rec, '"accuracy"'))


def _standard_contract(doc_text):
    """Read the frozen-benchmark paragraph of RELEASE_STANDARD.md.

    Returns ``(dtype, threads, cases, model_basename)`` with ``None`` for any
    facet the document does not state, so an arm built on it degrades with the
    document instead of guessing.
    """
    dtype = threads = model = None
    cases = None
    m = re.search(r"\|\s*dtype\s*\|\s*([A-Za-z0-9_.]+)\s*\|", doc_text)
    if m:
        dtype = m.group(1).strip()
    m = re.search(r"\|\s*\u7ebf\u7a0b\s*\|[^|]*?torch\s*=\s*([0-9]+)", doc_text)
    if m:
        threads = int(m.group(1))
    m = re.search(r"\|\s*\u6a21\u578b\s*\|\s*`([^`]+)`", doc_text)
    if m:
        model = os.path.basename(m.group(1).rstrip('/'))
    m = re.search(r"\|\s*\u573a\u666f\s*\|([^\n]+)", doc_text)
    if m:
        cases = [c for c in ('decode_b1', 'decode_b8', 'prefill_512')
                 if '`' + c + '`' in m.group(1)]
        cases = cases or None
    return dtype, threads, cases, model


def check_standard_contract(rep, paths, stdc_counts=None):
    """A63: the release standard's frozen benchmark must be what the gates ran.

    ``docs/RELEASE_STANDARD.md`` section 4.1 is the contract every cycle claims
    to measure under -- model, dtype, threads, the three cases -- and nothing
    compared it with a single artifact.  ``contract.dtype`` in particular had no
    witness anywhere: the ledger rows record no dtype, so a bundle could claim
    one precision while the document promised another and both would look
    right.  The arm reads the paragraph, then asks each ``comparison.json``
    whether it ran the document's cases and thread count, and each version
    bundle whether its ``contract`` declares the document's dtype, thread count
    and model.  A facet the paragraph stops stating is skipped rather than
    guessed, and a disagreement is advisory because the records predate the
    arm.

    ``stdc_counts`` is [comparisons compared, manifests compared, contradictions].
    """
    stdc_counts = stdc_counts if stdc_counts is not None else []
    stdc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, 'docs', 'RELEASE_STANDARD.md')
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    versions = os.path.join(repo, 'benchmarks', 'results', 'versions')
    if not os.path.isfile(doc):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    dtype, threads, cases, model = _standard_contract(text)
    if dtype is None and threads is None and cases is None and model is None:
        return
    if os.path.isdir(gates):
        for name in sorted(os.listdir(gates)):
            rec = os.path.join(gates, name, 'comparison.json')
            if not os.path.isfile(rec):
                continue
            try:
                with open(rec, encoding='utf-8') as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            cfg = (d or {}).get('config') if isinstance(d, dict) else None
            if not isinstance(cfg, dict):
                continue
            said = []
            if threads is not None and isinstance(cfg.get('threads'), int) \
                    and cfg['threads'] != threads:
                said.append(f"threads: gate={cfg['threads']} standard={threads}")
            ran = cfg.get('cases')
            if cases is not None and isinstance(ran, list) \
                    and sorted(str(c) for c in ran) != sorted(cases):
                said.append(f"cases: gate={sorted(str(c) for c in ran)} "
                            f"standard={sorted(cases)}")
            stdc_counts[0] += 1
            if not said:
                continue
            stdc_counts[2] += len(said)
            add(rep, name, 'WARN', 'A63-standard-contract-drift',
                f"benchmarks/results/gates/{name}/comparison.json ran "
                f"{'; '.join(said)}, but docs/RELEASE_STANDARD.md 4.1 fixes the "
                f"benchmark every cycle is compared under; a gate that measured "
                f"something else answers a different question than the one the "
                f"standard asks -- the artifact is immutable, so the drift is "
                f"advisory",
                rec, loc(rec, '"config"'))
    if os.path.isdir(versions):
        for name in sorted(os.listdir(versions)):
            rec = os.path.join(versions, name, 'manifest.json')
            if not os.path.isfile(rec):
                continue
            try:
                with open(rec, encoding='utf-8') as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            contract = (d or {}).get('contract') if isinstance(d, dict) else None
            if not isinstance(contract, dict):
                continue
            said = []
            if dtype is not None and contract.get('dtype') is not None \
                    and contract['dtype'] != dtype:
                said.append(f"dtype: bundle={contract['dtype']!r} "
                            f"standard={dtype!r}")
            if threads is not None and isinstance(contract.get('threads'), int) \
                    and contract['threads'] != threads:
                said.append(f"threads: bundle={contract['threads']} "
                            f"standard={threads}")
            if model is not None and isinstance(contract.get('model'), str) \
                    and os.path.basename(contract['model'].rstrip('/')) != model:
                said.append(f"model: bundle={contract['model']!r} "
                            f"standard={model!r}")
            stdc_counts[1] += 1
            if not said:
                continue
            stdc_counts[2] += len(said)
            add(rep, name, 'WARN', 'A63-standard-contract-drift',
                f"benchmarks/results/versions/{name}/manifest.json declares "
                f"{'; '.join(said)}, but docs/RELEASE_STANDARD.md 4.1 fixes the "
                f"benchmark under which every version was measured; a snapshot "
                f"taken under a different contract cannot be chained with the "
                f"versions before it -- the bundle is immutable, so the drift "
                f"is advisory",
                rec, loc(rec, '"contract"'))


STD_THRESHOLD_PATTERNS = (
    ("perf_index", r"`perf_index`\s*\|\s*\*\*\u2265\s*([0-9.]+)\*\*"),
    ("decode_b1", r"`T_b1`\s*\u6bd4\u503c\s*\|\s*\u2265\s*([0-9.]+)"),
    ("decode_b8", r"`T_b8`\s*\u6bd4\u503c\s*\|\s*\u2265\s*([0-9.]+)"),
    ("prefill_512", r"`P_512`\s*\u6bd4\u503c[^|]*\|\s*\u2265\s*([0-9.]+)"),
    ("max_cv", r"CV\uff08\u6bcf\u4e2a\u6307\u6807\uff09\s*\|\s*\u2264\s*([0-9.]+)"),
)


def check_standard_thresholds(rep, paths, stdt_counts=None):
    """A64: the documented gate thresholds must be the ones run_gate.py holds.

    ``docs/RELEASE_STANDARD.md`` states the acceptance thresholds twice -- the
    G3 row of the summary table and section 8's decision table -- and
    ``run_gate.py`` holds the same five numbers as ``CASE_FLOORS`` plus the
    ``--min-perf-index``/``--max-cv`` defaults.  The document is the thing a
    reviewer reads before approving a merge, and no arm compared it with the
    code: A54 resolves the line numbers a document cites, never the values a
    document states.  The arm reads both statements, asks the live module for
    its defaults, and reports any value the two spell differently.  A
    threshold the document stops stating is skipped rather than guessed, and
    the arm never edits either side.

    ``stdt_counts`` is [values compared, agreeing, contradicted].
    """
    stdt_counts = stdt_counts if stdt_counts is not None else []
    stdt_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, 'docs', 'RELEASE_STANDARD.md')
    code = os.path.join(repo, 'scripts', 'run_gate.py')
    if not os.path.isfile(doc) or not os.path.isfile(code):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    try:
        with open(code, encoding='utf-8') as f:
            src = f.read()
    except OSError:
        return
    want = {}
    m = re.search(r"\"--min-perf-index\",\s*type=float,\s*default=([0-9.]+)", src)
    if m:
        want['perf_index'] = float(m.group(1))
    m = re.search(r"\"--max-cv\",\s*type=float,\s*default=([0-9.]+)", src)
    if m:
        want['max_cv'] = float(m.group(1))
    m = re.search(r"CASE_FLOORS\s*=\s*\{([^}]*)\}", src)
    if m:
        for case, value in re.findall(r"\"([a-z0-9_]+)\"\s*:\s*([0-9.]+)", m.group(1)):
            want[case] = float(value)
    for key, pattern in STD_THRESHOLD_PATTERNS:
        m = re.search(pattern, text)
        target = want.get(key)
        if not m or target is None:
            continue
        said = float(m.group(1))
        stdt_counts[0] += 1
        if abs(said - float(target)) < 1e-9:
            stdt_counts[1] += 1
            continue
        stdt_counts[2] += 1
        add(rep, 'RELEASE_STANDARD', 'WARN', 'A64-standard-threshold-drift',
            f"docs/RELEASE_STANDARD.md states {key} = {said}, but scripts/run_gate.py "
            f"holds {float(target)!r}; the threshold a reviewer reads is not the "
            f"threshold the gate applies, so a merge could be judged by a number "
            f"the standard does not state -- neither side is changed here, the "
            f"drift is advisory",
            doc, loc(doc, m.group(0)[:40]))


A65_CASES = ("decode_b1", "decode_b8", "prefill_512")
#: The key each case's pooled ratio is stored under; ``decide()`` reads exactly
#: these two names, and prefill's ratio runs baseline-over-candidate because it
#: is a latency.
A65_RATIO_KEYS = {
    "decode_b1": "ratio_tok_s",
    "decode_b8": "ratio_tok_s",
    "prefill_512": "ratio_ttft_base_over_candidate",
}
A65_INDEX_TOL = (1e-9, 1e-12)   # same replay tolerance A11 gives a re-derived index


def _a65_positive(value):
    """``value`` as a finite float > 0, else ``None`` (a ratio must be usable)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        return None
    return value


def _a65_geomean(values):
    """The three-case index ``run_gate.py`` computes, from the ratios it used."""
    return (values[0] * values[1] * values[2]) ** (1.0 / 3.0)


def check_gate_arithmetic(rep, paths, gatr_counts=None):
    """A65: a gate's stated index must be the product its own ratios give.

    Every ``comparison.json`` states its verdict's number twice over: once per
    round as ``rounds[i].perf_index`` beside that round's three case ratios, and
    once at the top beside the pooled ratios in ``metrics``.  ``run_gate.decide``
    forms both by one cube root of a product, so the artifact is arithmetically
    self-checking -- yet nothing re-read it.  A11 replays a *ledger row's*
    samples and only for accepted rows, A12 compares the row with the artifact
    it was copied from (both sides move together if the copy is faithful), and
    A51/A52 bind the row's number to the artifact's without dividing anything.
    A file whose ratios and index disagree would therefore pass every arm: the
    index decides the release, and the ratios are the only evidence for it.

    The arm divides the ratios the file states and compares the result with the
    index the file states; it never recomputes a ratio from samples (that is
    A11's job and needs ``collect``'s exact windowing).  A round that lost a
    case, or a ratio that is not a usable positive number, is skipped rather
    than guessed -- ``decide`` records no index in that case either.

    ``gatr_counts`` is [comparisons read, identities checked, contradicted].
    """
    gatr_counts = gatr_counts if gatr_counts is not None else []
    gatr_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, 'comparison.json')
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        gatr_counts[0] += 1
        # Per round: the round's own index vs the round's own three ratios.
        rounds = data.get('rounds')
        if isinstance(rounds, list):
            for row in rounds:
                if not isinstance(row, dict):
                    continue
                ratios = [_a65_positive(row.get(case)) for case in A65_CASES]
                if any(r is None for r in ratios):
                    continue
                stated = _a65_positive(row.get('perf_index'))
                if stated is None:
                    continue
                gatr_counts[1] += 1
                derived = _a65_geomean(ratios)
                if math.isclose(stated, derived, rel_tol=A65_INDEX_TOL[0],
                                abs_tol=A65_INDEX_TOL[1]):
                    continue
                gatr_counts[2] += 1
                add(rep, name, 'WARN', 'A65-gate-arithmetic-drift',
                    f"{name} round {row.get('round')!r} states perf_index={stated!r} "
                    f"but its own case ratios "
                    f"({ratios[0]!r}, {ratios[1]!r}, {ratios[2]!r}) give "
                    f"{derived!r}; the index is what a release is judged on, and "
                    f"this one does not follow from the evidence beside it",
                    path, loc(path, '"perf_index"'))
        # Top level: the recorded verdict number vs the pooled case ratios.
        metrics = data.get('metrics')
        if not isinstance(metrics, dict):
            continue
        ratios = []
        for case in A65_CASES:
            block = metrics.get(case)
            if not isinstance(block, dict):
                ratios = []
                break
            ratios.append(_a65_positive(block.get(A65_RATIO_KEYS[case])))
        if not ratios or any(r is None for r in ratios):
            continue
        stated = _a65_positive(data.get('perf_index'))
        if stated is None:
            continue
        gatr_counts[1] += 1
        derived = _a65_geomean(ratios)
        if math.isclose(stated, derived, rel_tol=A65_INDEX_TOL[0],
                        abs_tol=A65_INDEX_TOL[1]):
            continue
        gatr_counts[2] += 1
        add(rep, name, 'WARN', 'A65-gate-arithmetic-drift',
            f"{name} states perf_index={stated!r} but the pooled case ratios in "
            f"its own metrics block ({ratios[0]!r}, {ratios[1]!r}, {ratios[2]!r}) "
            f"give {derived!r}; every arm that reads this number trusts it, and "
            f"the artifact's own evidence contradicts it",
            path, loc(path, '"perf_index"'))


A66_DISPERSION_FIELDS = (
    # (recorded cv field, the vector it must be the dispersion of)
    ("primary_tok_s_cv", "primary_tok_s_values"),
    ("ttft_cv", "ttft_values"),
)
A66_TOL = (1e-9, 1e-12)


def _a66_cv(values):
    """``run_gate.cv``: population stdev over the finite positive samples."""
    if not isinstance(values, list):
        return None
    clean = [v for v in values
             if isinstance(v, (int, float)) and not isinstance(v, bool)
             and math.isfinite(v) and v > 0]
    if len(clean) < 2:
        return None
    mean = statistics.fmean(clean)
    return statistics.pstdev(clean) / mean if mean else None


def check_sample_dispersion(rep, paths, dispr_counts=None):
    """A66: the dispersion a gate hard-fails on must be its own samples'.

    ``run_gate.decide`` refuses a run on two numbers it never re-derives:
    ``samples < --min-samples`` and ``primary_tok_s_cv``/``ttft_cv`` above
    ``--max-cv``.  Both are fields of the same block that stores the vectors
    they summarise -- ``samples = len(primary)`` and
    ``cv = pstdev(values)/mean(values)`` in ``collect`` -- so the artifact is
    arithmetically self-checking, and the CV ceiling is the one that decides
    most cycles: it refuses roughly 77% of same-code draw pairs, which is why a
    change needs ~5% real effect to survive.  A file whose recorded CV was
    smaller than the dispersion of its own samples would clear that ceiling
    while the samples say it should not, and no arm would notice: A11 replays
    *ratios* from the vectors and only for accepted rows, A12 compares the row
    with the artifact it was copied from, A62 reads accuracy, A65 divides
    ratios into the index.  The three numbers here have no other witness.

    The arm recomputes each recorded claim from the vector stored beside it in
    the same block, in ``run_gate.cv``'s own definition (population stdev over
    finite positive samples; ``None`` when fewer than two survive).  A claim
    that is ``None`` where the vector also yields ``None`` agrees -- a
    one-sample run records no CV, and ``decide`` fails it separately on
    ``samples``.

    ``dispr_counts`` is [comparisons read, claims compared, contradicted].
    """
    dispr_counts = dispr_counts if dispr_counts is not None else []
    dispr_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, 'comparison.json')
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        metrics = data.get('metrics')
        if not isinstance(metrics, dict):
            continue
        dispr_counts[0] += 1
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ('baseline', 'candidate'):
                item = block.get(side)
                if not isinstance(item, dict):
                    continue
                # The sample count the gate tests against --min-samples.
                values = item.get('primary_tok_s_values')
                if isinstance(values, list) and 'samples' in item:
                    dispr_counts[1] += 1
                    if item['samples'] != len(values):
                        dispr_counts[2] += 1
                        add(rep, name, 'WARN', 'A66-dispersion-drift',
                            f"{name} {case}.{side} states samples={item['samples']!r} "
                            f"but keeps {len(values)} primary sample(s); the sample "
                            f"floor is checked against this field, so a count that "
                            f"does not match the vector can clear it while the "
                            f"measurement is short",
                            path, loc(path, '"samples"'))
                for field, key in A66_DISPERSION_FIELDS:
                    if field not in item:
                        continue
                    derived = _a66_cv(item.get(key))
                    stated = item[field]
                    if stated is None and derived is None:
                        dispr_counts[1] += 1
                        continue
                    dispr_counts[1] += 1
                    if (stated is None) != (derived is None):
                        dispr_counts[2] += 1
                        add(rep, name, 'WARN', 'A66-dispersion-drift',
                            f"{name} {case}.{side} records {field}={stated!r} but its "
                            f"{key} give {derived!r}; the CV ceiling is a hard failure "
                            f"and it reads this field, so the artifact could report a "
                            f"quiet run over samples that are not quiet",
                            path, loc(path, '"' + field + '"'))
                        continue
                    if stated is None:
                        continue
                    if math.isclose(float(stated), float(derived),
                                    rel_tol=A66_TOL[0], abs_tol=A66_TOL[1]):
                        continue
                    dispr_counts[2] += 1
                    add(rep, name, 'WARN', 'A66-dispersion-drift',
                        f"{name} {case}.{side} records {field}={float(stated)!r} but its "
                        f"{key} give {float(derived)!r}; the CV ceiling is a hard "
                        f"failure and it reads this field, so the artifact could "
                        f"report a quiet run over samples that are not quiet",
                        path, loc(path, '"' + field + '"'))


def _a67_first_mismatch(expected, actual):
    """Index of the first token where two id lists part, or ``None`` if equal."""
    for index in range(min(len(expected), len(actual))):
        if expected[index] != actual[index]:
            return index
    if len(expected) != len(actual):
        return min(len(expected), len(actual))
    return None


def check_accuracy_rows(rep, paths, accr_counts=None):
    """A67: an accuracy verdict's summary must be the case rows beneath it.

    ``gates/<run_id>/accuracy.json`` is the artifact that decides 12/12, and it
    states its verdict twice: once as a summary (``total``, ``exact``,
    ``passed``) and once as a row per case carrying the expected and actual
    token ids, that row's own ``exact`` flag and a ``first_mismatch`` index.
    Nothing re-read the summary against the rows.  A62 compares a *ledger row's*
    accuracy claim with this file's top-level fields, so a file whose summary
    said ``exact: 12`` while one of its rows kept unequal token ids would agree
    with the record it produced and pass every arm -- the accuracy gate would
    report a perfect run over its own contradicting evidence.

    The arm recounts what the rows say: ``total`` must be the row count,
    ``exact`` the number of rows flagged exact, ``passed`` must follow from
    those two, and each row's ``exact``/``first_mismatch`` must follow from its
    own two id lists.  Ids are compared as recorded -- the arm never re-runs the
    model, and a row that keeps no id lists is skipped rather than guessed.
    ``token_agreement`` is left alone: its definition is a per-token ratio this
    arm does not re-derive.

    ``accr_counts`` is [accuracy files read, case rows read, contradicted claims].
    """
    accr_counts = accr_counts if accr_counts is not None else []
    accr_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, 'accuracy.json')
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        rows = data.get('cases')
        if not isinstance(rows, list):
            continue
        accr_counts[0] += 1
        exact_rows = [r for r in rows
                      if isinstance(r, dict) and r.get('exact') is True]
        # A row's flag must follow from the two id lists it keeps.
        for row in rows:
            if not isinstance(row, dict):
                continue
            expected = row.get('expected_token_ids')
            actual = row.get('actual_token_ids')
            if not isinstance(expected, list) or not isinstance(actual, list):
                continue
            accr_counts[1] += 1
            want_flag = expected == actual
            want_index = _a67_first_mismatch(expected, actual)
            if (row.get('exact') is True) != want_flag:
                accr_counts[2] += 1
                add(rep, name, 'WARN', 'A67-accuracy-row-drift',
                    f"{name}/accuracy.json case {row.get('id')!r} records "
                    f"exact={row.get('exact')!r} but its own expected and actual "
                    f"token ids are {'equal' if want_flag else 'not equal'}; the "
                    f"12/12 gate is counted from this flag, so a row can pass "
                    f"while its own tokens disagree",
                    path, loc(path, '"exact"'))
            if row.get('first_mismatch') != want_index:
                accr_counts[2] += 1
                add(rep, name, 'WARN', 'A67-accuracy-row-drift',
                    f"{name}/accuracy.json case {row.get('id')!r} records "
                    f"first_mismatch={row.get('first_mismatch')!r} but its own id "
                    f"lists part at {want_index!r}; the row's account of where it "
                    f"diverged does not follow from the tokens it kept",
                    path, loc(path, '"first_mismatch"'))
        # The summary must be a count of those rows.
        if 'total' in data and data['total'] != len(rows):
            accr_counts[2] += 1
            add(rep, name, 'WARN', 'A67-accuracy-row-drift',
                f"{name}/accuracy.json states total={data['total']!r} but keeps "
                f"{len(rows)} case row(s); the 12/12 gate divides by this number",
                path, loc(path, '"total"'))
        if 'exact' in data and data['exact'] != len(exact_rows):
            accr_counts[2] += 1
            add(rep, name, 'WARN', 'A67-accuracy-row-drift',
                f"{name}/accuracy.json states exact={data['exact']!r} but only "
                f"{len(exact_rows)} of its {len(rows)} case row(s) are flagged "
                f"exact; the verdict is counted from this number, not from the rows",
                path, loc(path, '"exact"'))
        if 'passed' in data and 'exact' in data and 'total' in data:
            want_passed = data['exact'] == data['total'] and data['total'] != 0
            if data['passed'] is not want_passed:
                accr_counts[2] += 1
                add(rep, name, 'WARN', 'A67-accuracy-row-drift',
                    f"{name}/accuracy.json states passed={data['passed']!r} with "
                    f"exact={data['exact']!r} of total={data['total']!r}, which "
                    f"does not follow; the merge gate reads this boolean",
                    path, loc(path, '"passed"'))


#: The committed ground truth the accuracy gate certifies against. The standard
#: forbids editing it, and no arm read it: every accuracy artifact restates its
#: cases and pins its digest.
A68_GOLDEN = os.path.join('benchmarks', 'golden', 'golden.json')


def _a68_golden(repo):
    """``(file sha256, golden dict)`` for the committed golden, or ``None``."""
    path = os.path.join(repo, A68_GOLDEN)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, 'rb') as f:
            blob = f.read()
    except OSError:
        return None
    try:
        data = json.loads(blob.decode('utf-8'))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return hashlib.sha256(blob).hexdigest(), data


def check_accuracy_ground_truth(rep, paths, accg_counts=None):
    """A68: an accuracy verdict must be measured against the committed golden.

    ``accuracy.json`` is where the 12/12 gate is decided, and it carries three
    claims about the ground truth it used: a ``golden_sha256`` digest, the
    ``model_sha256`` it ran, and a row per case with that case's ``prompt`` and
    ``expected_token_ids`` copied from the golden.  A67 recounts the summary
    from those rows and A62 compares a ledger row's claim with the summary, but
    both trust the rows' expectations: nothing asked whether the expectation is
    the golden's.  A run that certified against a privately regenerated
    expectation -- or against a golden edited after the fact -- would look
    perfect from the summary down.

    The arm reads ``benchmarks/golden/golden.json`` (the path the standard
    freezes), hashes the committed bytes, and asks each artifact whether its
    digest is that hash, whether the model it ran is the golden's model, and
    whether every case it names keeps the golden's prompt and expected ids.  A
    case the golden does not define, or a golden that will not parse, is
    skipped rather than guessed; the arm never writes either side.

    ``accg_counts`` is [accuracy files read, claims compared, contradicted].
    """
    accg_counts = accg_counts if accg_counts is not None else []
    accg_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    found = _a68_golden(repo)
    if found is None:
        return
    digest, golden = found
    cases = {}
    for case in golden.get('accuracy_cases') or []:
        if isinstance(case, dict) and isinstance(case.get('id'), str):
            cases[case['id']] = case
    model = golden.get('model') if isinstance(golden.get('model'), dict) else {}
    want_model = model.get('model_sha256')
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, 'accuracy.json')
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        accg_counts[0] += 1
        if 'golden_sha256' in data:
            accg_counts[1] += 1
            if data['golden_sha256'] != digest:
                accg_counts[2] += 1
                add(rep, name, 'WARN', 'A68-accuracy-ground-truth',
                    f"{name}/accuracy.json pins golden_sha256="
                    f"{str(data['golden_sha256'])[:12]!r} but "
                    f"benchmarks/golden/golden.json hashes to {digest[:12]!r}; the "
                    f"verdict was certified against a ground truth the repository "
                    f"does not contain",
                    path, loc(path, '"golden_sha256"'))
        if want_model and 'model_sha256' in data:
            accg_counts[1] += 1
            if data['model_sha256'] != want_model:
                accg_counts[2] += 1
                add(rep, name, 'WARN', 'A68-accuracy-ground-truth',
                    f"{name}/accuracy.json ran model "
                    f"{str(data['model_sha256'])[:12]!r} but the golden was recorded "
                    f"on {want_model[:12]!r}; 12/12 against a different model says "
                    f"nothing about this one",
                    path, loc(path, '"model_sha256"'))
        for row in data.get('cases') or []:
            if not isinstance(row, dict):
                continue
            case = cases.get(row.get('id'))
            if case is None:
                continue
            accg_counts[1] += 1
            if row.get('prompt') != case.get('prompt'):
                accg_counts[2] += 1
                add(rep, name, 'WARN', 'A68-accuracy-ground-truth',
                    f"{name}/accuracy.json case {row.get('id')!r} states a prompt the "
                    f"golden does not: {str(row.get('prompt'))[:40]!r} vs "
                    f"{str(case.get('prompt'))[:40]!r}; the run measured a different "
                    f"question than the one the archive froze",
                    path, loc(path, '"prompt"'))
            accg_counts[1] += 1
            if row.get('expected_token_ids') != case.get('expected_token_ids'):
                accg_counts[2] += 1
                add(rep, name, 'WARN', 'A68-accuracy-ground-truth',
                    f"{name}/accuracy.json case {row.get('id')!r} expects token ids "
                    f"the golden does not hold; the 12/12 flag is measured against "
                    f"this expectation, so an expectation the repository never froze "
                    f"can certify anything",
                    path, loc(path, '"expected_token_ids"'))


A69_VECTORS = (
    # (block field, the raw field collect copies it from; ``None`` means the
    # primary vector, whose source is decode_tok_s when the case has it and
    # out_tok_s otherwise -- exactly collect's own choice)
    ("ttft_values", "ttft_p50_ms"),
    ("primary_tok_s_values", None),
)


def _a69_multiset(values):
    out = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return out


def check_surviving_samples(rep, paths, surv_counts=None):
    """A69: the samples a gate kept must come from the raw run it archived.

    ``comparison.json``'s ``metrics`` block keeps a filtered view of the
    measurement: ``collect`` drops non-finite and non-positive reps and then
    records the survivors as ``primary_tok_s_values``/``ttft_values``.  The
    unfiltered reps live beside it in ``raw.json``, and ``raw.json`` had no
    reader at all -- no arm in this file mentions it.  Every downstream number
    (the pooled ratios, the CV, the index, the verdict) is computed from the
    kept vector, so the one thing that can be checked about that vector is
    whether it is drawn from the run the archive kept: a vector carrying a
    value the raw run never produced would make all of them unverifiable while
    the file still looked complete.

    The arm walks each ``comparison.json`` that has a ``raw.json`` beside it and
    asks, per case and side, whether every kept value appears in the raw list
    the vector claims to summarise -- as a multiset, so a duplicated value must
    have been measured twice.  Values are compared as recorded; the arm never
    recomputes a ratio and never reads a sample the run did not keep.  A
    comparison with no ``raw.json`` (4 of the archive's 69 predate it) is
    skipped, and a raw entry that keeps no numeric field is simply not a
    candidate source.

    ``surv_counts`` is [comparisons with raw.json, values traced, not found].
    """
    surv_counts = surv_counts if surv_counts is not None else []
    surv_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, 'comparison.json')
        raw_path = os.path.join(gates, name, 'raw.json')
        if not os.path.isfile(path) or not os.path.isfile(raw_path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            with open(raw_path, encoding='utf-8') as f:
                raw = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(raw, dict):
            continue
        metrics = data.get('metrics')
        if not isinstance(metrics, dict):
            continue
        surv_counts[0] += 1
        for case in sorted(metrics):
            block = metrics[case]
            if not isinstance(block, dict):
                continue
            for side in ('baseline', 'candidate'):
                item = block.get(side)
                reps = (raw.get(side) or {}).get(case) if isinstance(raw.get(side), dict) else None
                if not isinstance(item, dict) or not isinstance(reps, list):
                    continue
                rows = [r for r in reps if isinstance(r, dict)]
                has_decode = any(_a65_positive(r.get('decode_tok_s')) is not None
                                 for r in rows)
                for field, source in A69_VECTORS:
                    values = item.get(field)
                    if not isinstance(values, list):
                        continue
                    if source is None:
                        source = 'decode_tok_s' if has_decode else 'out_tok_s'
                    pool = _a69_multiset(r.get(source) for r in rows
                                         if _a65_positive(r.get(source)) is not None)
                    for value in values:
                        surv_counts[1] += 1
                        if pool.get(value, 0) <= 0:
                            surv_counts[2] += 1
                            add(rep, name, 'WARN', 'A69-sample-not-in-raw',
                                f"{name} {case}.{side} keeps {value!r} among its "
                                f"{field}, but no {source} entry in the raw.json "
                                f"beside it holds that value; every ratio and CV is "
                                f"computed from this vector, so a survivor the run "
                                f"never measured leaves all of them unverifiable",
                                path, loc(path, '"' + field + '"'))
                            break
                        pool[value] -= 1


A70_FLAGS = (
    # (the flag the command line recorded, the config key it should describe)
    ("--reps", "reps"),
    ("--rounds", "rounds"),
)


def _a70_flags(argv):
    """``argv`` as a dict; a bare flag (``--accuracy``) keeps ``True``."""
    out = {}
    index = 0
    while index < len(argv):
        text = str(argv[index])
        if not text.startswith('--'):
            index += 1
            continue
        if '=' in text:
            key, value = text.split('=', 1)
            out[key] = value
        elif index + 1 < len(argv) and not str(argv[index + 1]).startswith('--'):
            out[text] = str(argv[index + 1])
            index += 1
        else:
            out[text] = True
        index += 1
    return out


def _a70_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def check_gate_command(rep, paths, cmd_counts=None):
    """A70: the command line a row recorded must be the run its config describes.

    ``provenance.argv`` is the archive's only record of *how* a gate was
    invoked, and ``config`` is the archive's only record of what that invocation
    meant: reps, rounds and whether accuracy ran.  Two of the seventeen readers
    of ``argv`` in this file take a single flag out of it -- ``--baseline-ref``
    and ``--model`` -- and nothing compared the rest with ``config``.  A row
    whose command line said ``--rounds 2`` while its config and its ``rounds``
    array both said 4 would have a dispersion estimate and a consistency check
    computed over a run of half the length the row claims, and every arm would
    still pass, because each number is internally consistent with the record
    that produced it.

    The arm therefore asks four things of every row that keeps both a command
    line and a config: ``--reps`` must be ``config.reps``, ``--rounds`` must be
    ``config.rounds``, the presence of ``--accuracy`` must match
    ``config.accuracy``, and ``config.rounds`` must be the number of round rows
    the ledger actually stored.  Values are compared as recorded; a flag the
    command line omits, or a config key the row does not carry, is skipped
    rather than accused, because a legacy row only records what its writer knew.

    ``cmd_counts`` is [rows with a command line, identities compared, drift].
    """
    cmd_counts = cmd_counts if cmd_counts is not None else []
    cmd_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        if not isinstance(run_id, str) or not run_id:
            continue
        provenance = d.get('provenance')
        config = d.get('config')
        if not isinstance(provenance, dict) or not isinstance(config, dict):
            continue
        argv = provenance.get('argv')
        if not isinstance(argv, list):
            continue
        flags = _a70_flags(argv)
        rounds = d.get('rounds')
        cmd_counts[0] += 1
        bad = []
        for flag, key in A70_FLAGS:
            said = _a70_int(flags.get(flag)) if flag in flags else None
            want = _a70_int(config.get(key))
            if said is None or want is None:
                continue
            cmd_counts[1] += 1
            if said != want:
                bad.append(f"{flag} {said} vs config.{key} {want}")
        if '--accuracy' in flags or config.get('accuracy') is not None:
            cmd_counts[1] += 1
            if bool(flags.get('--accuracy')) != bool(config.get('accuracy')):
                bad.append(f"--accuracy {'present' if flags.get('--accuracy') else 'absent'}"
                           f" vs config.accuracy {config.get('accuracy')!r}")
        if isinstance(rounds, list):
            want = _a70_int(config.get('rounds'))
            if want is not None:
                cmd_counts[1] += 1
                if len(rounds) != want:
                    bad.append(f"config.rounds {want} vs {len(rounds)} stored round row(s)")
        if not bad:
            continue
        cmd_counts[2] += len(bad)
        add(rep, run_id, 'WARN', 'A70-gate-command-drift',
            f"{run_id} records a command line and a config that disagree: "
            f"{'; '.join(bad)}; the command line is the archive's only record of "
            f"how the run was invoked, so a config the invocation does not "
            f"describe leaves the rep count, the round count and the accuracy "
            f"flag unverifiable -- the row is immutable, so the drift stays "
            f"advisory",
            rec, loc(rec, '"provenance"'))


A71_FLOOR_CASES = ("decode_b1", "decode_b8", "prefill_512")
#: (config path, the source pattern run_gate.py states it with, its kind)
A71_CONDITIONS = (
    (("min_perf_index",), r'"--min-perf-index",\s*type=float,\s*default=([0-9.]+)', 'float'),
    (("max_cv",), r'"--max-cv",\s*type=float,\s*default=([0-9.]+)', 'float'),
    (("min_samples",), r'"--min-samples",\s*type=int,\s*default=([0-9]+)', 'int'),
    (("cooldown",), r'"--cooldown",\s*type=float,\s*default=([0-9.]+)', 'float'),
    (("burn_in",), r'"--burn-in",\s*type=int,\s*default=([0-9]+)', 'int'),
    (("sentinel_min_ratio",), r'"--sentinel-min-ratio",\s*type=float,\s*default=([0-9.]+)', 'float'),
    (("sentinel_max_cv",), r'"--sentinel-max-cv",\s*type=float,\s*default=([0-9.]+)', 'float'),
    (("consistency", "rule"), r'CONSISTENCY_RULE\s*=\s*"([a-z]+)"', 'text'),
    (("consistency", "threshold"), r'CONSISTENCY_THRESHOLD\s*=\s*([0-9.]+)', 'float'),
)
A71_TOL = 1e-9


def _a71_source_conditions(src):
    """The acceptance function ``run_gate.py`` states, as ``{"a.b": value}``.

    Read out of the source text rather than by importing the module: the gate
    script pulls in torch through its imports, and this arm runs beside the
    archive, not inside a benchmark.  A pattern that stops matching yields no
    value, and the arm then skips that key instead of guessing -- the checker
    degrades with the source it reads.
    """
    out = {}
    m = re.search(r"CASE_FLOORS\s*=\s*\{([^}]*)\}", src)
    if m:
        for case, value in re.findall(r'"([a-z0-9_]+)"\s*:\s*([0-9.]+)', m.group(1)):
            out['floors.' + case] = float(value)
    for keys, pattern, kind in A71_CONDITIONS:
        m = re.search(pattern, src)
        if not m:
            continue
        text = m.group(1)
        if kind == 'float':
            try:
                out['.'.join(keys)] = float(text)
            except ValueError:
                continue
        elif kind == 'int':
            try:
                out['.'.join(keys)] = int(text)
            except ValueError:
                continue
        else:
            out['.'.join(keys)] = text
    return out


def _a71_same(said, want, kind):
    if kind == 'float':
        try:
            return abs(float(said) - float(want)) < A71_TOL
        except (TypeError, ValueError):
            return False
    if kind == 'int':
        try:
            return int(said) == int(want)
        except (TypeError, ValueError):
            return False
    return str(said) == str(want)


def check_gate_conditions(rep, paths, gcond_counts=None):
    """A71: the acceptance function a row recorded must be the one still enforced.

    Every gate writes the thresholds it was judged by into ``comparison.json``'s
    ``config`` -- the per-case floors, the perf-index bar, the CV ceiling, the
    consistency rule, the sentinel limits, the burn-in and cooldown -- precisely
    so the verdict travels with the measurement.  ``run_gate.py`` states the same
    numbers as ``CASE_FLOORS`` and its argparse defaults, and A64 compares those
    with ``docs/RELEASE_STANDARD.md``.  Nothing compared the *recorded* config
    with the source: a row whose config carried a looser floor than the script
    holds would report a pass the script would no longer grant, and every arm
    would agree with it, because the artifact is internally consistent.  The
    archive's bar is the thing a release rests on, and it was only ever checked
    in the two documents that describe it.

    The arm reads ``run_gate.py``'s source, then asks of every row that carries
    a ``config`` whether each of the twelve recorded values is the one the source
    states.  A key the row does not record, or a pattern the source no longer
    matches, is skipped rather than accused.  The comparison is advisory: the
    rows are immutable, so a historical run under a different bar is reported,
    never rewritten.

    ``gcond_counts`` is [rows with a config, values compared, drift].
    """
    gcond_counts = gcond_counts if gcond_counts is not None else []
    gcond_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    code = os.path.join(repo, 'scripts', 'run_gate.py')
    if not os.path.isdir(ledger) or not os.path.isfile(code):
        return
    try:
        with open(code, encoding='utf-8') as f:
            src = f.read()
    except OSError:
        return
    want = _a71_source_conditions(src)
    if not want:
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        config = d.get('config')
        if not isinstance(run_id, str) or not run_id or not isinstance(config, dict):
            continue
        gcond_counts[0] += 1
        bad = []
        for keys, _pattern, kind in A71_CONDITIONS:
            node, missing = config, False
            for key in keys:
                if not isinstance(node, dict) or key not in node:
                    missing = True
                    break
                node = node[key]
            if missing:
                continue
            target = want.get('.'.join(keys))
            if target is None:
                continue
            gcond_counts[1] += 1
            if not _a71_same(node, target, kind):
                bad.append(f"{'.'.join(keys)}: config={node!r} run_gate={target!r}")
        floors = config.get('floors')
        if isinstance(floors, dict):
            for case in A71_FLOOR_CASES:
                if case not in floors:
                    continue
                target = want.get('floors.' + case)
                if target is None:
                    continue
                gcond_counts[1] += 1
                if not _a71_same(floors[case], target, 'float'):
                    bad.append(f"floors.{case}: config={floors[case]!r} "
                               f"run_gate={target!r}")
        if not bad:
            continue
        gcond_counts[2] += len(bad)
        add(rep, run_id, 'WARN', 'A71-gate-condition-drift',
            f"{run_id} was judged by an acceptance function scripts/run_gate.py no "
            f"longer states: {'; '.join(bad)}; the config is the artifact's own "
            f"record of the bar its verdict was measured against, so a bar the "
            f"source has moved away from leaves the decision resting on a "
            f"threshold nobody enforces -- the row is immutable, so the drift "
            f"stays advisory",
            rec, loc(rec, '"config"'))


A72_RUNNERS = ("benchmarks/bench_gate.py", "benchmarks/check_accuracy.py")
#: The doc's word for a zero-temperature draw, and the temperature it means.
A72_GREEDY_TEMPERATURE = 0.0


def _a72_calls(src):
    """Every ``SamplingParams(...)`` call's argument text, parens balanced.

    A non-greedy regex stops at the first ``)``, which lands inside
    ``len(case["expected_token_ids"])`` in the accuracy runner and silently
    hides the ``ignore_eos`` that follows it.  The scanner therefore walks the
    source once, tracking depth from the opening paren, so a nested call is part
    of the site rather than the end of it.
    """
    out = []
    start = src.find("SamplingParams(")
    while start >= 0:
        index = start + len("SamplingParams(")
        depth = 1
        quote = None
        while index < len(src) and depth:
            ch = src[index]
            if quote:
                if ch == '\\':
                    index += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in ('"', "'"):
                quote = ch
            elif ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            index += 1
        out.append(src[start + len("SamplingParams("):index - 1])
        start = src.find("SamplingParams(", index)
    return out


def check_sampling_contract(rep, paths, sample_counts=None):
    """A72: the standard's sampling statement must be the one the runners make.

    ``docs/RELEASE_STANDARD.md``'s frozen-benchmark table states how every
    measured draw was produced -- ``greedy``, ``ignore_eos=True``, ``seed=0`` --
    and that one line is the whole record of the sampling contract: it is what
    makes a decode rate and an exact-match accuracy comparable across cycles.
    A63 reads the same table for dtype, threads, model and cases, and stops
    there; nothing compared the sampling claim with the code that samples.
    ``benchmarks/bench_gate.py`` builds two ``SamplingParams`` (one per measured
    draw, one in ``warm``), ``benchmarks/check_accuracy.py`` builds the third,
    and ``benchmarks/golden/golden.json``'s ``generation`` block restates the
    temperature and the eos flag for the frozen cases.  A runner sampling at
    temperature 0.5, or a golden regenerated without ``ignore_eos``, would leave
    every rate and every 12/12 in the archive measured under a contract the
    standard does not state, and all of them would still agree with each other.

    The arm parses the document once, then asks of each ``SamplingParams`` call
    site whether its temperature is the zero the word ``greedy`` names and its
    ``ignore_eos`` is the flag the document states; of each runner that seeds
    torch whether the seed is the document's; and of the golden's ``generation``
    block whether it restates the same two values.  A value a site does not
    spell is skipped rather than guessed -- the arm degrades with the code it
    reads.

    STATED LIMIT: the document's ``seed=0`` is satisfied by the runners'
    ``torch.manual_seed(0)``, which seeds torch rather than the sampler.  At
    temperature zero the sampler's own RNG is unused except for tie-breaking, so
    the arm binds the number the standard states to the only seed statement the
    code makes; it does not prove a sampler RNG was seeded.

    ``sample_counts`` is [runners read, values compared, drift].
    """
    sample_counts = sample_counts if sample_counts is not None else []
    sample_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, 'docs', 'RELEASE_STANDARD.md')
    golden = os.path.join(repo, 'benchmarks', 'golden', 'golden.json')
    if not os.path.isfile(doc):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    m = re.search(r"\|\s*\u91c7\u6837\s*\|([^\n]*)", text)
    if not m:
        return
    row = m.group(1)
    greedy = 'greedy' in row
    m = re.search(r"ignore_eos\s*=\s*(True|False)", row)
    want_eos = None if not m else (m.group(1) == 'True')
    m = re.search(r"seed\s*=\s*([0-9]+)", row)
    want_seed = None if not m else int(m.group(1))
    if not greedy and want_eos is None and want_seed is None:
        return
    for rel in A72_RUNNERS:
        path = os.path.join(repo, rel)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                src = f.read()
        except OSError:
            continue
        sample_counts[0] += 1
        bad = []
        if greedy or want_eos is not None:
            for call in _a72_calls(src):
                if greedy:
                    m = re.search(r"temperature\s*=\s*(-?[0-9.]+)", call)
                    if m:
                        sample_counts[1] += 1
                        if abs(float(m.group(1)) - A72_GREEDY_TEMPERATURE) > 1e-9:
                            bad.append(f"temperature={m.group(1)} at a SamplingParams "
                                       f"site while the standard says greedy")
                if want_eos is not None:
                    m = re.search(r"ignore_eos\s*=\s*(True|False)", call)
                    if m:
                        sample_counts[1] += 1
                        if (m.group(1) == 'True') != want_eos:
                            bad.append(f"ignore_eos={m.group(1)} at a SamplingParams "
                                       f"site while the standard says "
                                       f"ignore_eos={want_eos}")
        if want_seed is not None:
            seeds = re.findall(r"torch\.manual_seed\(([0-9]+)\)", src)
            for seed in seeds:
                sample_counts[1] += 1
                if int(seed) != want_seed:
                    bad.append(f"torch.manual_seed({seed}) while the standard says "
                               f"seed={want_seed}")
        if not bad:
            continue
        sample_counts[2] += len(bad)
        add(rep, rel, 'WARN', 'A72-sampling-contract-drift',
            f"{rel} samples under a contract docs/RELEASE_STANDARD.md does not "
            f"state: {'; '.join(bad)}; the sampling line is the archive's only "
            f"record of how every rate and every exact match was produced, so a "
            f"runner that departs from it leaves the whole archive measured under "
            f"a contract nobody declared",
            path, loc(path, 'SamplingParams'))
    if os.path.isfile(golden) and (greedy or want_eos is not None):
        try:
            with open(golden, encoding='utf-8') as f:
                frozen = json.load(f)
        except (OSError, ValueError):
            return
        generation = frozen.get('generation') if isinstance(frozen, dict) else None
        if isinstance(generation, dict):
            bad = []
            if greedy:
                value = generation.get('temperature')
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    sample_counts[1] += 1
                    if abs(float(value) - A72_GREEDY_TEMPERATURE) > 1e-9:
                        bad.append(f"golden generation.temperature={value!r} while the "
                                   f"standard says greedy")
            if want_eos is not None and 'ignore_eos' in generation:
                sample_counts[1] += 1
                if bool(generation.get('ignore_eos')) != want_eos:
                    bad.append(f"golden generation.ignore_eos="
                               f"{generation.get('ignore_eos')!r} while the standard "
                               f"says ignore_eos={want_eos}")
            if bad:
                sample_counts[2] += len(bad)
                add(rep, 'golden', 'WARN', 'A72-sampling-contract-drift',
                    f"benchmarks/golden/golden.json restates a sampling contract "
                    f"docs/RELEASE_STANDARD.md does not state: {'; '.join(bad)}; the "
                    f"frozen cases are what the accuracy gate compares against, so a "
                    f"golden generated under other parameters certifies a match "
                    f"nobody declared",
                    golden, loc(golden, '"generation"'))


def _a73_gate_script_digests(repo):
    """Every ``scripts/run_gate.py`` content the repository has ever committed.

    The gate stamps its own file's SHA-256 into every row it writes, so the row
    can say which script measured it.  Nothing re-read it, and there is no copy
    of the script in the archive: the only witness is the history itself.  The
    walk is one ``git log`` for the commits that touched the file plus one
    ``git cat-file --batch`` for their contents, so a full scan costs a handful
    of subprocesses rather than one per row.  A repository without git, or a
    git that fails, yields ``None`` and the arm then says nothing -- it never
    accuses a row because the checker could not look.
    """
    try:
        log = subprocess.run(
            ['git', '-C', repo, 'log', '--all', '--format=%H', '--',
             'scripts/run_gate.py'],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if log.returncode != 0:
        return None
    commits = [line.strip() for line in log.stdout.splitlines() if line.strip()]
    if not commits:
        return None
    specs = ('\n'.join(f"{c}:scripts/run_gate.py" for c in commits) + '\n').encode()
    try:
        batch = subprocess.run(['git', '-C', repo, 'cat-file', '--batch'],
                               input=specs, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if batch.returncode != 0:
        return None
    out = batch.stdout
    digests = set()
    index = 0
    while index < len(out):
        end = out.find(b'\n', index)
        if end < 0:
            break
        header = out[index:end].decode('utf-8', 'replace').split()
        index = end + 1
        if len(header) != 3 or not header[2].isdigit():
            # "<spec> missing": the file is absent in that commit
            continue
        size = int(header[2])
        digests.add(hashlib.sha256(out[index:index + size]).hexdigest())
        index += size + 1
    return digests


def check_gate_script_identity(rep, paths, script_counts=None):
    """A73: the script a row says measured it must be one the repository kept.

    ``provenance.gate_script_sha256`` is written by ``run_gate.py`` hashing its
    own bytes (``run_gate.py:725``), and it is the archive's only statement that
    a particular revision of the gate produced a particular row -- the comment at
    A12 already leans on it while noting that nothing hashes the *artifact*.  No
    arm read the field at all.  It cannot be checked against the working tree,
    because the script keeps changing: 6 distinct digests appear across the 60
    rows that record one, and only one of them is today's file.  What can be
    checked is whether the digest is a content the repository ever committed: a
    digest no revision of ``scripts/run_gate.py`` ever had would mean the row
    names a measuring script that does not exist, leaving its whole verdict
    unattributable.

    The arm collects every committed content of the file (plus the working-tree
    file, which the next gate stamps before anyone commits it) and reports any
    recorded digest that is not among them.  A row that records no digest is
    skipped, and a repository the arm cannot read through git is not judged.

    ``script_counts`` is [rows with a digest, digest(s) resolved, unresolved].
    """
    script_counts = script_counts if script_counts is not None else []
    script_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    recorded = {}
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        provenance = d.get('provenance')
        if not isinstance(run_id, str) or not run_id or not isinstance(provenance, dict):
            continue
        digest = provenance.get('gate_script_sha256')
        if not isinstance(digest, str) or len(digest) != 64:
            continue
        recorded.setdefault(digest, []).append((run_id, rec))
    if not recorded:
        return
    known = _a73_gate_script_digests(repo)
    if known is None:
        return
    live = os.path.join(repo, 'scripts', 'run_gate.py')
    if os.path.isfile(live):
        try:
            with open(live, 'rb') as f:
                known.add(hashlib.sha256(f.read()).hexdigest())
        except OSError:
            pass
    for digest in sorted(recorded):
        for run_id, rec in recorded[digest]:
            script_counts[0] += 1
            if digest in known:
                script_counts[1] += 1
                continue
            script_counts[2] += 1
            add(rep, run_id, 'WARN', 'A73-gate-script-unresolved',
                f"{run_id} says scripts/run_gate.py at sha256 {digest} measured it, but "
                f"no commit in this repository ever held that content; the digest is "
                f"the row's only attribution of its numbers to a measuring script, so "
                f"one that resolves to nothing leaves the verdict unattributable -- the "
                f"row is immutable, so the miss stays advisory",
                rec, loc(rec, '"gate_script_sha256"'))



def check_accuracy_provenance(rep, paths, prov_counts=None):
    """A74: an accuracy block's own digests must name the row's candidate.

    ``accuracy.git_commit`` and ``accuracy.model_sha256`` are written by
    ``check_accuracy.py`` into the accuracy payload, copied into the gate's
    ``comparison.json`` and then into the ledger row; A12 binds the block's
    ``passed``/``exact``/``total``/``token_agreement`` to the artifact, A67 the
    per-row case results, A68 the artifact's ``golden_sha256`` and
    ``model_sha256`` to the golden's own ground truth.  Nothing compares the two
    digests in the block back to the row that carries both: ``git_commit`` is
    read by no arm at all, and ``model_sha256`` only against the golden.  So a
    row can credit 12/12 to candidate X while its accuracy payload says the
    tokens were produced by commit Y, or by a model file with a different
    digest, and every check stays green -- the mis-attribution is what a reader
    of the row would rely on when re-running the accuracy limb.

    A74 compares each row's ``accuracy.git_commit`` with ``candidate.sha`` and
    its ``accuracy.model_sha256`` with ``model.sha256``, as recorded and only
    when both sides are present: a legacy row that recorded neither is skipped
    rather than accused.  Digests are matched case-insensitively after stripping.

    ``prov_counts`` is [rows with a provenance digest, identities compared,
    disagreements].
    """
    prov_counts = prov_counts if prov_counts is not None else []
    prov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        accuracy = d.get('accuracy')
        if not isinstance(run_id, str) or not run_id or not isinstance(accuracy, dict):
            continue
        candidate = d.get('candidate') if isinstance(d.get('candidate'), dict) else {}
        model = d.get('model') if isinstance(d.get('model'), dict) else {}
        claims = (
            ('git_commit', 'candidate.sha', accuracy.get('git_commit'), candidate.get('sha')),
            ('model_sha256', 'model.sha256', accuracy.get('model_sha256'), model.get('sha256')),
        )
        mine = [c for c in claims if isinstance(c[2], str) and c[2].strip()]
        if not mine:
            continue
        prov_counts[0] += 1
        for said_key, want_key, said, want in mine:
            if not isinstance(want, str) or not want.strip():
                continue
            prov_counts[1] += 1
            if said.strip().lower() == want.strip().lower():
                continue
            prov_counts[2] += 1
            add(rep, run_id, 'WARN', 'A74-accuracy-provenance-drift',
                f"this row's accuracy.{said_key}={said.strip()[:12]!r} does not name "
                f"the row's own {want_key}={want.strip()[:12]!r}; the accuracy block "
                f"describes a run of different "
                f"{'code' if said_key == 'git_commit' else 'model weights'}, so the "
                f"pass/fail it records is credited to a candidate the payload did not "
                f"measure -- the row is immutable, so the miss stays advisory",
                rec, loc(rec, f'"{said_key}"'))
def _a75_path(value, repo):
    """A recorded path, made comparable: absolute stays, relative resolves."""
    text = str(value or "").strip()
    if not text:
        return ""
    if not os.path.isabs(text):
        return os.path.normpath(os.path.join(repo, text))
    return os.path.normpath(text)


def check_gate_invocation(rep, paths, argv_counts=None):
    """A75: the command line a row records must name what the row credits.

    ``provenance.argv`` is the row's own transcript of how the gate was started,
    and A70 binds its ``--reps`` and ``--rounds`` to ``config``.  The three
    arguments that say *what was compared* are bound by nothing: ``--baseline-ref``
    is never read (the manifest's ``baseline_ref`` comes from ``baseline.ref``,
    not from the command line), ``--model`` is read only for the ``Qwen3-0.6B``
    basename that ``version_snapshot`` stamps into a bundle's ``contract``, and
    ``--candidate-repo`` is read by no arm at all.  So a row can say it compared
    ``prerelease`` against ``/models/other`` in ``/other/checkout`` while its
    ``baseline.ref``, ``model.path`` and ``candidate.repo`` field record
    something else, and every number in it still adds up -- the transcript is
    what a reader would copy to reproduce the measurement.

    A75 compares all three pairs where both sides are recorded: a row that
    omits the flag, or a legacy row whose fields are ``PENDING``/absent, is
    skipped rather than accused.  The two paths are compared after resolving a
    relative form against the repository root -- the writer launched the gate
    from there, so ``--candidate-repo .`` names the same tree as the row's
    absolute ``candidate.repo``.  Git refs are compared as written.

    ``argv_counts`` is [rows with a transcript, identities compared, drift].
    STATED LIMIT: a relative flag is resolved against the archive's root, so when
    the row records an absolute tree *outside* that root the archive is a copy of
    another checkout and the pair is unjudgeable; it is skipped, not accused.
    """
    argv_counts = argv_counts if argv_counts is not None else []
    argv_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        provenance = d.get('provenance')
        if not isinstance(run_id, str) or not run_id or not isinstance(provenance, dict):
            continue
        argv = provenance.get('argv')
        if not isinstance(argv, list) or not argv:
            continue
        flags = _a70_flags(argv)
        baseline = d.get('baseline') if isinstance(d.get('baseline'), dict) else {}
        model = d.get('model') if isinstance(d.get('model'), dict) else {}
        candidate = d.get('candidate') if isinstance(d.get('candidate'), dict) else {}
        pairs = (
            ('--baseline-ref', 'baseline.ref', flags.get('--baseline-ref'),
             baseline.get('ref'), False),
            ('--model', 'model.path', flags.get('--model'), model.get('path'), True),
            ('--candidate-repo', 'candidate.repo', flags.get('--candidate-repo'),
             candidate.get('repo'), True),
        )
        mine = [p for p in pairs if isinstance(p[2], str) and p[2].strip()
                and isinstance(p[3], str) and p[3].strip()]
        if not mine:
            continue
        argv_counts[0] += 1
        for flag, field, said, want, is_path in mine:
            if is_path:
                resolved, recorded = _a75_path(said, repo), _a75_path(want, repo)
                same = resolved == recorded
            else:
                resolved = recorded = None
                same = said.strip() == want.strip()
            if not same and is_path and not os.path.isabs(said.strip()) \
                    and os.path.isabs(want.strip()) \
                    and recorded != repo and not recorded.startswith(repo + os.sep):
                # A relative flag can only be resolved against the archive's own
                # root; when the row names an absolute tree outside it, the
                # archive is a copy of another checkout and the pair cannot be
                # resolved at all, so it is skipped rather than accused.
                continue
            argv_counts[1] += 1
            if same:
                continue
            argv_counts[2] += 1
            add(rep, run_id, 'WARN', 'A75-gate-invocation-drift',
                f"this row's command line passes {flag} {said.strip()!r} but its own "
                f"{field} records {want.strip()!r}; the transcript a reader would "
                f"re-run compared something other than what the row credits -- the "
                f"row is immutable, so the miss stays advisory",
                rec, loc(rec, f'"{field}"'))


def check_sample_matrix(rep, paths, matrix_counts=None):
    """A76: a row's sample matrix must hold the draws its own design describes.

    ``run_gate`` runs ``reps`` repetitions of each case inside every round, with
    two passes per round (one from each start order), and stores each pass's
    throughput in ``metrics[case][side]["primary_tok_s_values"]``.  A65 replays
    the ratios from those samples and A66 computes their coefficient of
    variation, so every arm downstream *consumes* the vectors -- none asks
    whether a vector still contains the number of passes the row says were run,
    or whether the cases measured are the cases the row declared in
    ``config.cases``.  A row that lost three of its eight passes would still
    have a median, still have a dispersion, and still replay to its recorded
    ``perf_index``; a case quietly added to ``metrics`` while missing from the
    declaration (or dropped from ``metrics`` while still declared) would leave
    the row's account of what it compared wrong, and the numbers in it
    self-consistent.

    A76 asks two things of every gated row: the set of case keys in ``metrics``
    must be exactly ``config.cases``, and every stored vector must have
    ``reps * rounds * 2`` entries -- ``config.reps`` repetitions over the stored
    round rows, two passes each.  A legacy row that records no ``config.cases``,
    no ``reps`` or no rounds is skipped rather than accused.

    ``matrix_counts`` is [rows examined, identities compared, drift].
    """
    matrix_counts = matrix_counts if matrix_counts is not None else []
    matrix_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        metrics = d.get('metrics')
        config = d.get('config') if isinstance(d.get('config'), dict) else {}
        if not isinstance(run_id, str) or not run_id or not isinstance(metrics, dict) or not metrics:
            continue
        declared = config.get('cases')
        have_declared = isinstance(declared, list) and bool(declared)
        reps = config.get('reps')
        rounds = d.get('rounds')
        if isinstance(rounds, list) and rounds:
            n_rounds = len(rounds)
        else:
            n_rounds = config.get('rounds')
        expected = None
        if num(reps) and num(n_rounds):
            expected = int(reps * n_rounds * 2)
        if not have_declared and expected is None:
            continue
        matrix_counts[0] += 1
        if have_declared:
            wanted = sorted(str(c) for c in declared)
            measured = sorted(str(c) for c in metrics)
            matrix_counts[1] += 1
            if wanted != measured:
                missing = [c for c in wanted if c not in measured]
                extra = [c for c in measured if c not in wanted]
                matrix_counts[2] += 1
                add(rep, run_id, 'WARN', 'A76-sample-matrix-drift',
                    f"this row declares cases {measured and wanted} but its metrics "
                    f"hold {measured}"
                    + (f"; declared but never measured: {missing}" if missing else "")
                    + (f"; measured but never declared: {extra}" if extra else "")
                    + " -- the row's account of what it compared disagrees with the "
                    "samples it stores, and the row is immutable",
                    rec, loc(rec, '"cases"'))
        if expected is None:
            continue
        for case in sorted(metrics):
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            for side in ('baseline', 'candidate'):
                values = (block.get(side) or {}).get('primary_tok_s_values') \
                    if isinstance(block.get(side), dict) else None
                if not isinstance(values, list):
                    continue
                matrix_counts[1] += 1
                if len(values) == expected:
                    continue
                matrix_counts[2] += 1
                add(rep, run_id, 'WARN', 'A76-sample-matrix-drift',
                    f"{run_id}'s {case} {side} stores {len(values)} sample(s) but "
                    f"this row's own design -- reps={reps!r} over {n_rounds!r} round(s), "
                    f"two passes each -- says {expected}; the median and the "
                    f"coefficient of variation A65/A66 derive are computed over a "
                    f"smaller draw than the row claims, and the row is immutable",
                    rec, loc(rec, f'"{side}"'))
def check_ttft_percentile(rep, paths, ttft_counts=None):
    """A77: the TTFT a row publishes must be the median of the samples it keeps.

    Every case block stores ``ttft_values`` -- one first-token latency per pass --
    and beside it a scalar ``ttft_p50_ms``.  A65 replays the throughput ratios
    and A66 the dispersion of ``primary_tok_s_values``, but no arm ever recomputed
    ``ttft_p50_ms``: the percentile is written by the gate and then read by
    ``version_snapshot``, ``make_trend`` and the dashboard as if it were derived
    from the vector beside it.  For ``prefill_512`` that scalar *is* the measured
    quantity the prefill limb's ratio is built on, so a vector edited (or a
    percentile carried over from another pass) would leave the row's TTFT, its
    prefill ratio and every page that prints them wrong while each stored number
    still parses.

    A77 recomputes the median of each ``ttft_values`` vector and compares it with
    the ``ttft_p50_ms`` recorded beside it, for both sides of every case, at a
    relative tolerance of 1e-9.  A side that records the scalar without a vector
    (or a vector without the scalar) is skipped rather than accused, because a
    legacy row only records what its writer knew.

    ``ttft_counts`` is [rows with a vector, identities compared, drift].
    """
    ttft_counts = ttft_counts if ttft_counts is not None else []
    ttft_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        metrics = d.get('metrics')
        if not isinstance(run_id, str) or not run_id or not isinstance(metrics, dict):
            continue
        seen = False
        for case in sorted(metrics):
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            for side in ('baseline', 'candidate'):
                arm = block.get(side)
                if not isinstance(arm, dict):
                    continue
                values = arm.get('ttft_values')
                said = arm.get('ttft_p50_ms')
                if not isinstance(values, list) or not values or not num(said):
                    continue
                floats = [v for v in values if num(v)]
                if len(floats) != len(values):
                    continue
                if not seen:
                    ttft_counts[0] += 1
                    seen = True
                ttft_counts[1] += 1
                want = statistics.median(floats)
                if abs(want - said) <= max(1e-9, abs(said) * 1e-9):
                    continue
                ttft_counts[2] += 1
                add(rep, run_id, 'WARN', 'A77-ttft-percentile-drift',
                    f"{run_id}'s {case} {side} publishes ttft_p50_ms={said!r} but the "
                    f"median of the {len(floats)} ttft_values beside it is {want!r}; "
                    f"the percentile is what the prefill limb and every page print, "
                    f"so a row whose own vector no longer produces it misstates the "
                    f"latency it measured -- the row is immutable, so the miss stays "
                    f"advisory",
                    rec, loc(rec, '"ttft_p50_ms"'))

def check_throughput_median(rep, paths, tput_counts=None):
    """A78: the throughput a row publishes must be the median of the samples it keeps.

    Every case block stores ``primary_tok_s_values`` -- one throughput per pass --
    and beside it the scalar ``primary_tok_s``.  That scalar is the number the
    archive actually prints: ``version_snapshot`` copies it into the bundle's
    manifest and ``metrics.csv``, ``make_trend`` charts it, the dashboard shows it
    and the release summary quotes B8 from it.  Nothing re-read it.  A11 replays an
    *accepted* row's ``perf_index`` from the medians of the vectors but never
    compares the scalar beside them (and reaches 11 rows), A65 divides the stated
    ratios without recomputing any, A66 measures the dispersion of the same
    vectors, A76 counts how many samples they hold, and A77 does this for
    ``ttft_p50_ms`` only.  A scalar that stopped being the median of its own vector
    would leave the headline throughput, the bundle, the trend and the dashboard
    wrong while every stored number still parses and every other arm still passes.

    A78 recomputes ``statistics.median`` of each ``primary_tok_s_values`` vector
    and compares it with the ``primary_tok_s`` recorded beside it, for both sides
    of every case, at a relative tolerance of 1e-9.  A side that records the scalar
    without a vector (or a vector without the scalar) is skipped rather than
    accused, because a legacy row only records what its writer knew; a vector
    holding a non-finite or non-numeric sample is skipped too, since the gate never
    writes one and the median of a damaged vector would be the arm's own guess.

    ``tput_counts`` is [rows with a vector, identities compared, drift].
    """
    tput_counts = tput_counts if tput_counts is not None else []
    tput_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        metrics = d.get('metrics')
        if not isinstance(run_id, str) or not run_id or not isinstance(metrics, dict):
            continue
        seen = False
        for case in sorted(metrics):
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            for side in ('baseline', 'candidate'):
                arm = block.get(side)
                if not isinstance(arm, dict):
                    continue
                values = arm.get('primary_tok_s_values')
                said = arm.get('primary_tok_s')
                if not isinstance(values, list) or not values or not num(said):
                    continue
                floats = [v for v in values if num(v)]
                if len(floats) != len(values):
                    continue
                if not seen:
                    tput_counts[0] += 1
                    seen = True
                tput_counts[1] += 1
                want = statistics.median(floats)
                if abs(want - said) <= max(1e-9, abs(said) * 1e-9):
                    continue
                tput_counts[2] += 1
                add(rep, run_id, 'WARN', 'A78-throughput-median-drift',
                    f"{run_id}'s {case} {side} publishes primary_tok_s={said!r} but the "
                    f"median of the {len(floats)} primary_tok_s_values beside it is "
                    f"{want!r}; that scalar is the throughput the bundle, the trend and "
                    f"the dashboard print, so a row whose own vector no longer produces "
                    f"it misstates the measurement every page quotes -- the row is "
                    f"immutable, so the miss stays advisory",
                    rec, loc(rec, '"primary_tok_s"'))

def check_sample_count(rep, paths, scount_counts=None):
    """A79: the pass count a row publishes must be the number of samples it keeps.

    Every case block states ``samples`` -- how many passes back the median beside
    it -- and every arm downstream reads that number as the row's sample size: A66
    divides by it when it reports a coefficient of variation, a reader uses it to
    judge how thin a verdict was, and the gate's own floor ``--min-samples`` was
    set against it.  No arm recomputed it.  A76 compares each vector's *length*
    with the design (``reps * rounds * 2``) and skips a row that records no
    design; A11 replays an accepted row's index; A77/A78 recompute the two scalars
    the vectors produce.  A block that advertises ``samples=8`` over a vector of
    six would therefore be counted as an eight-pass draw by every consumer while
    the vector that is supposed to prove it holds six -- and when the design is
    absent, A76 cannot see the vector at all.

    A79 counts each stored ``primary_tok_s_values`` vector and compares its length
    with the ``samples`` recorded beside it, for both sides of every case.  A block
    that records the count without a vector (the only surviving evidence for a row
    whose gate dir is gone) is skipped rather than accused, because there is
    nothing to count.

    ``scount_counts`` is [rows examined, counts compared, drift].
    """
    scount_counts = scount_counts if scount_counts is not None else []
    scount_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        metrics = d.get('metrics')
        if not isinstance(run_id, str) or not run_id or not isinstance(metrics, dict):
            continue
        seen = False
        for case in sorted(metrics):
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            for side in ('baseline', 'candidate'):
                arm = block.get(side)
                if not isinstance(arm, dict):
                    continue
                values = arm.get('primary_tok_s_values')
                said = arm.get('samples')
                if not isinstance(values, list) or not num(said):
                    continue
                if not seen:
                    scount_counts[0] += 1
                    seen = True
                scount_counts[1] += 1
                if int(said) == len(values):
                    continue
                scount_counts[2] += 1
                add(rep, run_id, 'WARN', 'A79-sample-count-drift',
                    f"{run_id}'s {case} {side} advertises samples={said!r} but keeps "
                    f"{len(values)} primary_tok_s_values; the count is the row's only "
                    f"statement of how many passes back its median, so a row that "
                    f"claims a larger draw than it stores misstates the strength of its "
                    f"own verdict -- the row is immutable, so the miss stays advisory",
                    rec, loc(rec, '"samples"'))

def check_round_inventory(rep, paths, rounds_counts=None):
    """A80: a row must keep exactly the rounds its own config declares.

    ``run_gate`` runs ``--rounds`` passes and stores one ``rounds[i]`` entry per
    pass, each numbered.  A76 derives the number of samples a vector must hold
    from ``len(rounds)`` -- so a row that lost two round entries would lower its
    own expectation to match the smaller vector and pass A76 clean, while its
    ``config.rounds`` (the design it says it ran) still claimed four.  A76 reads
    the array, A65 reads the ratios inside it, A70 compares the ``--rounds`` flag
    with the config, and nothing compared the array with either.

    A80 asks two things of every row that stores rounds: the number of entries
    must equal ``config.rounds``, and the entries must be numbered 1..N in order,
    so a dropped pass and a duplicated one are both visible.  A row that stores no
    rounds, or no ``config.rounds``, is skipped rather than accused -- a legacy
    row only records what its writer knew.

    ``rounds_counts`` is [rows with rounds, identities compared, drift].
    """
    rounds_counts = rounds_counts if rounds_counts is not None else []
    rounds_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        stored = d.get('rounds')
        config = d.get('config') if isinstance(d.get('config'), dict) else {}
        if not isinstance(run_id, str) or not run_id:
            continue
        if not isinstance(stored, list) or not stored:
            continue
        said = config.get('rounds')
        if not num(said):
            continue
        rounds_counts[0] += 1
        rounds_counts[1] += 1
        if int(said) != len(stored):
            rounds_counts[2] += 1
            add(rep, run_id, 'WARN', 'A80-round-inventory-drift',
                f"{run_id} declares rounds={said!r} in its config but keeps "
                f"{len(stored)} round entr(ies); A76 derives the sample count each "
                f"vector must hold from the stored array, so a row that lost a pass "
                f"lowers its own expectation and passes clean while its design still "
                f"claims the missing round -- the row is immutable, so the miss stays "
                f"advisory",
                rec, loc(rec, '"rounds"'))
        numbers = [r.get('round') for r in stored if isinstance(r, dict)]
        rounds_counts[1] += 1
        if len(numbers) == len(stored) and all(num(n) for n in numbers) \
                and [int(n) for n in numbers] == list(range(1, len(stored) + 1)):
            continue
        rounds_counts[2] += 1
        add(rep, run_id, 'WARN', 'A80-round-inventory-drift',
            f"{run_id}'s {len(stored)} round entr(ies) are numbered {numbers!r}; a "
            f"gate numbers its passes 1..N, so a gap, a repeat or an unnumbered entry "
            f"means the array is not the sequence the run performed and every count "
            f"derived from it (A76's expected samples, A65's per-round ratios) is "
            f"taken over the wrong passes -- the row is immutable, so the miss stays "
            f"advisory",
            rec, loc(rec, '"rounds"'))

def _a81_ratio(value):
    """A usable ratio: a finite positive number, as ``decide`` requires."""
    if not num(value):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out) or out <= 0:
        return None
    return out


def check_round_completeness(rep, paths, rcomp_counts=None):
    """A81: every stored round must carry all the cases the row declares.

    A65 divides a round's three case ratios to see whether the round's
    ``perf_index`` follows from them -- but it *skips* a round that lost a case
    (``if any(r is None for r in ratios): continue``), because a missing ratio
    cannot be divided.  Nothing else asserts that a round entry is complete: A11
    replays the pooled metrics of accepted rows, A80 checks how many entries a row
    keeps and how they are numbered, and A65 only judges the ones that happen to
    hold a usable number.  A round that dropped ``prefill_512`` would therefore be
    the one round no arm reads, while the row still counts it toward the four
    passes its verdict is drawn from -- it would feed the sample count, the A/A
    dispersion and the reported index without ever being checked.

    A81 asks of every stored round that each case the row declares in
    ``config.cases`` (falling back to the pooled ``metrics`` keys) is present as a
    finite positive number, and that the round carries a finite ``perf_index``.  A
    row that declares no cases and stores no metrics is skipped rather than
    accused.

    ``rcomp_counts`` is [rows with rounds, identities compared, drift].
    """
    rcomp_counts = rcomp_counts if rcomp_counts is not None else []
    rcomp_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        stored = d.get('rounds')
        if not isinstance(run_id, str) or not run_id:
            continue
        if not isinstance(stored, list) or not stored:
            continue
        config = d.get('config') if isinstance(d.get('config'), dict) else {}
        cases = config.get('cases')
        if not isinstance(cases, list) or not cases:
            metrics = d.get('metrics')
            cases = sorted(metrics) if isinstance(metrics, dict) else []
        if not cases:
            continue
        rcomp_counts[0] += 1
        for row in stored:
            if not isinstance(row, dict):
                rcomp_counts[1] += 1
                rcomp_counts[2] += 1
                add(rep, run_id, 'WARN', 'A81-round-incomplete',
                    f"{run_id} stores a round entry that is not an object "
                    f"({row!r}); a round no arm can read is still counted in the "
                    f"row's sample size, so its passes are judged without being "
                    f"checked -- the row is immutable, so the miss stays advisory",
                    rec, loc(rec, '"rounds"'))
                continue
            missing = [c for c in cases if _a81_ratio(row.get(c)) is None]
            rcomp_counts[1] += len(cases)
            if missing:
                rcomp_counts[2] += 1
                add(rep, run_id, 'WARN', 'A81-round-incomplete',
                    f"{run_id}'s round {row.get('round')!r} does not state a usable "
                    f"ratio for {missing!r} though the row declares {list(cases)!r}; "
                    f"A65 skips a round that lost a case, so this round's passes "
                    f"count toward the sample size and the reported index while never "
                    f"being divided -- the row is immutable, so the miss stays "
                    f"advisory",
                    rec, loc(rec, '"rounds"'))
            rcomp_counts[1] += 1
            index = row.get('perf_index')
            if num(index) and math.isfinite(float(index)):
                continue
            rcomp_counts[2] += 1
            add(rep, run_id, 'WARN', 'A81-round-incomplete',
                f"{run_id}'s round {row.get('round')!r} carries no finite "
                f"perf_index ({index!r}); A65 needs the round's own number to check "
                f"that its ratios produce it, so an indexless round is a pass whose "
                f"contribution to the verdict cannot be verified -- the row is "
                f"immutable, so the miss stays advisory",
                rec, loc(rec, '"rounds"'))

A82_PREFILL_PROMPT_NAME = 'prefill_512'


def check_golden_design(rep, paths, gdesign_counts=None):
    """A82: the golden workload must be the design its own faces declare.

    ``benchmarks/golden/golden.json`` is the truth every other arm measures
    against -- A68 compares the accuracy claims with it, A67 recounts the case
    rows against it, A72 reads its ``generation`` block as the sampling contract --
    so nothing re-reads the golden's account of *itself*: a golden whose expected
    token lists are shorter than the ``max_new_tokens`` it declares would make
    every 12/12 accuracy claim compare fewer tokens than the contract says were
    generated; a case id repeated would make one case silently count twice; and a
    ``prefill_512`` prompt that is not 512 tokens long would leave the prefill limb
    measuring a workload no row names.  Each of those is a value the file asserts
    about itself, and each is cheap to recount.

    A82 asks three things of the golden: every ``accuracy_cases[i].expected_token_ids``
    has exactly ``generation.max_new_tokens`` entries, the accuracy case ids are
    unique, and the ``prefill_512`` perf prompt holds 512 tokens (the length its
    case name states, and the one every prefill ratio is drawn at).  A golden that
    cannot be read, or that lacks a block, is skipped rather than accused: the
    arms that consume it already refuse a missing file.

    ``gdesign_counts`` is [golden read, identities compared, drift].
    """
    gdesign_counts = gdesign_counts if gdesign_counts is not None else []
    gdesign_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    path = os.path.join(repo, 'benchmarks', 'golden', 'golden.json')
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    gdesign_counts[0] += 1
    generation = data.get('generation')
    max_new = generation.get('max_new_tokens') if isinstance(generation, dict) else None
    cases = data.get('accuracy_cases')
    if isinstance(cases, list) and cases:
        if num(max_new):
            for i, case in enumerate(cases):
                if not isinstance(case, dict):
                    continue
                expected = case.get('expected_token_ids')
                if not isinstance(expected, list):
                    continue
                gdesign_counts[1] += 1
                if len(expected) == int(max_new):
                    continue
                gdesign_counts[2] += 1
                add(rep, '-', 'WARN', 'A82-golden-design-drift',
                    f"benchmarks/golden/golden.json declares max_new_tokens="
                    f"{max_new!r} but accuracy case {case.get('id')!r} keeps "
                    f"{len(expected)} expected token(s); every accuracy claim compares "
                    f"against this list, so a shorter one means the 12/12 gate covers "
                    f"fewer tokens than the generation contract says a run produces",
                    path, loc(path, '"accuracy_cases"'))
        ids = [c.get('id') for c in cases if isinstance(c, dict)]
        gdesign_counts[1] += len(ids)
        if len(set(map(str, ids))) != len(ids):
            gdesign_counts[2] += 1
            add(rep, '-', 'WARN', 'A82-golden-design-drift',
                f"benchmarks/golden/golden.json repeats an accuracy case id "
                f"({ids!r}); a repeated id makes one case count twice and another "
                f"unknown, so the 12/12 total would overstate how many distinct "
                f"prompts agreed",
                path, loc(path, '"accuracy_cases"'))
    perf = data.get('perf_cases')
    if isinstance(perf, dict):
        case = perf.get(A82_PREFILL_PROMPT_NAME)
        prompt = case.get('prompt_token_ids') if isinstance(case, dict) else None
        if isinstance(prompt, list):
            gdesign_counts[1] += 1
            want = int(A82_PREFILL_PROMPT_NAME.rsplit('_', 1)[1])
            if len(prompt) == want:
                pass
            else:
                gdesign_counts[2] += 1
                add(rep, '-', 'WARN', 'A82-golden-design-drift',
                    f"benchmarks/golden/golden.json's {A82_PREFILL_PROMPT_NAME!r} "
                    f"prompt holds {len(prompt)} token(s), not the {want} its case "
                    f"name states; the prefill limb measures that prompt and every "
                    f"row's prefill ratio is drawn at it, so the archive's prefill "
                    f"number is taken over a different workload than it reports",
                    path, loc(path, '"perf_cases"'))

A83_AA_CASES = ('decode_b1', 'decode_b8', 'prefill_512')
A83_TOL = 1e-9
#: ``runs[i]`` displays each pooled case ratio at 4dp; half an ulp is 5e-5.
A83_DISPLAY_TOL = 5e-05 + 1e-12


def _a83_number(value):
    if not num(value):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _a83_geomean(values):
    if not values or any(v is None or v <= 0 for v in values):
        return None
    return math.exp(sum(math.log(v) for v in values) / len(values))


def check_aa_calibration(rep, paths, aacal_counts=None):
    """A83: the A/A calibration's envelope must be the max of its own draws.

    ``benchmarks/results/gates/aa_calibration/summary.json`` is the file that sets
    the dispersion bar: A11 reads ``envelope.max`` (1.0290213670611388) as the
    noise ceiling a bootstrap CI has to clear, and the runbook quotes the same
    number as the A/A envelope.  Nothing re-read anything else in it.  A11 only
    validates that ``max`` is a finite number >= 1.0, so a summary whose
    ``envelope`` was hand-edited -- or whose ``runs`` lost a draw -- would leave
    the bar set by a number that is not the maximum of the file's own experiments
    while every downstream arm kept trusting it.

    A83 replays the block's own arithmetic: ``envelope.n``/``min``/``max`` against
    the ``runs`` perf_index list, each ``runs[i].perf_index`` against the same
    run's ``runs_detail[i].pooled_perf_index``, each pooled index against the cube
    root of its three ``pooled_case_ratio`` values, each case's ``rho`` against the
    geometric mean of its ``per_round_ratio`` list, and the 4dp case value shown in
    ``runs[i]`` against the pooled ratio it summarises.  It never re-runs a gate
    and never edits the calibration; an unreadable or block-less file is skipped
    because A11 already reports a damaged envelope as an ERROR.

    ``aacal_counts`` is [files read, identities compared, drift].
    """
    aacal_counts = aacal_counts if aacal_counts is not None else []
    aacal_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    path = os.path.join(repo, A11_ENVELOPE)
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    envelope = data.get('envelope')
    runs = data.get('runs')
    detail = data.get('runs_detail')
    if not isinstance(envelope, dict) or not isinstance(runs, list) or not runs:
        return
    aacal_counts[0] += 1
    said_pis = [_a83_number(r.get('perf_index')) for r in runs if isinstance(r, dict)]
    said_pis = [v for v in said_pis if v is not None]
    if not said_pis:
        return

    def wrong(kind, msg):
        aacal_counts[2] += 1
        add(rep, '-', 'WARN', 'A83-aa-calibration-drift', msg, path,
            loc(path, '"envelope"'))

    for key, want in (('n', float(len(runs))), ('min', min(said_pis)),
                      ('max', max(said_pis))):
        have = _a83_number(envelope.get(key))
        aacal_counts[1] += 1
        if have is not None and abs(have - want) <= max(A83_TOL, abs(want) * A83_TOL):
            continue
        wrong(key,
              f"benchmarks/results/gates/aa_calibration/summary.json states "
              f"envelope.{key}={envelope.get(key)!r} but its own runs -- {len(runs)} "
              f"draw(s), perf_index from {min(said_pis)!r} to {max(said_pis)!r} -- give "
              f"{want!r}; A11 reads envelope.max as the noise ceiling every bootstrap "
              f"CI must clear, so a bar that is not the maximum of these experiments "
              f"sets the dispersion policy from a number no draw produced")

    if not isinstance(detail, list):
        return
    details = {str(d.get('run')): d for d in detail if isinstance(d, dict)}
    for run in runs:
        if not isinstance(run, dict):
            continue
        name = str(run.get('run'))
        block = details.get(name)
        said = _a83_number(run.get('perf_index'))
        if block is None or said is None:
            continue
        pooled = _a83_number(block.get('pooled_perf_index'))
        aacal_counts[1] += 1
        if pooled is not None and abs(pooled - said) <= max(A83_TOL, abs(said) * A83_TOL):
            pass
        else:
            wrong(name,
                  f"the A/A calibration's run {name!r} states perf_index={said!r} in "
                  f"runs but its own runs_detail entry pools to {block.get('pooled_perf_index')!r}; "
                  f"the envelope is taken over the first list while the per-round "
                  f"evidence is in the second, so the two must name one number")
        cases = block.get('cases') if isinstance(block.get('cases'), dict) else {}
        pooled_ratios = []
        for case in A83_AA_CASES:
            cell = cases.get(case) if isinstance(cases.get(case), dict) else {}
            pooled_ratios.append(_a83_number(cell.get('pooled_case_ratio')))
        derived = _a83_geomean(pooled_ratios)
        aacal_counts[1] += 1
        if derived is not None and pooled is not None \
                and abs(derived - pooled) <= max(A83_TOL, abs(pooled) * A83_TOL):
            pass
        else:
            wrong(name,
                  f"the A/A calibration's run {name!r} pools perf_index={block.get('pooled_perf_index')!r} "
                  f"but its three pooled case ratios {pooled_ratios!r} give {derived!r}; "
                  f"a run's index is the cube root of its case ratios, so a calibration "
                  f"whose index does not follow from its own cases is not a measurement "
                  f"of the same thing the gate computes")
        for case in A83_AA_CASES:
            cell = cases.get(case) if isinstance(cases.get(case), dict) else {}
            series = cell.get('per_round_ratio')
            rho = _a83_number(cell.get('rho'))
            shown = _a83_number(run.get(case))
            pooled_case = _a83_number(cell.get('pooled_case_ratio'))
            if isinstance(series, list) and rho is not None:
                geo = _a83_geomean([_a83_number(v) for v in series])
                aacal_counts[1] += 1
                if geo is not None and abs(geo - rho) <= max(A83_TOL, abs(rho) * A83_TOL):
                    pass
                else:
                    wrong(name,
                          f"the A/A calibration's run {name!r} {case} states rho={rho!r} "
                          f"but the geometric mean of its {len(series)} per-round ratio(s) "
                          f"is {geo!r}; rho is the one-number summary of that series, and "
                          f"the findings quote it as the case's bias")
            if shown is not None and pooled_case is not None:
                aacal_counts[1] += 1
                if abs(shown - pooled_case) <= A83_DISPLAY_TOL:
                    pass
                else:
                    wrong(name,
                          f"the A/A calibration's run {name!r} displays {case} as "
                          f"{shown!r} but its own runs_detail pools that case to "
                          f"{pooled_case!r}; the display is what a reader compares with "
                          f"the 4pp spread quoted in the findings")

A84_TOL = 1e-12


def _a84_number(value):
    if not num(value):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def check_post_freeze_append(rep, paths, pfappend_counts=None):
    """A84: the post-freeze append must be the draws its own summary describes.

    ``summary.json``'s ``post_freeze_same_sha`` block is an additive append to the
    frozen A/A calibration: four later same-sha draws, deliberately *not* pooled
    into ``envelope``, carrying a caveat the runbook repeats -- "n=4 is not a
    pool", only 113627 and 122003 are clean-tree, and the block's mean/sd must
    never be read against the 1.03 bar.  A83 replays the envelope's arithmetic;
    nothing recomputed this block, so a draw appended without updating n, mean,
    sample_sd, min and max would leave a four-draw summary over three numbers,
    and ``all_inside_frozen_bounds`` could stay true with a draw outside the
    frozen envelope -- the exact claim that lets an appendix draw be called
    "same-sha noise" when it is not inside the frozen bounds at all.

    A84 recomputes those six scalars from ``draws``, compares
    ``all_inside_frozen_bounds`` with the file's own ``envelope``, checks each
    draw's ``same_sha`` flag against its ``sha_pair``, and checks that the ledger
    row each draw names exists and reports that cycle's own ``run_id``.  It never
    re-runs a gate and never edits the calibration; a missing or block-less file
    is skipped because A11 already reports a damaged envelope as an ERROR.

    ``pfappend_counts`` is [files read, identities compared, drift].
    """
    pfappend_counts = pfappend_counts if pfappend_counts is not None else []
    pfappend_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    path = os.path.join(repo, A11_ENVELOPE)
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    block = data.get('post_freeze_same_sha')
    envelope = data.get('envelope')
    if not isinstance(block, dict) or not isinstance(block.get('draws'), list):
        return
    draws = [d for d in block['draws'] if isinstance(d, dict)]
    pis = [_a84_number(d.get('perf_index')) for d in draws]
    pis = [v for v in pis if v is not None]
    if not pis:
        return
    pfappend_counts[0] += 1

    def wrong(msg):
        pfappend_counts[2] += 1
        add(rep, '-', 'WARN', 'A84-post-freeze-append-drift', msg, path,
            loc(path, '"post_freeze_same_sha"'))

    def close(have, want):
        return have is not None and abs(have - want) <= max(A84_TOL, abs(want) * A84_TOL)

    said_n = _a84_number(block.get('n'))
    pfappend_counts[1] += 1
    if said_n is None or int(said_n) != len(draws):
        wrong(f"benchmarks/results/gates/aa_calibration/summary.json states "
              f"post_freeze_same_sha.n={block.get('n')!r} but appends {len(draws)} draw(s); "
              f"the caveat tells a reader these are four separate experiments, so the count "
              f"is the block's identity")

    for key, want in (('mean', statistics.fmean(pis)), ('min', min(pis)), ('max', max(pis))):
        said = _a84_number(block.get(key))
        pfappend_counts[1] += 1
        if not close(said, want):
            wrong(f"the A/A calibration's post_freeze_same_sha.{key} is {block.get(key)!r} but "
                  f"its {len(pis)} appended draw(s) give {want!r}; the caveat forbids reading "
                  f"this block against the 1.03 bar, which means the block is only usable if its "
                  f"numbers are the draws it lists")

    if len(pis) >= 2:
        said = _a84_number(block.get('sample_sd'))
        want = statistics.stdev(pis)
        pfappend_counts[1] += 1
        if not close(said, want):
            wrong(f"the A/A calibration's post_freeze_same_sha.sample_sd is {block.get('sample_sd')!r} "
                  f"but the sample standard deviation of its {len(pis)} appended draw(s) is {want!r}; "
                  f"an sd that does not follow from the draws is the one number a reader would quote "
                  f"as the post-freeze spread")

    if isinstance(envelope, dict):
        lo = _a84_number(envelope.get('min'))
        hi = _a84_number(envelope.get('max'))
        flag = block.get('all_inside_frozen_bounds')
        if lo is not None and hi is not None and isinstance(flag, bool):
            outside = [d.get('cycle') for d in draws
                       if (v := _a84_number(d.get('perf_index'))) is None or not lo <= v <= hi]
            pfappend_counts[1] += 1
            if flag != (not outside):
                wrong(f"the A/A calibration's post_freeze_same_sha.all_inside_frozen_bounds is "
                      f"{flag!r} but the frozen envelope [{lo!r}, {hi!r}] excludes "
                      f"{outside or 'no draw'}; that flag is what lets an appendix draw be called "
                      f"same-sha noise, so it may not claim a containment its own draws break")

    for draw in draws:
        pair = draw.get('sha_pair')
        flag = draw.get('same_sha')
        if isinstance(pair, list) and len(pair) == 2 and isinstance(flag, bool):
            same = str(pair[0]) == str(pair[1])
            pfappend_counts[1] += 1
            if flag != same:
                wrong(f"the A/A calibration's draw {draw.get('cycle')!r} claims same_sha="
                      f"{flag!r} but its sha_pair is {pair!r}; the entire append is only "
                      f"interpretable as same-code noise if each draw really ran one sha")
        cycle = draw.get('cycle')
        if cycle is None:
            continue
        row_path = os.path.join(repo, 'benchmarks', 'ledger', f'{cycle}.json')
        pfappend_counts[1] += 1
        try:
            with open(row_path, encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            wrong(f"the A/A calibration's post-freeze draw {cycle!r} names the ledger row "
                  f"benchmarks/ledger/{cycle}.json, which cannot be read; an appended draw "
                  f"whose row is gone is a number with no provenance")
            continue
        if not isinstance(row, dict) or str(row.get('run_id')) != str(cycle):
            wrong(f"the A/A calibration's post-freeze draw {cycle!r} resolves to "
                  f"benchmarks/ledger/{cycle}.json, whose run_id is "
                  f"{(row or {}).get('run_id')!r}; a draw that names another cycle's row "
                  f"is not the experiment it claims")

A85_RATIO_KEYS = {'ratio_tok_s': 'primary_tok_s',
                   'ratio_ttft_base_over_candidate': 'ttft_p50_ms'}
A85_TOL = 1e-12


def _a85_number(value):
    if not num(value):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def check_ratio_arithmetic(rep, paths, ratio_counts=None):
    """A85: a row's published ratio must be the division of its own two scalars.

    ``run_gate.case_ratio`` freezes one ratio per case beside the two floats it
    divided: ``candidate.primary_tok_s / baseline.primary_tok_s`` for the decode
    cases, and ``baseline.ttft_p50_ms / candidate.ttft_p50_ms`` for
    ``prefill_512`` (``scripts/run_gate.py:451-454``, called at :706-711).  That
    ratio is what the archive prints -- it is the per-case number a reader
    compares against 1.0 to decide a case won or lost, and A65 multiplies the
    three of them to rebuild ``perf_index``.  Nothing ever divided them again:
    A11 replays an *accepted* row's index from its sample vectors, A65 divides the
    *stated* ratios without recomputing any ("never recomputes a ratio from
    samples"), A12/A13 bind an accepted row's recorded ratio to its artifact and
    bundle without touching the arithmetic, and A40 derives a ratio only to read
    one README cell.  A ratio that stopped being the quotient of the scalars beside
    it would leave the case verdict and the index built from it wrong while every
    number still parsed.

    A85 recomputes the quotient for every case block that carries a ratio key and
    both scalars, on both sides of the row's ``metrics``, at a relative tolerance
    of 1e-12.  A block that omits the ratio or either scalar is skipped rather
    than accused, because a legacy row only records what its writer knew, and a
    row with an empty metrics block is skipped entirely.

    ``ratio_counts`` is [rows with a ratio, identities compared, drift].
    """
    ratio_counts = ratio_counts if ratio_counts is not None else []
    ratio_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith('.json'):
            continue
        rec = os.path.join(ledger, name)
        try:
            with open(rec, encoding='utf-8') as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        run_id = d.get('run_id')
        metrics = d.get('metrics')
        if not isinstance(run_id, str) or not run_id or not isinstance(metrics, dict):
            continue
        seen = False
        for case in sorted(metrics):
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            sides = block.get('candidate'), block.get('baseline')
            if not all(isinstance(side, dict) for side in sides):
                continue
            cand, base = sides
            for key, field in A85_RATIO_KEYS.items():
                said = _a85_number(block.get(key))
                if said is None:
                    continue
                cval = _a85_number(cand.get(field))
                bval = _a85_number(base.get(field))
                if cval is None or bval is None or bval == 0.0:
                    continue
                want = (bval / cval) if key == 'ratio_ttft_base_over_candidate' else (cval / bval)
                seen = True
                ratio_counts[1] += 1
                if abs(said - want) <= max(A85_TOL, abs(want) * A85_TOL):
                    continue
                ratio_counts[2] += 1
                add(rep, run_id, 'WARN', 'A85-ratio-arithmetic-drift',
                    f"row {run_id!r} publishes {case}.{key}={said!r} but the two scalars "
                    f"frozen beside it ({field} candidate {cval!r}, baseline {bval!r}) divide "
                    f"to {want!r}; that ratio is the per-case number a reader compares against "
                    f"1.0 and the factor A65 multiplies into perf_index, so a quotient that no "
                    f"longer follows from its own operands misstates whether the case won",
                    rec, loc(rec, f'["metrics"]["{case}"]["{key}"]'))
        if seen:
            ratio_counts[0] += 1

A86_REGISTRY_MD = 'benchmarks/results/GATE_REGISTRY.md'
A86_REGISTRY_JSON = 'benchmarks/results/gate_registry.json'
A86_STATUS_LABELS = {
    "measured_clean": "已实测·干净",
    "measured_unstable": "已实测·不稳定",
    "recorded_true_unmeasured": "记录 true·未测（历史误记）",
    "recorded_false_unmeasured": "记录 false·未测",
    "not_assessed": "未评估",
    "contradiction": "冲突（需人工）",
}


def _a86_cell(value):
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "—"


def _a86_clean(cell):
    return cell.replace("*", "").replace(" ", "").strip()


def check_registry_table(rep, paths, restab_counts=None):
    """A86: the published G4 table must be the projection of its own JSON.

    ``GATE_REGISTRY.md`` is what a human reads: per run id, the decision, the
    recorded G4 bit, the structural re-judgement, the metrics state, the status
    label and the archived evidence name -- plus the ledger digest that pins the
    whole archive.  ``scripts/gate_registry.py --check`` and
    ``tests/test_gate_registry.py`` compare the file with a freshly *rendered*
    string, which proves it is what the script would print but never proves the
    print is what the JSON says; nothing in the evidence suite read the table at
    all.  A hand-edited row, or a stale table shipped beside a fresh JSON, would
    leave the page every reviewer quotes -- "only ``measured_clean`` counts",
    "G4-E1 voids these N rows" -- telling a story the machine record does not
    support, while every other arm kept reading the JSON.

    A86 re-derives each row from ``gate_registry.json`` and compares the six
    cells with the published table string for string, checks that every JSON
    entry has a row and every row an entry, and compares the digest footer with
    the JSON's ``ledger_digest``.  It writes nothing and re-renders nothing; a
    missing table or a table without the "全表" section is skipped.

    ``restab_counts`` is [md rows read, identities compared, drift].
    """
    restab_counts = restab_counts if restab_counts is not None else []
    restab_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    md_path = os.path.join(repo, A86_REGISTRY_MD)
    json_path = os.path.join(repo, A86_REGISTRY_JSON)
    try:
        with open(json_path, encoding='utf-8') as f:
            registry = json.load(f)
        with open(md_path, encoding='utf-8') as f:
            text = f.read()
    except (OSError, ValueError):
        return
    if not isinstance(registry, dict) or not isinstance(registry.get('entries'), list):
        return

    rows = {}
    in_table = False
    digest = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('| run_id | decision |'):
            in_table = True
            continue
        if in_table:
            if not stripped.startswith('|'):
                in_table = False
            elif stripped.startswith('| ---'):
                continue
            else:
                cells = [c.strip() for c in stripped.strip('|').split('|')]
                if len(cells) == 7:
                    rows[cells[0]] = cells[1:]
        if stripped.startswith('ledger digest:'):
            digest = stripped.split('`')[1] if '`' in stripped else None
    if not rows and digest is None:
        return

    def wrong(run_id, msg, key):
        restab_counts[2] += 1
        add(rep, run_id, 'WARN', 'A86-registry-table-drift', msg, md_path,
            loc(md_path, f'[run_id="{run_id}"]["{key}"]'))

    restab_counts[0] = len(rows)
    restab_counts[1] += 1
    if len(rows) != len(registry['entries']):
        wrong('-', f"benchmarks/results/GATE_REGISTRY.md publishes {len(rows)} table row(s) but "
                   f"gate_registry.json holds {len(registry['entries'])} entr(ies); a row that "
                   f"vanished from the page is a run whose G4 verdict a reader can no longer see, "
                   f"and the page is the only place the digest's row count is legible", 'row-count')

    for entry in registry['entries']:
        if not isinstance(entry, dict):
            continue
        run_id = str(entry.get('run_id'))
        cells = rows.get(run_id)
        restab_counts[1] += 1
        if cells is None:
            wrong(run_id, f"gate_registry.json holds run {run_id!r} but "
                          f"benchmarks/results/GATE_REGISTRY.md has no row for it; the JSON is the "
                          f"machine record and the table is its published projection, so every "
                          f"entry must be listed", 'row')
            continue
        status = entry.get('status')
        if status == 'recorded_true_unmeasured':
            recorded = 'true ⚠'
        else:
            recorded = _a86_cell(entry.get('recorded_g4'))
        said = {
            'decision': str(entry.get('decision')),
            'recorded': recorded,
            'structural': _a86_cell(entry.get('structural_g4')),
            'metrics': str(entry.get('metrics')),
            'status': A86_STATUS_LABELS.get(str(status), str(status)),
            'evidence': str(entry.get('evidence')),
        }
        for key, want in said.items():
            restab_counts[1] += 1
            if _a86_clean(cells[{'decision': 0, 'recorded': 1, 'structural': 2,
                                 'metrics': 3, 'status': 4, 'evidence': 5}[key]]) == _a86_clean(want):
                continue
            wrong(run_id,
                  f"benchmarks/results/GATE_REGISTRY.md shows {key}={cells[{'decision': 0, 'recorded': 1, 'structural': 2, 'metrics': 3, 'status': 4, 'evidence': 5}[key]]!r} "
                  f"for run {run_id!r} but gate_registry.json says {want!r}; the table is the page a "
                  f"reviewer quotes G4 from, so a cell it states on its own authority has to be the "
                  f"machine record's value", key)

    if digest is not None:
        restab_counts[1] += 1
        want = str(registry.get('ledger_digest'))
        if digest != want:
            wrong('-', f"benchmarks/results/GATE_REGISTRY.md's footer pins {digest!r} but "
                       f"gate_registry.json's ledger_digest is {want!r}; the digest is how the page "
                       f"claims to describe one exact archive, so a footer that no longer matches "
                       f"the file it summarises lets every row above it stand for another ledger",
                  'digest')

A87_VERSIONS_DIR = os.path.join('benchmarks', 'results', 'versions')
A87_VERSIONS_INDEX = os.path.join(A87_VERSIONS_DIR, 'index.json')
A87_CASES = ('decode_b1', 'decode_b8', 'prefill_512')
A87_STR_FIELDS = ('run_id', 'created_at', 'candidate_sha', 'proposal_id')
A87_TOL = 1e-9


def _a87_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _a87_same(want, got, tol=A87_TOL):
    a, b = _a87_number(want), _a87_number(got)
    if a is None or b is None:
        return want == got
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _a87_read(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def check_versions_index(rep, paths, vidx_counts=None):
    """A87: the versions catalogue must be the projection of the bundles it lists.

    ``benchmarks/results/versions/index.json`` is the listing the published live
    dashboard fetches: per accepted version, the run id, the cycle, the perf
    index, the running cumulative product and the three case triples, beside the
    ``vNNN/manifest.json`` that publish wrote.  A13's own docstring lists
    index.json among the derived artifacts it never opens, and no arm read it at
    all -- ``prelease_publish --check``'s freshness set does not include it, and
    the only ``index.json`` a checker opened was ``dashboard/ledger-index.json``
    (A26's different file).  A hand-edited catalogue, or one left behind by a
    bundle that was rewritten after it, would leave the page a reviewer reads
    the accepted curve from disagreeing with the bundles beside it in silence.

    A87 re-derives, per entry, the 7 catalogue scalars and the 9 case numbers
    from the manifest in the same directory, replays the cumulative product of
    the perf-index prefix against every entry's ``cumulative``, and checks the
    catalogue's own shape: count == len(versions) == the bundle dirs on disk,
    latest == the last entry == the newest dir, versions and run ids unique and
    ordered, cycles strictly ascending, no phantom entry and no unlisted bundle.
    It writes nothing; a missing index beside live bundles is reported, never
    skipped silently.

    ``vidx_counts`` is [bundles read, identities compared, drift].
    """
    vidx_counts = vidx_counts if vidx_counts is not None else []
    vidx_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    vdir = os.path.join(repo, A87_VERSIONS_DIR)
    ipath = os.path.join(repo, A87_VERSIONS_INDEX)
    try:
        bundles = sorted(d for d in os.listdir(vdir)
                         if d.startswith('v') and d[1:].isdigit()
                         and os.path.isdir(os.path.join(vdir, d)))
    except OSError:
        return
    vidx_counts[0] = len(bundles)

    def wrong(ver, msg, key):
        vidx_counts[2] += 1
        add(rep, ver, 'WARN', 'A87-versions-index-drift', msg, ipath,
            loc(ipath, f'"version": "{ver}"', str(key)) or loc(ipath, '[', '"versions"'))

    idx = _a87_read(ipath)
    if not isinstance(idx, dict) or not isinstance(idx.get('versions'), list):
        if bundles:
            vidx_counts[2] += 1
            add(rep, '-', 'WARN', 'A87-versions-index-unreadable',
                f"benchmarks/results/versions/ holds {len(bundles)} bundle(s) but "
                f"benchmarks/results/versions/index.json is absent, unreadable or carries no "
                f"'versions' list; the catalogue is the listing the published dashboard fetches, "
                f"so a catalogue that cannot be read leaves every bundle it should name unreachable "
                f"with nothing to say so", ipath, loc(ipath, '"versions"'))
        return
    entries = idx['versions']

    # the catalogue's own shape, before any entry is trusted
    vidx_counts[1] += 1
    if idx.get('count') != len(entries):
        wrong('-', f"benchmarks/results/versions/index.json says count={idx.get('count')!r} but "
                   f"lists {len(entries)} entr(ies); the count is the page's own statement of how "
                   f"many accepted versions exist", 'count')
    vidx_counts[1] += 1
    if idx.get('count') != len(bundles):
        wrong('-', f"benchmarks/results/versions/index.json says count={idx.get('count')!r} but "
                   f"benchmarks/results/versions/ holds {len(bundles)} bundle dir(s); a catalogue "
                   f"whose own total disagrees with the tree is not a projection of it", 'count-dirs')
    names = [str(e.get('version')) for e in entries if isinstance(e, dict)]
    vidx_counts[1] += 1
    if names != bundles:
        wrong('-', f"benchmarks/results/versions/index.json lists {names} but the bundle dirs on "
                   f"disk are {bundles}; the catalogue must name exactly the bundles publish wrote, "
                   f"in order", 'coverage')
    vidx_counts[1] += 1
    if len(set(names)) != len(names):
        wrong('-', f"benchmarks/results/versions/index.json lists a version more than once ({names}); "
                   f"the catalogue is an index, so a duplicated entry makes one bundle stand for two "
                   f"accepted cycles", 'unique-version')
    vidx_counts[1] += 1
    if names != sorted(names):
        wrong('-', f"benchmarks/results/versions/index.json is not in ascending version order "
                   f"({names}); the dashboard plots the accepted curve in list order, so an unorderd "
                   f"catalogue draws the curve out of sequence", 'order')
    vidx_counts[1] += 1
    last = names[-1] if names else None
    if idx.get('latest') != last or (bundles and idx.get('latest') != bundles[-1]):
        wrong('-', f"benchmarks/results/versions/index.json says latest={idx.get('latest')!r} but "
                   f"its last entry is {last!r} and the newest bundle dir is "
                   f"{(bundles[-1] if bundles else None)!r}; 'latest' is what the page shows as the "
                   f"current accepted version", 'latest')
    run_ids = [str(e.get('run_id')) for e in entries if isinstance(e, dict)]
    vidx_counts[1] += 1
    if len(set(run_ids)) != len(run_ids):
        wrong('-', f"benchmarks/results/versions/index.json names a run id more than once "
                   f"({run_ids}); one cycle cannot be two accepted versions", 'unique-run-id')
    cycles = [e.get('cycle') for e in entries if isinstance(e, dict)]
    vidx_counts[1] += 1
    if not all(isinstance(c, int) and not isinstance(c, bool) for c in cycles) or             cycles != sorted(cycles) or len(set(cycles)) != len(cycles):
        wrong('-', f"benchmarks/results/versions/index.json's cycles {cycles} are not strictly "
                   f"ascending integers; an accepted version is one cycle, and the catalogue's order "
                   f"is the release order", 'cycles')

    prefix = 1.0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ver = str(entry.get('version'))
        man = _a87_read(os.path.join(vdir, ver, 'manifest.json'))
        if not isinstance(man, dict):
            wrong(ver, f"benchmarks/results/versions/index.json lists {ver!r} but "
                       f"{A87_VERSIONS_DIR}/{ver}/manifest.json is absent or unreadable; the entry "
                       f"is then a claim with nothing behind it", 'manifest')
            continue
        for key in A87_STR_FIELDS:
            vidx_counts[1] += 1
            if str(entry.get(key)) != str(man.get(key)):
                wrong(ver, f"benchmarks/results/versions/index.json says {key}="
                           f"{entry.get(key)!r} for {ver} but its manifest.json says "
                           f"{man.get(key)!r}; the catalogue restates the bundle, so a field it "
                           f"asserts on its own authority has to be the bundle's value", key)
        for key in ('cycle', 'perf_index', 'cumulative'):
            vidx_counts[1] += 1
            if not _a87_same(man.get(key), entry.get(key)):
                wrong(ver, f"benchmarks/results/versions/index.json says {key}="
                           f"{entry.get(key)!r} for {ver} but its manifest.json says "
                           f"{man.get(key)!r}", key)
        idx_cases = entry.get('cases') if isinstance(entry.get('cases'), dict) else {}
        man_cases = man.get('cases') if isinstance(man.get('cases'), dict) else {}
        for case in A87_CASES:
            a = idx_cases.get(case) if isinstance(idx_cases.get(case), dict) else {}
            b = man_cases.get(case) if isinstance(man_cases.get(case), dict) else {}
            for field in ('baseline', 'candidate', 'ratio'):
                vidx_counts[1] += 1
                if not _a87_same(b.get(field), a.get(field)):
                    wrong(ver, f"benchmarks/results/versions/index.json says "
                               f"{case}.{field}={a.get(field)!r} for {ver} but its manifest.json "
                               f"says {b.get(field)!r}; the catalogue is what the accepted curve is "
                               f"drawn from", f'{case}.{field}')
        index = _a87_number(entry.get('perf_index'))
        prefix = prefix * index if index is not None else None
        vidx_counts[1] += 1
        if prefix is not None and not _a87_same(prefix, entry.get('cumulative')):
            wrong(ver, f"benchmarks/results/versions/index.json says {ver}'s cumulative is "
                       f"{entry.get('cumulative')!r}, but the product of the perf_index values up to "
                       f"and including it is {prefix!r}; the cumulative is the chain multiplier the "
                       f"dashboard headlines, so it must be the prefix product of the entries above "
                       f"it", 'cumulative-prefix')


A88_RESULTS_MD = os.path.join('benchmarks', 'results', 'RESULTS.md')
A88_MAKE_REPORT = os.path.join('benchmarks', 'make_report.py')


def _a88_render(repo):
    """The report ``benchmarks/make_report.py`` renders from this tree, or None.

    Loaded by path into its own module object so the arm never depends on the
    caller's import state, and so a tree without the writer reports rather than
    raises.
    """
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        '_a88_make_report', os.path.join(repo, A88_MAKE_REPORT))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
        results = pathlib.Path(repo, 'benchmarks', 'results')
        rows = mod.load_summary(results / 'summary.csv')
        if not rows:
            return None
        return mod.render_report(rows, hw=mod.load_hw(results / 'hw.json'),
                                 env=mod.load_env(results / 'env.json'),
                                 steps=mod.load_raw_dir(results / 'raw'))
    except (OSError, ValueError, AttributeError, ImportError, SyntaxError, TypeError):
        return None


def check_results_report(rep, paths, resrep_counts=None):
    """A88: the published benchmark report must be what its writer renders.

    ``benchmarks/results/RESULTS.md`` is the project's only published statement
    of absolute CPU numbers: the roofline, the tier tables, the thread and batch
    scans, the prefix-cache gain.  It says so itself -- "由
    ``benchmarks/make_report.py`` 从 ``benchmarks/results/summary.csv`` 自动生成".
    Nothing re-read it: no arm opens RESULTS.md or summary.csv at all (the
    archive arms read the ledger, the gate dirs and the version bundles), and
    ``make_report.main`` only writes it.  A hand-edited headline -- or a report
    left behind by a summary.csv that was re-measured afterwards -- would keep
    stating numbers no row supports, in the one document a reader quotes an
    absolute tok/s from, with every other arm green.

    A88 re-renders the report from the tree's own ``summary.csv``/``hw.json``/
    ``env.json``/``raw`` through the writer's own ``render_report`` -- the arm
    does not restate the formatting -- and compares it line for line with the
    committed file, naming the first divergent line.  It writes nothing: the
    writer's figure step is never called.  A missing report, a missing input or
    a writer that cannot render is skipped or reported, never passed silently.

    ``resrep_counts`` is [lines in the report, lines compared, drift].
    """
    resrep_counts = resrep_counts if resrep_counts is not None else []
    resrep_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    md_path = os.path.join(repo, A88_RESULTS_MD)
    try:
        with open(md_path, encoding='utf-8') as f:
            published = f.read()
    except OSError:
        return
    resrep_counts[0] = len(published.splitlines())
    rendered = _a88_render(repo)
    if rendered is None:
        resrep_counts[2] += 1
        add(rep, '-', 'WARN', 'A88-results-report-unreadable',
            f"benchmarks/results/RESULTS.md is published ({resrep_counts[0]} line(s)) but "
            f"benchmarks/make_report.py cannot render a report from this tree's summary.csv/"
            f"hw.json/env.json/raw; the document's own header says a script generates it, so a "
            f"report that no longer has a writer behind it is a page of numbers nothing can "
            f"reproduce", md_path, loc(md_path, 'make_report.py'))
        return
    want = rendered.splitlines()
    got = published.splitlines()
    resrep_counts[1] = min(len(want), len(got))
    if len(got) != len(want):
        resrep_counts[2] += 1
        add(rep, '-', 'WARN', 'A88-results-report-drift',
            f"benchmarks/results/RESULTS.md has {len(got)} line(s) but make_report.py renders "
            f"{len(want)} from the same inputs; a report whose shape differs from its writer's "
            f"output is one a re-run would overwrite, so every number below the divergence is "
            f"already suspect", md_path, ':1')
    shown = 0
    for n, (a, b) in enumerate(zip(want, got), 1):
        if a == b:
            continue
        resrep_counts[2] += 1
        if shown >= 8:
            continue
        shown += 1
        add(rep, '-', 'WARN', 'A88-results-report-drift',
            f"benchmarks/results/RESULTS.md line {n} says {b.strip()[:160]!r} but "
            f"make_report.py renders {a.strip()[:160]!r} from the tree's own summary.csv; the "
            f"report states these numbers on its own authority, so a line the writer would not "
            f"print is a measurement no row supports", md_path, f':{n}')


A89_REGISTRY_MD = 'benchmarks/results/GATE_REGISTRY.md'
A89_REGISTRY_JSON = 'benchmarks/results/gate_registry.json'
A89_HEADLINES = {
    'g4-e1': ('作废编号', r'(\d+) 条'),
    'measured-clean': ('可引用的 G4 绿点', r'\*\*(\d+)\*\*'),
    'exempt': ('豁免集', r'固定的 (\d+) 个'),
    'violations': ('当前违规', r'(\d+) 条'),
}


def check_registry_headline(rep, paths, reghead_counts=None):
    """A89: the G4 page's headline counts must be the JSON's tallies.

    The page opens with four numbers a reviewer reads before any row: how many
    green squares the G4-E1 rule voids, how many are still quotable as
    ``measured_clean``, how large the fixed exemption set is, and how many rows
    violate the invariant today.  A86 reads the table and the digest below them
    but never these sentences, and ``gate_registry.py --check`` compares the
    file with a freshly rendered string -- which proves the page is what the
    writer would print, not that the print is what the JSON counts.  A header
    that says 59 quotable squares while the JSON holds 58 would be the first
    number a reader quotes and the only one nothing re-derived.

    A89 parses each of the four sentences and compares its number with
    ``summary``/``by_status``/``invariant`` in ``gate_registry.json``.  It writes
    nothing; a missing page or a sentence it cannot find is skipped, never
    silently passed as agreement.

    ``reghead_counts`` is [lines read, count claims compared, drift].
    """
    reghead_counts = reghead_counts if reghead_counts is not None else []
    reghead_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    md_path = os.path.join(repo, A89_REGISTRY_MD)
    try:
        with open(md_path, encoding='utf-8') as f:
            text = f.read()
        with open(os.path.join(repo, A89_REGISTRY_JSON), encoding='utf-8') as f:
            registry = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(registry, dict):
        return
    lines = text.splitlines()
    reghead_counts[0] = len(lines)
    summary = registry.get('summary') if isinstance(registry.get('summary'), dict) else {}
    by_status = registry.get('by_status') if isinstance(registry.get('by_status'), dict) else {}
    invariant = registry.get('invariant') if isinstance(registry.get('invariant'), dict) else {}
    want = {
        'g4-e1': summary.get('recorded_true_unmeasured'),
        'measured-clean': by_status.get('measured_clean'),
        'exempt': len(invariant.get('exempt_run_ids') or []),
        'violations': len(invariant.get('violations') or []),
    }
    for key, (needle, pattern) in A89_HEADLINES.items():
        line = next((n for n, l in enumerate(lines, 1) if needle in l), None)
        if line is None:
            continue
        m = re.search(pattern, lines[line - 1])
        if m is None:
            continue
        reghead_counts[1] += 1
        said = int(m.group(1))
        if want[key] is None:
            reghead_counts[2] += 1
            add(rep, '-', 'WARN', 'A89-registry-headline-drift',
                f"benchmarks/results/GATE_REGISTRY.md's {key} headline states {said} but "
                f"gate_registry.json carries no tally for it; the sentence then quotes a count the "
                f"machine record does not hold", md_path, f':{line}')
            continue
        if said != want[key]:
            reghead_counts[2] += 1
            add(rep, '-', 'WARN', 'A89-registry-headline-drift',
                f"benchmarks/results/GATE_REGISTRY.md's {key} headline states {said} but "
                f"gate_registry.json's own tally is {want[key]}; the header is the first number a "
                f"reviewer quotes off the G4 page, so it has to be the count the JSON holds",
                md_path, f':{line}')



A90_DOC = 'benchmarks/BENCHMARK.md'
A90_BENCH = 'benchmarks/bench_cpu.py'
A90_REPORT = 'benchmarks/make_report.py'
A90_FIGS = 'benchmarks/results/figs'
A90_FIGURES = ('s1_threads', 's2_batch', 's3_prompt')


def _a90_arg_defaults(text):
    """``add_argument('--flag', ..., default=X)`` -> {flag: literal X}."""
    import ast
    out = {}
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return out
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'add_argument'):
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant):
            continue
        flag = node.args[0].value
        if not isinstance(flag, str):
            continue
        for kw in node.keywords:
            if kw.arg != 'default':
                continue
            try:
                out[flag] = ast.literal_eval(kw.value)
            except (ValueError, SyntaxError, TypeError):
                pass
    return out


def _a90_func_defaults(text, func_name):
    """Literal defaults declared on ``def func_name(...)`` -> {arg: literal}."""
    import ast
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            out = {}
            args = node.args
            positional = args.args[len(args.args) - len(args.defaults):]
            pairs = list(zip(positional, args.defaults))
            pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults)
                      if d is not None]
            for arg, default in pairs:
                try:
                    out[arg.arg] = ast.literal_eval(default)
                except (ValueError, SyntaxError, TypeError):
                    pass
            return out
    return {}


def check_benchmark_doc(rep, paths, bmdoc_counts=None):
    """A90: the benchmark protocol page must still describe the code it documents.

    ``benchmarks/BENCHMARK.md`` opens with the machine, the model and the
    harness contract a reader needs to believe the numbers: how many repetitions
    a point gets, what the KV pool is worth, which ITL budget the SLO section
    uses, and which three figures the report draws.  Every one of those is a
    literal in the code -- ``benchmarks/bench_cpu.py``'s argparse defaults, the
    ``itl_slo_ms`` default of ``benchmarks/make_report.py``'s ``render_report``
    -- and nothing re-read the prose after the constants moved, so the page a
    reviewer reads first can quietly describe a harness that no longer exists.
    This arm re-derives each documented value from the source text (parsed as an
    AST, never imported) and requires the prose to match; a documented figure
    whose SVG is gone, or an SVG that has grown a matplotlib header the page
    promises is absent, is drift too.  A sentence that was deleted is skipped
    rather than passed, so silence is never mistaken for agreement.
    """
    bmdoc_counts = bmdoc_counts if bmdoc_counts is not None else []
    bmdoc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc_path = os.path.join(repo, A90_DOC)
    try:
        with open(doc_path, encoding='utf-8') as f:
            doc = f.read()
    except OSError:
        if not os.path.isfile(os.path.join(repo, A90_BENCH)):
            return
        add(rep, '-', 'WARN', 'A90-benchmark-doc-unreadable',
            'benchmarks/BENCHMARK.md is missing or unreadable, so the harness contract it '
            'states (repetitions, KV pool, ITL budget, figure set) cannot be compared with '
            'the code that now defines it', doc_path)
        return
    bmdoc_counts[0] = len(doc.splitlines())

    flags, report = {}, {}
    try:
        with open(os.path.join(repo, A90_BENCH), encoding='utf-8') as f:
            flags = _a90_arg_defaults(f.read())
    except OSError:
        flags = {}
    try:
        with open(os.path.join(repo, A90_REPORT), encoding='utf-8') as f:
            report = _a90_func_defaults(f.read(), 'render_report')
    except OSError:
        report = {}

    numeric = (
        ('reps-default', r'`--reps N`[^\n]*?（默认 (\d+)）', flags.get('--reps'),
         'how many repetitions a timing point gets'),
        ('kvcache-blocks', r'`num_kvcache_blocks = (\d+)`',
         flags.get('--num-kvcache-blocks'), 'the KV pool the stress matrix pins'),
        ('kvcache-block-size', r'`block_size = (\d+)`',
         flags.get('--kvcache-block-size'), 'the KV block size the stress matrix pins'),
        ('itl-slo', r'ITL p99 ≤ (\d+) ms', report.get('itl_slo_ms'),
         'the ITL budget the SLO verdict is computed against'),
    )
    for key, pattern, want, what in numeric:
        m = re.search(pattern, doc)
        if not m or want is None:
            continue
        bmdoc_counts[1] += 1
        said = int(m.group(1))
        if abs(float(said) - float(want)) > 1e-9:
            bmdoc_counts[2] += 1
            add(rep, '-', 'WARN', 'A90-benchmark-doc-drift',
                f"benchmarks/BENCHMARK.md states {what} as {said} but the code that defines "
                f"it now uses {want}; the protocol page is the contract a reader checks the "
                f"published numbers against, so it has to carry the live value",
                doc_path, f':{doc[:m.start()].count(chr(10)) + 1}')

    m = re.search(r'`--threads N`[\s\S]{0,120}?默认跟随 torch', doc)
    if m and flags.get('--threads') is not None:
        bmdoc_counts[1] += 1
        if flags.get('--threads') != 0:
            bmdoc_counts[2] += 1
            add(rep, '-', 'WARN', 'A90-benchmark-doc-drift',
                "benchmarks/BENCHMARK.md says the --threads default follows torch, which is "
                f"what a default of 0 means, but the parser now defaults to "
                f"{flags.get('--threads')}; a page promising 'unset means torch decides' "
                f"while the harness pins a thread count misreports every published sweep",
                doc_path, f':{doc[:m.start()].count(chr(10)) + 1}')

    m = re.search(r'图固定三张[^\n]*', doc)
    if m:
        bmdoc_counts[1] += 1
        figs = os.path.join(repo, A90_FIGS)
        for name in A90_FIGURES:
            path = os.path.join(figs, name + '.svg')
            if not os.path.isfile(path):
                bmdoc_counts[2] += 1
                add(rep, '-', 'WARN', 'A90-benchmark-doc-drift',
                    f"benchmarks/BENCHMARK.md promises the fixed figure set "
                    f"{', '.join(A90_FIGURES)} but {A90_FIGS}/{name}.svg is not in the tree, "
                    f"so the page points a reader at a picture that no longer ships",
                    doc_path, f':{doc[:m.start()].count(chr(10)) + 1}')
                continue
            try:
                with open(path, encoding='utf-8', errors='replace') as f:
                    svg = f.read(4096)
            except OSError:
                svg = ''
            if 'matplotlib' in svg:
                bmdoc_counts[2] += 1
                add(rep, '-', 'WARN', 'A90-benchmark-doc-drift',
                    f"benchmarks/BENCHMARK.md states the figures are hand-written SVG with no "
                    f"matplotlib, but {A90_FIGS}/{name}.svg carries a matplotlib header; the "
                    f"page's claim about how the pictures are produced is part of its "
                    f"reproducibility story",
                    path)



A91_DASH = 'benchmarks/results/dashboard/dashboard.json'
A91_INDEX = 'benchmarks/results/versions/index.json'
A91_TOL = 1e-9


def check_dashboard_tallies(rep, paths, dashtal_counts=None):
    """A91: the dashboard the site loads must tally the archive it ships with.

    ``benchmarks/results/dashboard/dashboard.json`` is what the review page reads
    to print "N cycles / M accepted / cumulative X" and to draw the version
    ladder.  It is rebuilt by ``prelease_publish.py`` from the ledger, and every
    number in it is a claim about rows that live beside it: the cycle count, the
    accepted count, the cumulative product, the latest version id, the set of
    cycles it lists and the set of versions it draws.  A dashboard committed
    without (or before) its publish step keeps the old totals while the ledger
    moves on, and nothing re-read them -- the page is not a rendered artifact
    like RESULTS.md, so no arm ever compared its tallies with the rows.  This arm
    re-derives each total from ``benchmarks/ledger/*.json`` and from
    ``versions/index.json`` and requires the JSON to carry it; sets are compared
    as sets, because the dashboard lists cycles newest-first and row order is not
    a claim.
    """
    dashtal_counts = dashtal_counts if dashtal_counts is not None else []
    dashtal_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    dash_path = os.path.join(repo, A91_DASH)
    try:
        with open(dash_path, encoding='utf-8') as f:
            dash = json.load(f)
        with open(os.path.join(repo, A91_INDEX), encoding='utf-8') as f:
            index = json.load(f)
    except (OSError, ValueError):
        if not os.path.isfile(os.path.join(repo, A91_INDEX)):
            return
        add(rep, '-', 'WARN', 'A91-dashboard-unreadable',
            'dashboard.json or versions/index.json is missing or unparseable, so the totals '
            'the review page prints cannot be compared with the ledger they describe',
            dash_path)
        return
    if not isinstance(dash, dict) or not isinstance(index, dict):
        add(rep, '-', 'WARN', 'A91-dashboard-unreadable',
            'dashboard.json or versions/index.json is not a JSON object, so the totals the '
            'review page prints cannot be compared with the ledger', dash_path)
        return

    rows = []
    for name in sorted(os.listdir(root)):
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(root, name), encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    if not rows:
        return
    dashtal_counts[0] = len(rows)

    summary = dash.get('summary') if isinstance(dash.get('summary'), dict) else {}
    cycles = dash.get('cycles') if isinstance(dash.get('cycles'), list) else []
    versions = dash.get('versions') if isinstance(dash.get('versions'), list) else []
    index_versions = index.get('versions') if isinstance(index.get('versions'), list) else []
    accepted = [r for r in rows if r.get('decision') == 'accepted']

    def flag(key, said, want, where=None):
        dashtal_counts[2] += 1
        add(rep, '-', 'WARN', 'A91-dashboard-tally-drift',
            f"{A91_DASH}'s {key} states {said!r} but the archive beside it holds {want!r}; "
            f"the dashboard is what a reviewer reads before opening any single row, so a "
            f"stale total misreports the whole ladder", where or dash_path)

    def compare(key, said, want, where=None):
        dashtal_counts[1] += 1
        if said != want:
            flag(key, said, want, where)

    compare('summary.cycles', summary.get('cycles'), len(rows))
    compare('cycles[] length', len(cycles), len(rows))
    compare('summary.accepted', summary.get('accepted'), len(accepted))

    dashtal_counts[1] += 1
    if not (len(versions) == len(index_versions) == index.get('count')):
        flag('versions[] length',
             f"{len(versions)} drawn vs index {len(index_versions)} / count {index.get('count')}",
             f"{len(index_versions)} bundles")

    if index_versions:
        last = index_versions[-1] if isinstance(index_versions[-1], dict) else {}
        compare('summary.cumulative', summary.get('cumulative'), last.get('cumulative'))
        compare('latest version id',
                versions[-1].get('version') if versions and isinstance(versions[-1], dict) else None,
                index.get('latest'))
        compare('latest version run id',
                versions[-1].get('run_id') if versions and isinstance(versions[-1], dict) else None,
                last.get('run_id'))

    dashtal_counts[1] += 1
    said_ids = set(c.get('run_id') for c in cycles if isinstance(c, dict))
    want_ids = set(r.get('run_id') for r in rows)
    if said_ids != want_ids:
        missing = sorted(want_ids - said_ids)[:3]
        extra = sorted(said_ids - want_ids)[:3]
        flag('cycle run ids',
             f"{len(said_ids)} listed" + (f" (extra {extra})" if extra else ''),
             f"{len(want_ids)} in the ledger" + (f" (unlisted {missing})" if missing else ''))

    dashtal_counts[1] += 1
    said_ver = set(v.get('run_id') for v in versions if isinstance(v, dict))
    want_ver = set(r.get('run_id') for r in accepted)
    if said_ver != want_ver:
        flag('version run ids',
             f"{len(said_ver)} drawn" + (f" (extra {sorted(said_ver - want_ver)[:3]})"
                                        if said_ver - want_ver else ''),
             f"{len(want_ver)} accepted" + (f" (undrawn {sorted(want_ver - said_ver)[:3]})"
                                            if want_ver - said_ver else ''))



A92_INDEX = 'benchmarks/results/versions/index.json'
A92_TOL = 1e-9


def check_version_provenance(rep, paths, verprov_counts=None):
    """A92: every catalogue entry must name a run the ledger still calls accepted.

    ``benchmarks/results/versions/index.json`` is the version ladder a release
    note quotes: each entry pins a ``vNNN`` to one ``run_id`` and restates that
    run's ``perf_index``, ``candidate_sha``, ``proposal_id`` and ``created_at``.
    A87 already checks these numbers against the snapshot written beside them --
    but both of those are outputs of the same publish step, so an entry can be
    perfectly self-consistent while naming a run the ledger records as rejected,
    or carrying a perf_index/proposal the row never had.  The ledger row is the
    source of truth for what a run was and what was decided about it.  This arm
    joins every catalogue entry to ``benchmarks/ledger/<run_id>.json`` and
    requires the row to exist, to be ``accepted``, and to agree on those four
    fields (the ledger keeps the full 40-char sha, so the catalogue's short form
    is accepted as a prefix, never as an equal string).  Nothing deletes a
    version entry when a row is re-decided, so this is the join that notices.
    """
    verprov_counts = verprov_counts if verprov_counts is not None else []
    verprov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    index_path = os.path.join(repo, A92_INDEX)
    try:
        with open(index_path, encoding='utf-8') as f:
            index = json.load(f)
    except (OSError, ValueError):
        return
    entries = index.get('versions') if isinstance(index, dict) else None
    if not isinstance(entries, list):
        return

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        run_id = entry.get('run_id')
        if not isinstance(run_id, str):
            continue
        verprov_counts[0] += 1
        row_path = os.path.join(root, run_id + '.json')
        try:
            with open(row_path, encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            verprov_counts[2] += 1
            add(rep, '-', 'WARN', 'A92-version-provenance-drift',
                f"{A92_INDEX} lists version {entry.get('version')!r} against run "
                f"{run_id!r} but benchmarks/ledger/{run_id}.json does not exist or is "
                f"unparseable; a version ladder entry has to name a row a reader can open",
                index_path)
            continue
        if not isinstance(row, dict):
            continue

        candidate = row.get('candidate')
        full_sha = candidate.get('sha') if isinstance(candidate, dict) else candidate

        def check(field, said, want, note=''):
            verprov_counts[1] += 1
            if said == want:
                return
            verprov_counts[2] += 1
            add(rep, '-', 'WARN', 'A92-version-provenance-drift',
                f"{A92_INDEX}'s entry for {entry.get('version')!r} states {field} as "
                f"{said!r} but the ledger row {run_id!r} holds {want!r}{note}; the "
                f"catalogue is what a release note quotes, so it has to restate the row",
                index_path)

        said_pi = entry.get('perf_index')
        want_pi = row.get('perf_index')
        if isinstance(said_pi, (int, float)) and isinstance(want_pi, (int, float)):
            check('perf_index', round(float(said_pi), 9), round(float(want_pi), 9))
        else:
            check('perf_index', said_pi, want_pi)

        said_sha = entry.get('candidate_sha')
        if isinstance(said_sha, str) and isinstance(full_sha, str) and len(said_sha) >= 7:
            verprov_counts[1] += 1
            if not full_sha.startswith(said_sha):
                verprov_counts[2] += 1
                add(rep, '-', 'WARN', 'A92-version-provenance-drift',
                    f"{A92_INDEX}'s entry for {entry.get('version')!r} pins candidate_sha "
                    f"{said_sha!r} but run {run_id!r} was measured on {full_sha!r}; a "
                    f"catalogue that points at a different tree than the gate did cannot be "
                    f"used to reproduce the number it quotes", index_path)
        else:
            check('candidate_sha', said_sha, full_sha)

        check('proposal_id', entry.get('proposal_id'), row.get('proposal_id'))
        check('created_at', entry.get('created_at'), row.get('created_at'))
        verprov_counts[1] += 1
        if row.get('decision') != 'accepted':
            verprov_counts[2] += 1
            add(rep, '-', 'WARN', 'A92-version-provenance-drift',
                f"{A92_INDEX} still ships {entry.get('version')!r} for run {run_id!r} but "
                f"that row's decision is {row.get('decision')!r}, not 'accepted'; a version "
                f"number is only allocated on acceptance, so the ladder is quoting a run the "
                f"archive no longer accepts", index_path)



A94_INDEX = 'benchmarks/results/versions/index.json'


def check_catalogue_freshness(rep, paths, catfresh_counts=None):
    """A94: the version catalogue's own timestamp must cover the versions it lists.

    ``versions/index.json`` carries ``updated_at`` -- the moment the ladder was
    last rebuilt -- beside the entries it rebuilt from.  A87 checks every entry
    against its snapshot and the ordering of the list, but nothing read the
    timestamp, so a catalogue whose ``updated_at`` predates the newest version it
    lists (a hand-merged index, a publish that wrote the entries and kept an old
    clock, a revert of the index alone) reads as "this ladder is older than vNNN"
    while it already ships vNNN.  This arm parses both timestamps and requires
    ``updated_at`` to be at least the newest entry's ``created_at``; equality is
    allowed, because a publish that rebuilds within the same second is honest.
    An unparseable timestamp is advisory, never a pass.
    """
    catfresh_counts = catfresh_counts if catfresh_counts is not None else []
    catfresh_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    path = os.path.join(repo, A94_INDEX)
    try:
        with open(path, encoding='utf-8') as f:
            index = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(index, dict):
        return
    entries = index.get('versions')
    if not isinstance(entries, list) or not entries:
        return
    stamps = [e.get('created_at') for e in entries if isinstance(e, dict)]
    stamps = [st for st in stamps if isinstance(st, str)]
    if not stamps:
        return

    def parse(text):
        return _stamp_key(text)

    newest = max(stamps, key=parse)
    updated = index.get('updated_at')
    catfresh_counts[0] = len(stamps)
    catfresh_counts[1] = 1
    if not isinstance(updated, str):
        catfresh_counts[2] += 1
        add(rep, '-', 'WARN', 'A94-catalogue-clock-unreadable',
            f"{A94_INDEX} carries no updated_at string, so a reader cannot tell whether the "
            f"ladder was rebuilt after the newest version it lists ({newest!r})", path)
        return
    if parse(updated) < parse(newest):
        catfresh_counts[2] += 1
        add(rep, '-', 'WARN', 'A94-catalogue-clock-drift',
            f"{A94_INDEX} says it was updated at {updated!r}, which is older than the newest "
            f"version it lists ({newest!r}); a catalogue dated before its own newest entry "
            f"cannot be trusted as the current ladder", path)


def _stamp_key(text):
    """Sort key for the archive's ``YYYY-MM-DDTHH:MM:SS(+0800)?`` stamps."""
    import datetime
    for fmt in ('%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M:%S'):
        try:
            return datetime.datetime.strptime(text.strip(), fmt).replace(tzinfo=None)
        except (ValueError, TypeError):
            continue
    return datetime.datetime.min


def check_ledger_identities(rep, paths, ledid_counts=None):
    """A95: a ledger row's run id must be its own file name, and only its own.

    Every join in this checker walks ``benchmarks/ledger/*.json`` and trusts the
    ``run_id`` inside each row: the gate registry, the version catalogue, the
    dashboard tallies and the ledger digest all key on it.  Nothing re-read the
    file name, so a row copied to a second name (``cp 033005.json 033005-r2.json``,
    the obvious way to "retry" a cycle by hand) adds a second row claiming the
    same run: counts grow, the duplicate is invisible, and every tally that keys
    on ``run_id`` silently counts one cycle twice.  This arm requires each row to
    be a JSON object whose ``run_id`` equals its own file stem, and requires the
    run ids to be unique across the archive.  Directory entries that are not
    ``*.json`` are not rows and are not counted.
    """
    ledid_counts = ledid_counts if ledid_counts is not None else []
    ledid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    # An archive that is not there at all is A10's error to report, not this
    # arm's: every ledger arm stays silent so the erased-archive test still sees
    # exactly one failure.
    if root is None or not os.path.isdir(root):
        return
    seen = {}
    for name in sorted(os.listdir(root)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(root, name)
        stem = name[:-5]
        ledid_counts[0] += 1
        try:
            with open(path, encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            ledid_counts[2] += 1
            add(rep, '-', 'WARN', 'A95-ledger-identity-drift',
                f"benchmarks/ledger/{name} is not readable JSON, so the run it claims to record "
                f"cannot be identified; every join in this checker keys on that row", path)
            continue
        if not isinstance(row, dict):
            ledid_counts[2] += 1
            add(rep, '-', 'WARN', 'A95-ledger-identity-drift',
                f"benchmarks/ledger/{name} holds a {type(row).__name__}, not a row object, so it "
                f"carries no run id to join on", path)
            continue
        run_id = row.get('run_id')
        ledid_counts[1] += 1
        if run_id != stem:
            ledid_counts[2] += 1
            add(rep, '-', 'WARN', 'A95-ledger-identity-drift',
                f"benchmarks/ledger/{name} records run_id {run_id!r}, not {stem!r}; a row that "
                f"lives under one name and claims another is counted twice by every tally keyed "
                f"on the id (or not at all by the ones keyed on the name)", path)
        ledid_counts[1] += 1
        if run_id in seen:
            ledid_counts[2] += 1
            add(rep, '-', 'WARN', 'A95-ledger-identity-drift',
                f"run_id {run_id!r} appears in both benchmarks/ledger/{seen[run_id]} and "
                f"benchmarks/ledger/{name}; two files claiming one run double every count in the "
                f"archive, and no later check can tell which one the gate actually measured",
                path)
        else:
            seen[run_id] = name


A96_WRITER = 'scripts/gate_registry.py'


def _a96_literal(text, key):
    """Return the string literal the writer emits for ``"key": "value"``."""
    match = re.search(r'"' + key + r'"\s*:\s*"([^"]*)"', text)
    return match.group(1) if match else None


def _a96_schema_version(text):
    match = re.search(r'^SCHEMA_VERSION\s*=\s*(\d+)', text, re.M)
    return int(match.group(1)) if match else None


def _a96_defines(path, attr):
    """True when ``path``'s source binds ``attr`` at module level."""
    import ast
    try:
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read(), filename=path)
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == attr:
            return True
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == attr:
                    return True
    return False


A97_FIELDS = ('created_at', 'decision', 'perf_index')


def _a97_same(a, b):
    """Equal, with the archive's "no measurement" (None) equal to itself."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= 1e-9
    return str(a) == str(b)


A100_DOC = os.path.join('docs', 'CYCLE_RUNBOOK.md')
A100_ROOT = 'docs/CYCLE_RUNBOOK.md'
A100_FENCE = re.compile(r'(?m)^```(\w*)\n(.*?)^```', re.S)
A100_CALL = re.compile(r'((?:scripts|benchmarks)/[\w./-]+\.py)\b([^\n;&|]*)')
A100_FLAG = re.compile(r'(--[\w-]+)')
A100_ARG = re.compile(r'add_argument\(\s*"(--[\w-]+)"')


def _a100_calls(path):
    """Map script -> set of flags the runbook's bash blocks invoke it with."""
    try:
        with open(path, encoding='utf-8') as f:
            doc = f.read()
    except OSError:
        return None
    calls = {}
    for lang, body in A100_FENCE.findall(doc):
        if lang not in ('bash', 'sh', 'shell', ''):
            continue
        joined = body.replace('\\\n', ' ')
        for script, rest in A100_CALL.findall(joined):
            calls.setdefault(script, set()).update(A100_FLAG.findall(rest))
    return calls


def check_runbook_commands(rep, paths, rbook_counts=None):
    """A100: the runbook's documented commands must still be runnable.

    ``docs/CYCLE_RUNBOOK.md`` is the document every cycle is told to follow: its
    bash blocks spell out the exact invocations (``run_gate.py --reps 1 --rounds
    4 --accuracy``, ``prelease_publish.py --run-id``, ...).  No arm read that
    file at all, so a renamed or removed flag leaves the runbook instructing the
    operator to run a command the script now rejects, and nothing notices until a
    live cycle fails.  This arm collects every ``scripts/*.py`` or
    ``benchmarks/*.py`` invocation in the runbook's bash blocks (continuations
    joined), requires the script to exist, and requires each ``--flag`` it is
    invoked with to appear among that script's ``add_argument("--flag")`` calls.
    """
    rbook_counts = rbook_counts if rbook_counts is not None else []
    rbook_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, A100_DOC)
    if not os.path.isfile(doc):
        return
    calls = _a100_calls(doc)
    if calls is None:
        rbook_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A100-runbook-command-drift',
            f'{A100_ROOT} cannot be read, so the commands every cycle is told to run are unchecked', doc)
        return
    _doc_command_drift(rep, repo, A100_ROOT, calls, 'A100-runbook-command-drift', rbook_counts)




A101_DOCS = ('docs/SCHEDULED_CYCLE_PROMPT.md', 'docs/TEAM_PROTOCOL.md')
A101_SPAN = re.compile(r'`([^`\n]+)`')


def _doc_command_drift(rep, repo, label, calls, check, counts):
    """Shared verifier: every documented (script, flags) pair must still run."""
    for script in sorted(calls):
        flags = calls[script]
        counts[0] += 1
        target = os.path.join(repo, script)
        if not os.path.isfile(target):
            counts[2] += 1
            add(rep, 'docs', 'WARN', check,
                f'{label} tells the operator to run {script}, but this tree holds no such script',
                os.path.join(repo, label))
            continue
        try:
            with open(target, encoding='utf-8') as f:
                source = f.read()
        except OSError:
            continue
        accepted = set(A100_ARG.findall(source))
        for flag in sorted(flags):
            counts[1] += 1
            if flag in accepted:
                continue
            counts[2] += 1
            add(rep, 'docs', 'WARN', check,
                f'{label} invokes {script} with {flag}, but that script defines no such argument; '
                f'the document is read as the instruction set for every cycle, and a command it spells '
                f'out that the script rejects fails only when someone runs it',
                os.path.join(repo, label))


def _a101_calls(path):
    """Map script -> flags invoked inside a document's inline code spans.

    ``SCHEDULED_CYCLE_PROMPT.md`` and ``TEAM_PROTOCOL.md`` spell their commands
    in single-backtick spans rather than fenced blocks, so A100's block reader
    never sees them.
    """
    try:
        with open(path, encoding='utf-8') as f:
            doc = f.read()
    except OSError:
        return None
    calls = {}
    for span in A101_SPAN.findall(doc):
        for script, rest in A100_CALL.findall(span):
            calls.setdefault(script, set()).update(A100_FLAG.findall(rest))
    return calls


def check_prompt_commands(rep, paths, pcmd_counts=None):
    """A101: the cycle prompt's own inline commands must still be runnable.

    ``docs/SCHEDULED_CYCLE_PROMPT.md`` is the text a scheduled cycle is handed:
    it spells out ``cycle_guard.py start --agent agent1``, the full ``run_gate.py``
    line, ``record_ledger.py`` with eight flags and ``prelease_publish.py``, but
    it writes them as inline code spans, which A100's fenced-block reader skips.
    A flag renamed in one of those scripts therefore leaves the prompt ordering a
    command the script now rejects, and nothing notices until a live cycle runs
    it. This arm reads each document's spans, collects ``(script, --flag)`` pairs
    and checks each flag against that script's ``add_argument("--flag")``.
    """
    pcmd_counts = pcmd_counts if pcmd_counts is not None else []
    pcmd_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    for label in A101_DOCS:
        doc = os.path.join(repo, label)
        if not os.path.isfile(doc):
            continue
        calls = _a101_calls(doc)
        if calls is None:
            pcmd_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A101-prompt-command-drift',
                f'{label} cannot be read, so the commands the cycle prompt orders are unchecked', doc)
            continue
        _doc_command_drift(rep, repo, label, calls, 'A101-prompt-command-drift', pcmd_counts)



A102_DOCS_GLOB = 'docs/*.md'
A102_COVERED = frozenset((A100_ROOT,) + A101_DOCS)


def _a102_doc_call_map(path):
    """Map script -> flags a document invokes, from its fences *and* its spans."""
    try:
        with open(path, encoding='utf-8') as f:
            doc = f.read()
    except OSError:
        return None
    chunks = [body for lang, body in A100_FENCE.findall(doc)
              if lang in ('bash', 'sh', 'shell', '')]
    chunks.extend(A101_SPAN.findall(doc))
    calls = {}
    for chunk in chunks:
        for script, rest in A100_CALL.findall(chunk.replace('\\\n', ' ')):
            calls.setdefault(script, set()).update(A100_FLAG.findall(rest))
    return calls


def check_docs_commands(rep, paths, dcmd_counts=None):
    """A102: every remaining docs/*.md command must still be runnable.

    A100 reads only ``CYCLE_RUNBOOK.md``'s fenced blocks and A101 only the two
    instruction documents' inline spans, so the rest of ``docs/`` -- the release
    standard among them -- spells commands no arm has ever re-read: a flag
    renamed in ``bench_cpu.py`` or ``run_gate.py`` leaves the document that
    defines the release procedure ordering a command the script now rejects.
    This arm walks every ``docs/*.md`` those two do not cover, reads fences and
    spans alike, and checks each ``--flag`` against the script's
    ``add_argument("--flag")`` calls, so the union of A100/A101/A102 re-reads
    every documented script invocation in ``docs/``.
    """
    dcmd_counts = dcmd_counts if dcmd_counts is not None else []
    dcmd_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    docs = sorted(os.path.basename(p) for p in glob.glob(os.path.join(repo, A102_DOCS_GLOB)))
    if not docs:
        return
    for name in docs:
        label = 'docs/' + name
        if label in A102_COVERED:
            continue
        doc = os.path.join(repo, label)
        calls = _a102_doc_call_map(doc)
        if calls is None:
            dcmd_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A102-docs-command-drift',
                f'{label} cannot be read, so the commands it documents are unchecked', doc)
            continue
        _doc_command_drift(rep, repo, label, calls, 'A102-docs-command-drift', dcmd_counts)



A103_DOC = 'docs/RELEASE_STANDARD.md'
A103_WRITER = 'scripts/run_gate.py'
A103_ROW = re.compile(r'(?m)^\|\s*(.*?)\s*\|\s*(?:\*\*)?[≥≤]\s*([\d.]+)')
#: threshold key -> (kind, code name); kind 'floor' reads run_gate.CASE_FLOORS,
#: 'default' reads the argparse default of that flag.
A103_KEYS = (
    ('perf_index', 'default', 'min-perf-index'),
    ('T_b1', 'floor', 'decode_b1'),
    ('T_b8', 'floor', 'decode_b8'),
    ('P_512', 'floor', 'prefill_512'),
    ('CV', 'default', 'max-cv'),
)


def _a103_doc_rows(text):
    """Map threshold key -> the single number the release standard states."""
    states = {}
    for label, number in A103_ROW.findall(text):
        for key, _kind, _name in A103_KEYS:
            if key in label:
                states.setdefault(key, []).append(float(number))
                break
    return {k: v[0] for k, v in states.items() if len(v) == 1}


def _a103_code_values(source):
    """Map threshold key -> the number run_gate.py actually enforces."""
    values = {}
    m = re.search(r'CASE_FLOORS\s*=\s*(\{[^}]*\})', source)
    floors = {}
    if m:
        try:
            floors = ast.literal_eval(m.group(1))
        except (ValueError, SyntaxError):
            floors = {}
    for key, kind, name in A103_KEYS:
        if kind == 'floor':
            if isinstance(floors, dict) and isinstance(floors.get(name), (int, float)):
                values[key] = float(floors[name])
            continue
        mm = re.search(r'add_argument\("--' + re.escape(name) + r'",\s*type=float,\s*default=([\d.]+)\)',
                       source)
        if mm:
            values[key] = float(mm.group(1))
    return values


def check_release_thresholds(rep, paths, relth_counts=None):
    """A103: the release standard's threshold table must equal the gate's code.

    ``docs/RELEASE_STANDARD.md`` §4.4 is the table that defines what a release
    requires -- ``perf_index >= 1.03``, ``T_b1``/``T_b8`` >= 0.98, ``P_512``
    >= 0.95, ``CV`` <= 0.08 -- while the numbers actually enforced live in
    ``scripts/run_gate.py`` (``CASE_FLOORS`` and the argparse defaults).  Nothing
    re-read either side: a default changed in the gate, or a table edited in the
    doc, leaves the document that reviewers cite stating a bar the code does not
    apply (or vice versa).  This arm reads the table's rows, reads the gate's
    ``CASE_FLOORS`` literal and its ``add_argument`` defaults, and requires the
    two to agree on every threshold the table states.
    """
    relth_counts = relth_counts if relth_counts is not None else []
    relth_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, A103_DOC)
    writer = os.path.join(repo, A103_WRITER)
    if not os.path.isfile(doc) or not os.path.isfile(writer):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
        with open(writer, encoding='utf-8') as f:
            source = f.read()
    except OSError:
        return
    states = _a103_doc_rows(text)
    code = _a103_code_values(source)
    for key, _kind, name in A103_KEYS:
        relth_counts[0] += 1
        stated = states.get(key)
        enforced = code.get(key)
        if stated is None or enforced is None:
            relth_counts[2] += 1
            missing = A103_DOC if stated is None else A103_WRITER
            add(rep, 'docs', 'WARN', 'A103-release-threshold-drift',
                f'{missing} no longer states the {key} threshold {name} that the other side enforces; '
                f'a threshold stated in one place and enforced in another cannot be checked by a reader '
                f'of either', doc if stated is None else writer)
            continue
        relth_counts[1] += 1
        if abs(stated - enforced) <= 1e-9:
            continue
        relth_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A103-release-threshold-drift',
            f'{A103_DOC} states {key} = {stated:g}, but {A103_WRITER} enforces {enforced:g} '
            f'({name}); the document that defines what a release requires and the code that decides it '
            f'disagree, so one of them is wrong and neither re-reads the other', doc)




A104_CLAIM = re.compile(r'archive is (\d+) rows?', re.I)
A104_TEXT = ('notes', 'reason')


def check_ledger_archive_claims(rep, paths, lclaim_counts=None):
    """A104: a ledger row's prose about the archive must match the archive.

    Rows recorded in this era end their ``notes`` with "Post-publish archive is
    N rows" -- a claim about where the row sits in the archive, written into
    prose.  Nothing re-read it: ``notes`` is free text, and the only numbers a
    checker compares are the structured fields.  A row that miscounts itself (the
    claim is copied forward, or a row is re-recorded after others land) states a
    position that is simply false, and every reader of that row believes it.  This
    arm sorts the archive by ``(created_at, run_id)`` -- the order the published
    artifacts use -- and requires each row's stated count to equal its own 1-based
    position.
    """
    lclaim_counts = lclaim_counts if lclaim_counts is not None else []
    lclaim_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None or not os.path.isdir(root):
        return
    rows = []
    for name in sorted(os.listdir(root)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(root, name)
        try:
            with open(path, encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        rows.append((str(row.get('created_at') or ''), str(row.get('run_id') or name[:-5]), path, row))
    rows.sort(key=lambda t: (t[0], t[1]))
    for position, (_created, _rid, path, row) in enumerate(rows, 1):
        blob = ' '.join(str(row.get(key) or '') for key in A104_TEXT)
        for match in A104_CLAIM.finditer(blob):
            lclaim_counts[0] += 1
            stated = int(match.group(1))
            if stated == position:
                lclaim_counts[1] += 1
                continue
            lclaim_counts[2] += 1
            add(rep, 'ledger', 'WARN', 'A104-ledger-archive-claim',
                f"this row's prose says the post-publish archive holds {stated} rows, but the archive "
                f"ordered by created_at holds this row at position {position}; the count is prose no "
                f"checker recomputed, so it states a position that is false", path)




A105_DOC = 'docs/RELEASE_STANDARD.md'
A105_WRITER = 'scripts/run_gate.py'
#: label -> (regex over the standard, argparse flag, kind); every number the
#: regex finds must equal the flag's default ('int' or 'float').
A105_CLAIMS = (
    ('sentinel-min-ratio', re.compile(r'--sentinel-min-ratio\s+([\d.]+)'), 'sentinel-min-ratio', float),
    ('sentinel-max-cv', re.compile(r'--sentinel-max-cv\s+([\d.]+)'), 'sentinel-max-cv', float),
    ('burn-in', re.compile(r'--burn-in`[^\n]*?默认\s*(\d+)'), 'burn-in', int),
    ('rounds', re.compile(r'(\d+)\s*个\s*round'), 'rounds', int),
    ('samples per round and side', re.compile(r'每轮每侧[^\n]{0,6}?(\d+)\s*个样本'), 'min-samples', int),
)


def _a105_defaults(source):
    """Map flag name -> the default run_gate.py gives it."""
    values = {}
    for _label, _pattern, flag, cast in A105_CLAIMS:
        m = re.search(r'add_argument\("--' + re.escape(flag) + r'",\s*type=(?:int|float),\s*default=([\d.]+)\s*[,)]',
                      source)
        if m:
            values[flag] = cast(float(m.group(1))) if cast is int else cast(m.group(1))
    return values


def check_release_parameters(rep, paths, relpar_counts=None):
    """A105: the gate settings the standard documents must equal their defaults.

    Beyond the pass/fail bars A103 compares, ``docs/RELEASE_STANDARD.md`` also
    spells the *operating* parameters a reviewer is told the gate used: the
    sentinel pair (``--sentinel-min-ratio 0.90 --sentinel-max-cv 0.20``), the
    ``--burn-in`` default of 1, "4 个 round" and "每轮每侧 2 个样本".  Those numbers
    live in prose and in a fenced example, and nothing re-read them -- a default
    changed in ``scripts/run_gate.py`` leaves the standard describing a sampling
    protocol the gate no longer runs, which is exactly the kind of statement a
    reviewer cannot check.  This arm extracts every stated value and requires it
    to equal the argparse default that enforces it.
    """
    relpar_counts = relpar_counts if relpar_counts is not None else []
    relpar_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, A105_DOC)
    writer = os.path.join(repo, A105_WRITER)
    if not os.path.isfile(doc) or not os.path.isfile(writer):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
        with open(writer, encoding='utf-8') as f:
            source = f.read()
    except OSError:
        return
    defaults = _a105_defaults(source)
    for label, pattern, flag, cast in A105_CLAIMS:
        relpar_counts[0] += 1
        stated = [cast(v) for v in pattern.findall(text)]
        default = defaults.get(flag)
        if not stated or default is None:
            relpar_counts[2] += 1
            missing = A105_DOC if not stated else A105_WRITER
            add(rep, 'docs', 'WARN', 'A105-release-parameter-drift',
                f'{missing} no longer states the {label} setting that the other side carries; a sampling '
                f'protocol documented in one place and run in another cannot be checked by a reader of '
                f'either', doc if not stated else writer)
            continue
        for value in sorted(set(stated)):
            relpar_counts[1] += 1
            if value == default:
                continue
            relpar_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A105-release-parameter-drift',
                f'{A105_DOC} states {label} = {value:g}, but {A105_WRITER} defaults --{flag} to '
                f'{default:g}; the standard describes a gate setting the gate does not use', doc)




A106_PROMPT = 'docs/SCHEDULED_CYCLE_PROMPT.md'
A106_WRITER = 'scripts/run_gate.py'
A106_GOLDEN = 'benchmarks/golden/golden.json'
A106_BAR = re.compile(r'perf_index\s*(?:≥|>=)\s*([\d.]+)')
A106_ROUNDS = re.compile(r'--rounds\s+(\d+)')
A106_ACCURACY = re.compile(r'(?:accuracy|精度)[^\n\d]{0,4}(\d+)\s*/\s*(\d+)')


def check_prompt_requirements(rep, paths, prq_counts=None):
    """A106: the numbers the cycle prompt orders must equal what enforces them.

    ``docs/SCHEDULED_CYCLE_PROMPT.md`` is the instruction a scheduled cycle is
    handed, and it states its own numeric bar: ``perf_index ≥ 1.03``, the gate
    command with ``--rounds 4``, and ``12/12`` accuracy.  A100/A101 re-read the
    prompt's *flags* but never its numbers, and A103/A105 compare the release
    standard rather than the prompt, so the text that orders a cycle can state a
    bar the gate does not apply -- an agent obeying it would report a pass the
    tooling never granted.  This arm reads the prompt's stated bar, its
    ``--rounds`` value and its accuracy fraction, and requires them to equal the
    gate's ``--min-perf-index``/``--rounds`` defaults and the number of frozen
    accuracy cases in ``benchmarks/golden/golden.json``.
    """
    prq_counts = prq_counts if prq_counts is not None else []
    prq_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    prompt = os.path.join(repo, A106_PROMPT)
    writer = os.path.join(repo, A106_WRITER)
    golden = os.path.join(repo, A106_GOLDEN)
    if not (os.path.isfile(prompt) and os.path.isfile(writer) and os.path.isfile(golden)):
        return
    try:
        with open(prompt, encoding='utf-8') as f:
            text = f.read()
        with open(writer, encoding='utf-8') as f:
            source = f.read()
        with open(golden, encoding='utf-8') as f:
            gold = json.load(f)
    except (OSError, ValueError):
        return
    cases = gold.get('accuracy_cases') if isinstance(gold, dict) else None
    truth = {
        'perf_index bar': (A106_BAR.findall(text), 'min-perf-index', float),
        'gate rounds': (A106_ROUNDS.findall(text), 'rounds', int),
    }
    for label, (stated, flag, cast) in truth.items():
        prq_counts[0] += 1
        m = re.search(r'add_argument\("--' + re.escape(flag) + r'",\s*type=(?:int|float),\s*default=([\d.]+)\s*[,)]',
                      source)
        if not stated or not m:
            prq_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A106-prompt-requirement-drift',
                f'the cycle prompt and {A106_WRITER} no longer both state the {label}; the instruction a '
                f'cycle obeys and the tool it runs cannot be compared', prompt if not stated else writer)
            continue
        enforced = cast(float(m.group(1))) if cast is int else cast(m.group(1))
        for value in sorted({cast(v) for v in stated}):
            prq_counts[1] += 1
            if value == enforced:
                continue
            prq_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A106-prompt-requirement-drift',
                f'{A106_PROMPT} states the {label} as {value:g}, but {A106_WRITER} defaults --{flag} to '
                f'{enforced:g}; a cycle obeying the prompt is measuring against a bar the gate does not apply',
                prompt)
    prq_counts[0] += 1
    stated_fractions = set()
    for whole, part in A106_ACCURACY.findall(text):
        stated_fractions.add((int(whole), int(part)))
    if isinstance(cases, list) and stated_fractions:
        for w, p in sorted(stated_fractions):
            prq_counts[1] += 1
            if p == len(cases) and w == len(cases):
                continue
            prq_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A106-prompt-requirement-drift',
                f'{A106_PROMPT} requires accuracy {w}/{p}, but {A106_GOLDEN} freezes {len(cases)} accuracy '
                f'case(s); a cycle told to hit a fraction the golden cannot produce reports a bar it cannot '
                f'measure', prompt)
    else:
        prq_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A106-prompt-requirement-drift',
            f'the cycle prompt no longer states an accuracy fraction, or {A106_GOLDEN} no longer lists its '
            f'accuracy cases, so the 12/12 the prompt orders is unverifiable', prompt)



A107_DOC = 'docs/CYCLE_RUNBOOK.md'
A107_WRITER = 'scripts/run_gate.py'
A107_CALL = re.compile(r'python\s+scripts/run_gate\.py(.*?)(?:\n```|\n\n|\Z)', re.S)
A107_VALUE = re.compile(r'--(reps|rounds)\s+(\d+)')


def check_runbook_gate_values(rep, paths, rbval_counts=None):
    """A107: the gate command the runbook prints must carry the gate's defaults.

    ``docs/CYCLE_RUNBOOK.md`` is the document every cycle is told to follow, and
    its fenced gate invocation spells out ``--reps 1 --rounds 4 --accuracy``.
    A100 re-reads that block's *script* and *flags* but never the values it
    passes; A103/A105/A106 read ``docs/RELEASE_STANDARD.md`` and the cycle
    prompt.  So the command an operator copies can pass a rep count or round
    count the gate does not default to, or drop ``--accuracy``, and the runbook
    still looks correct.  This arm extracts those values from the block and
    requires them to equal ``--reps``/``--rounds`` in ``scripts/run_gate.py``,
    and requires ``--accuracy`` on both sides.
    """
    rbval_counts = rbval_counts if rbval_counts is not None else []
    rbval_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, A107_DOC)
    writer = os.path.join(repo, A107_WRITER)
    if not (os.path.isfile(doc) and os.path.isfile(writer)):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
        with open(writer, encoding='utf-8') as f:
            source = f.read()
    except OSError:
        return
    m = A107_CALL.search(text)
    rbval_counts[0] += 1
    if not m:
        rbval_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A107-runbook-gate-value-drift',
            f'{A107_DOC} no longer shows a scripts/run_gate.py invocation, so the '
            f'gate command an operator copies cannot be compared with the tool', doc)
        return
    cmd = m.group(1)
    for flag in ('reps', 'rounds'):
        rbval_counts[0] += 1
        stated = re.search(r'--' + flag + r'\s+(\d+)', cmd)
        default = re.search(r'add_argument\("--' + flag + r'",\s*type=int,\s*default=(\d+)\s*[,)]',
                            source)
        if not stated or not default:
            rbval_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A107-runbook-gate-value-drift',
                f'the runbook gate command and {A107_WRITER} no longer both state --{flag}; '
                f'the command an operator runs and the tool it invokes cannot be compared',
                doc if not stated else writer)
            continue
        rbval_counts[1] += 1
        if int(stated.group(1)) == int(default.group(1)):
            continue
        rbval_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A107-runbook-gate-value-drift',
            f'{A107_DOC} runs the gate with --{flag} {stated.group(1)}, but {A107_WRITER} '
            f'defaults --{flag} to {default.group(1)}; a cycle following the runbook measures '
            f'under settings the archived gate command does not use', doc)
    rbval_counts[0] += 1
    if '--accuracy' in cmd and re.search(r'add_argument\("--accuracy"', source):
        rbval_counts[1] += 1
    else:
        rbval_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A107-runbook-gate-value-drift',
            f'the runbook gate command no longer passes --accuracy, or {A107_WRITER} no longer '
            f'defines it, so the 12/12 accuracy the release gate requires is not measured on the '
            f'path the runbook prints', doc)


A108_DECISION = 'proposals_decision.json'
A108_LEDGER = 'benchmarks/ledger'


def check_proposal_decision_binding(rep, paths, prdb_counts=None):
    """A108: the proposal a gate dir reports approved must be the row's proposal.

    ``benchmarks/results/gates/<cycle>/proposals_decision.json`` records which
    specialist proposal the TL approved (``proposals.filed`` /
    ``proposals.approved``), and the ledger row records the same choice as
    ``proposal_id``.  A10 walks the row to the artifact path and A6 checks the
    paths resolve; nothing re-reads the *identity* the artifact commits to, so a
    dir could credit proposal A while its row files proposal B -- or credit an id
    it never listed as filed -- and both documents still pass every checker.
    This arm requires ``approved`` to be one of ``filed`` and to equal the
    ``proposal_id`` of the row for that cycle; dirs in the older format, which
    state no approved proposal, are skipped.
    """
    prdb_counts = prdb_counts if prdb_counts is not None else []
    prdb_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    ledger = os.path.join(repo, A108_LEDGER)
    if not (os.path.isdir(gates) and os.path.isdir(ledger)):
        return
    for name in sorted(os.listdir(gates)):
        art_path = os.path.join(gates, name, A108_DECISION)
        if not os.path.isfile(art_path):
            continue
        try:
            with open(art_path, encoding='utf-8') as f:
                art = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(art, dict):
            continue
        props = art.get('proposals')
        if not isinstance(props, dict):
            continue
        approved = props.get('approved')
        if not approved or not isinstance(approved, str):
            continue
        filed = props.get('filed') if isinstance(props.get('filed'), list) else []
        cycle = art.get('cycle') if isinstance(art.get('cycle'), str) else name
        row_path = os.path.join(ledger, cycle + '.json')
        try:
            with open(row_path, encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            row = None
        prdb_counts[0] += 1
        if approved in filed:
            prdb_counts[1] += 1
        else:
            prdb_counts[2] += 1
            add(rep, 'artifacts', 'WARN', 'A108-proposal-decision-binding',
                f'{cycle}/{A108_DECISION} credits {approved} as the approved proposal, but '
                f'`proposals.filed` never lists it ({", ".join(str(x) for x in filed) or "empty"}); '
                f'the gate dir reports a decision its own filing record cannot support',
                art_path)
        if not isinstance(row, dict):
            continue
        prdb_counts[0] += 1
        pid = row.get('proposal_id')
        if pid == approved:
            prdb_counts[1] += 1
        else:
            prdb_counts[2] += 1
            add(rep, 'artifacts', 'WARN', 'A108-proposal-decision-binding',
                f'{cycle}/{A108_DECISION} credits {approved} as the approved proposal, but '
                f'benchmarks/ledger/{cycle}.json files proposal_id {pid!r}; the artifact and the '
                f'row disagree about which proposal this cycle approved', art_path)


A109_ROSTER = 'docs/TEAM_PROTOCOL.md'
A109_DOCS = ('docs/SCHEDULED_CYCLE_PROMPT.md', 'docs/CYCLE_RUNBOOK.md', A109_ROSTER)
A109_ROLE = re.compile(r'(?m)^\|\s*(\d+)\s*\|\s*`([a-z0-9-]+)`\s*\|')
A109_STATED = re.compile(r'(\d+)\s*个\s*(?:只读\s*)?(?:specialist|agent|worker)')


def check_specialist_roster(rep, paths, roster_counts=None):
    """A109: the parallel roster size the documents state must be the roster.

    ``docs/TEAM_PROTOCOL.md`` §1.3 lists the specialist roles in a numbered
    table, and all three cycle documents instruct the operator to start "8 个只读
    specialist/agent".  Nothing re-counts the table against those numbers: the
    heading says 八个, the prose says 8, and the rows say 1..8, and if a role is
    added or the numbering skips, every document still reads correctly while the
    instruction to parallelise the wrong number of workers stays in force.  This
    arm requires the table's index column to run 1..N without gaps or repeats and
    requires every stated roster size in the three documents to equal N.
    """
    roster_counts = roster_counts if roster_counts is not None else []
    roster_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    roster_path = os.path.join(repo, A109_ROSTER)
    if not os.path.isfile(roster_path):
        return
    try:
        with open(roster_path, encoding='utf-8') as f:
            roster_text = f.read()
    except OSError:
        return
    rows = A109_ROLE.findall(roster_text)
    size = len(rows)
    roster_counts[0] += 1
    index = [int(n) for n, _ in rows]
    if size and index == list(range(1, size + 1)):
        roster_counts[1] += 1
    elif size:
        roster_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A109-roster-drift',
            f'{A109_ROSTER} numbers its specialist roles {index}, which is not the contiguous '
            f'1..{size} the section claims; a reader counting the roster and a reader reading the '
            f'index column get different sizes', roster_path)
    else:
        roster_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A109-roster-drift',
            f'{A109_ROSTER} no longer lists the numbered specialist roster (§1.3), so the parallel '
            f'worker count every cycle document states cannot be re-counted', roster_path)
    for rel in A109_DOCS:
        path = os.path.join(repo, rel)
        roster_counts[0] += 1
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError:
            roster_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A109-roster-drift',
                f'{rel} is gone, so the roster size it states cannot be compared with {A109_ROSTER}; '
                f'the instruction to start the specialists in parallel is unreadable', rel)
            continue
        stated = A109_STATED.findall(text)
        if not stated:
            roster_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A109-roster-drift',
                f'{rel} no longer states how many read-only specialists to start in parallel, while '
                f'{A109_ROSTER} lists {size}; the cycle instruction and the roster drifted apart', path)
            continue
        if size and all(int(v) == size for v in stated):
            roster_counts[1] += 1
            continue
        roster_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A109-roster-drift',
            f'{rel} says {"/".join(sorted(set(stated)))} specialist(s) in parallel, but {A109_ROSTER} '
            f'lists {size} role(s); a cycle following the instruction would start a roster that does '
            f'not exist', path)


A110_DOCS = ('docs/SCHEDULED_CYCLE_PROMPT.md', 'docs/CYCLE_RUNBOOK.md',
             'docs/TEAM_PROTOCOL.md', 'docs/RELEASE_STANDARD.md')
A110_REF = re.compile(r'\b([A-Z][A-Z0-9_]{2,}\.md)\b')
A110_CREATED = frozenset(('RELEASE_NOTES.md',))
A110_PRUNE = frozenset(('.git', '.orchestrator', 'node_modules', '.dsh-ppt', '__pycache__'))


def check_document_references(rep, paths, docref_counts=None):
    """A110: a document a cycle is handed must not name a file that is gone.

    The four documents that govern a cycle (the prompt, the runbook, the team
    protocol and the release standard) name each other and the supporting
    analyses, proposals and reports by filename.  Nothing resolves those names:
    A100/A101/A102 re-read *commands* and A106/A107/A109 re-read *numbers*, so a
    document can cite an analysis that was renamed or removed and still be read
    as authoritative.  This arm requires every ``SOMETHING.md`` a cycle document
    names to exist somewhere in the tree by basename, except the release-notes
    file the standard tells the operator to create at publish time.
    """
    docref_counts = docref_counts if docref_counts is not None else []
    docref_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    names = set()
    for here, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in A110_PRUNE]
        for name in files:
            if name.endswith('.md'):
                names.add(name)
    for rel in A110_DOCS:
        path = os.path.join(repo, rel)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError:
            continue
        for ref in sorted(set(A110_REF.findall(text))):
            docref_counts[0] += 1
            if ref in names or ref in A110_CREATED:
                docref_counts[1] += 1
                continue
            docref_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A110-document-reference',
                f'{rel} names {ref}, but no file of that name is anywhere in the tree; a reader '
                f'following the reference lands on nothing', path)


A111_DOCS = ('docs/DECISION_PACKET_GATE.md', 'docs/BALLOT_GATE.md')
A111_PROPOSAL = re.compile(r'\b(PROPOSAL_[A-Z0-9_]+\.md)\b')

A113_BASIS = re.compile(r'(?:ledger/|row\s+)(\d{6})')
A114_GATE_ID = re.compile(r'\bgates/(\d{6}(?:-r\d+)?)(?![\w-])')
A115_WF = '.github/workflows/perf-gate.yml'
A115_DOC = 'docs/RELEASE_STANDARD.md'
A115_GATE = 'scripts/run_gate.py'
A115_CALL = re.compile(r'python\s+scripts/run_gate\.py(.*?)(?:\n```|\n\n|\Z)', re.S)
A116_ROOTS = ('scripts', 'benchmarks', 'docs', 'tests', 'engine', 'mini_vllm', '.github')
A116_REF = re.compile(r'([A-Za-z0-9_][\w./-]*\.(?:py|md|json)):(\d+)(?:[-–](\d+))?')
A116_SKIP = frozenset(('.git', 'node_modules', '.orchestrator', '__pycache__'))
A117_README = 'README.md'
A117_SAMPLING = 'mini_vllm/sampling_params.py'
A117_PROTOCOL = 'mini_vllm/server/protocol.py'
A117_SERVER = 'mini_vllm/server/api_server.py'
A117_BENCH = 'benchmarks/bench_cpu.py'
A117_ROW = re.compile(r'(?m)^\|\s*`(\w+)`(?:（[^）]*）)?\s*\|\s*([^|]+?)\s*\|')
A117_FIELD = re.compile(r'(?m)^    (\w+): [^=\n]+= (.+?)\s*$')
A117_API = re.compile(r'API\s*默认\s*(\d+)')
A117_N = re.compile(r'n: int = Field\(default=(\d+)')
A117_REPS = re.compile(r'`--reps N`[^\n]*?默认\s*(\d+)')
A117_BENCH_REPS = re.compile(r'"--reps", type=int, default=(\d+)')
A117_SCEN = re.compile(r'(\d+)\s*个场景（S0[–-]S(\d+)）')
A118_README = os.path.join('README.md')
A118_CALL = re.compile(r'python3?\s+(?:-m\s+([\w.]+)|([\w./-]+\.py))([^\n;&|`]*)')
A118_ARG = re.compile(r'"(--[\w-]+)"')
A118_TABLE = re.compile(r'(?m)^\|\s*`([\w./-]+\.(?:py|md|json|csv))`')
A112_BALLOT = 'docs/BALLOT_GATE.md'
A112_COST = 'benchmarks/results/gates/143007/ballot_cost.json'
A112_ROW = re.compile(r'^\|\s*\*{0,2}([A-E])(?:（[^）]*）)?\*{0,2}\s*\|')
A112_NUM = re.compile(r'-?\d+(?:\.\d+)?')
# column -> (json field, display multiplier, tolerance)
A112_FIELDS = (
    ('cv_clear', 100.0, 0.051),
    ('land_rate_true_3pct', 100.0, 0.051),
    ('cycles_per_landing_3pct', 1.0, 0.0051),
    ('cycle_cost_minutes_for_3pct', 1.0, 0.051),
    ('p_pass_true_2pct', 100.0, 0.051),
    ('false_accepts_per_100_draws', 1.0, 0.0051),
)



def _a111_docs(repo):
    """Map basename -> set of .md files that name it, across the whole tree."""
    named = {}
    pattern = A110_REF
    for here, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in A110_PRUNE]
        for name in files:
            if not name.endswith('.md'):
                continue
            path = os.path.join(here, name)
            try:
                with open(path, encoding='utf-8', errors='replace') as f:
                    text = f.read()
            except OSError:
                continue
            for ref in pattern.findall(text):
                if ref == name:
                    continue
                named.setdefault(ref, set()).add(os.path.relpath(path, repo))
    return named


def check_decision_references(rep, paths, dref_counts=None):
    """A111: the documents the gate decision rests on must resolve both ways.

    ``docs/DECISION_PACKET_GATE.md`` is the packet that prices the gate options
    and ``docs/BALLOT_GATE.md`` is the ballot a human votes on; both name the
    analyses and proposals their numbers come from, and both are named by the
    five ``docs/PROPOSAL_*.md`` files they decide.  A110 resolves the *cycle*
    documents' references only, so these two can cite a removed analysis -- or a
    proposal can sit in the tree that no document anywhere cites, invisible to
    the vote -- without a checker saying so.  This arm resolves every ``.md`` the
    two decision documents name, and requires every ``docs/PROPOSAL_*.md`` to be
    cited by at least one other document.
    """
    dref_counts = dref_counts if dref_counts is not None else []
    dref_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    named = _a111_docs(repo)
    present = set()
    for here, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in A110_PRUNE]
        for name in files:
            if name.endswith('.md'):
                present.add(name)
    for rel in A111_DOCS:
        path = os.path.join(repo, rel)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError:
            continue
        for ref in sorted(set(A110_REF.findall(text))):
            dref_counts[0] += 1
            if ref in present:
                dref_counts[1] += 1
                continue
            dref_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A111-decision-reference',
                f'{rel} names {ref}, but no file of that name is in the tree; the packet or ballot '
                f'cites evidence a reader cannot open', path)
    proposals = os.path.join(repo, 'docs')
    if not os.path.isdir(proposals):
        return
    for name in sorted(os.listdir(proposals)):
        if not (name.startswith('PROPOSAL_') and name.endswith('.md')):
            continue
        dref_counts[0] += 1
        cited_by = named.get(name) or set()
        if cited_by:
            dref_counts[1] += 1
            continue
        dref_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A111-decision-reference',
            f'docs/{name} is cited by no other document in the tree; a proposal nobody references '
            f'cannot reach the ballot or the decision packet that price it',
            os.path.join(proposals, name))


def _a112_rows(text):
    """Parse the ballot's option tables: ``id -> (bar cells, reading cells)``."""
    bars, readings = {}, {}
    for line in text.splitlines():
        if not line.startswith('|'):
            continue
        cells = [c.strip().strip('*').strip() for c in line.strip().strip('|').split('|')]
        match = A112_ROW.match(line)
        if not match:
            continue
        option = match.group(1)
        if len(cells) == 4:
            bars.setdefault(option, cells[1])
        elif len(cells) == 7:
            readings.setdefault(option, cells[1:7])
    return bars, readings


def check_ballot_evidence(rep, paths, ballot_counts=None):
    """A112: the ballot's option tables must be the numbers its evidence measured.

    ``docs/BALLOT_GATE.md`` prices five gate configurations for a human vote: per
    option it states the bar, the CV pass rate, the landing rate, the cycles and
    wall clock one real +3% needs, the +2% pass rate and the false accepts per 100
    draws.  A111 only resolves the *names* the ballot cites; nothing re-reads the
    numbers against ``ballot_cost.json``, the measurement the same cycle committed
    beside it.  A ballot edited by hand, or a re-run of ``ballot_cost.py`` that
    moves a field, leaves a vote priced from numbers the evidence no longer holds
    -- and the human has no way to see it, because the table and its source are
    two files that never meet.  This arm binds each stated table cell to the
    field it came from, at the precision the ballot displays.
    """
    ballot_counts = ballot_counts if ballot_counts is not None else []
    ballot_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    doc = os.path.join(repo, A112_BALLOT)
    cost = os.path.join(repo, A112_COST)
    if not (os.path.isfile(doc) and os.path.isfile(cost)):
        return
    try:
        with open(doc, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    try:
        with open(cost, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    options = {o.get('id'): o for o in data.get('options') or [] if isinstance(o, dict)}
    bars, readings = _a112_rows(text)

    def claim(option, field, stated, expected, tol, where):
        ballot_counts[0] += 1
        if expected is not None and abs(stated - expected) <= tol:
            ballot_counts[1] += 1
            return
        ballot_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A112-ballot-evidence',
            f'{A112_BALLOT} prices option {option} at {stated:g} for {field}, but the evidence '
            f'beside it measured {expected}; the vote would be cast on a number nothing recomputes',
            f'{where} ({A112_COST})')

    for option in sorted(bars):
        entry = options.get(option) or {}
        stated = A112_NUM.search(bars[option])
        expected = entry.get('bar')
        if stated is None or expected is None:
            continue
        claim(option, 'bar', float(stated.group()), float(expected), 0.00051,
              f'{A112_BALLOT} §1 option table')
    for option in sorted(readings):
        entry = options.get(option) or {}
        for cell, (field, scale, tol) in zip(readings[option], A112_FIELDS):
            stated = A112_NUM.search(cell)
            expected = entry.get(field)
            if stated is None or expected is None:
                continue
            if '%' in cell:
                expected = float(expected) * scale
            claim(option, field, float(stated.group()), float(expected), tol,
                  f'{A112_BALLOT} §2 option table')
    prose = (
        ('cv_clear_all_fields', r'CV 放行率\s*([\d.]+)', 1.0, 0.00051),
        ('cv_clear_decision_fields', r'CV 放行率[^\n]*?/\s*([\d.]+)', 1.0, 0.00051),
        ('draw_seconds', r'draw\s+(\d+(?:\.\d+)?)\s*s', 1.0, 0.051),
    )
    for field, pattern, scale, tol in prose:
        expected = data.get(field)
        stated = re.search(pattern, text)
        if expected is None or stated is None:
            continue
        claim('(prose)', field, float(stated.group(1)), float(expected) * scale, tol,
              f'{A112_BALLOT} §1 inputs')


A121_CLAIM = re.compile(r"(\d+(?:\.\d+)?)\s+is\s+v(\d{3})'s decode_b8 candidate")
A121_VERSIONS = os.path.join('benchmarks', 'results', 'versions')
#: b8_tok_s is printed to two decimals while metrics.csv keeps four, so a row
#: that rounds has to be accepted as agreeing with its source.
A121_TOL = 0.0051


def _a121_case_value(path, case):
    """The ``candidate`` cell of *case* in a frozen metrics.csv, or None."""
    try:
        with open(path, encoding='utf-8', newline='') as f:
            for row in csv.DictReader(f):
                if row.get('case') != case:
                    continue
                try:
                    return float(row.get('candidate'))
                except (TypeError, ValueError):
                    return None
    except OSError:
        return None
    return None


def check_b8_provenance(rep, paths, b8prov_counts=None):
    """A121: a B8 stated as a version's candidate must be that version's candidate.

    ``no_gate.json`` rows explain their ``b8_tok_s`` in prose, and many say the
    number *is* a released version's ``decode_b8`` candidate.  A113 resolves the
    row ids that prose names and deliberately leaves every quoted number alone,
    so the sentence tying the row's headline number to a frozen bundle is read
    by nothing: the version could be republished on other measurements, or the
    prose copied from another cycle, and the B8 keeps its claimed provenance.
    This arm reads only the self-identifying form ``X is vNNN's decode_b8
    candidate`` -- the looser prose that merely mentions a version is left
    alone, because it does not claim to quote it -- and requires both the
    quoted number and the artifact's own ``b8_tok_s`` to equal the frozen
    ``candidate`` cell, within the half-unit the two-decimal print rounds.
    """
    b8prov_counts = b8prov_counts if b8prov_counts is not None else []
    b8prov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, 'no_gate.json')
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        basis = data.get('b8_basis')
        if not isinstance(basis, str) or not basis:
            continue
        claim = A121_CLAIM.search(basis)
        if claim is None:
            continue
        quoted, version = float(claim.group(1)), 'v' + claim.group(2)
        source = os.path.join(repo, A121_VERSIONS, version, 'metrics.csv')
        frozen = _a121_case_value(source, 'decode_b8')
        b8prov_counts[0] += 1
        if frozen is None:
            b8prov_counts[2] += 1
            add(rep, 'gates', 'WARN', 'A121-b8-provenance',
                f'{name}/no_gate.json says its B8 is the decode_b8 candidate of {version}, '
                f'but {version} holds no candidate row for that case; the claimed provenance '
                f'cannot be read', artifact)
            continue
        if abs(quoted - frozen) > A121_TOL:
            b8prov_counts[2] += 1
            add(rep, 'gates', 'WARN', 'A121-b8-provenance',
                f'{name}/no_gate.json says its B8 is the decode_b8 candidate of {version}, '
                f'but the frozen candidate is {frozen}; the prose quotes a number the bundle '
                f'does not hold', artifact)
            continue
        field = data.get('b8_tok_s')
        if isinstance(field, (int, float)) and abs(float(field) - quoted) > A121_TOL:
            b8prov_counts[2] += 1
            add(rep, 'gates', 'WARN', 'A121-b8-provenance',
                f'{name}/no_gate.json states b8_tok_s={field} but its own basis quotes '
                f'{quoted} as the candidate of {version}; the headline number and the '
                f'provenance beside it disagree', artifact)
            continue
        b8prov_counts[1] += 1


A122_RAW = os.path.join('benchmarks', 'results', 'gates')
A122_PASSED = re.compile(r'(\d+)\s+passed')
A122_TALLY = (
    ('failed', re.compile(r'(\d+)\s+failed')),
    ('skipped', re.compile(r'(\d+)\s+skipped')),
    ('errors', re.compile(r'(\d+)\s+(?:error|errors)')),
)


def check_pytest_raw_consistency(rep, paths, rawpy_counts=None):
    """A122: a pytest.json's ``raw`` line must agree with its own numbers.

    A48 compares a row's ``test_suite.raw`` with the row's ``passed`` and the
    row's ``passed`` with the artifact's, but never opens the artifact against
    itself: ``pytest.json`` ships a human ``raw`` summary beside the structured
    ``passed``/``failed``/``skipped``/``errors`` fields, and the two are written
    by different code.  A row can therefore ship an artifact whose summary line
    reads ``2160 passed, 1 warning`` beside ``passed: 8`` and every checker
    stays green, because each one reads only one of the two claims.  This arm
    requires the summary line to state the passed count and to agree with each
    non-zero tally; a silent summary describes no failures, so a non-zero field
    with nothing in the line is a disagreement too.
    """
    rawpy_counts = rawpy_counts if rawpy_counts is not None else []
    rawpy_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, A122_RAW)
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, 'pytest.json')
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        raw = data.get('raw')
        if not isinstance(raw, str) or not raw:
            continue
        passed = data.get('passed')
        if isinstance(passed, int):
            rawpy_counts[0] += 1
            stated = A122_PASSED.search(raw)
            if stated is None:
                rawpy_counts[2] += 1
                add(rep, 'gates', 'WARN', 'A122-pytest-raw',
                    f'{name}/pytest.json records passed={passed} but its summary line '
                    f'states no passed count, so the two claims cannot be compared',
                    artifact)
            elif int(stated.group(1)) != passed:
                rawpy_counts[2] += 1
                add(rep, 'gates', 'WARN', 'A122-pytest-raw',
                    f'{name}/pytest.json records passed={passed} but its summary line '
                    f'says {stated.group(1)} passed; the artifact disagrees with itself',
                    artifact)
            else:
                rawpy_counts[1] += 1
        for key, pattern in A122_TALLY:
            value = data.get(key)
            stated = pattern.search(raw)
            if not isinstance(value, int):
                continue
            if value == 0 and stated is None:
                continue
            rawpy_counts[0] += 1
            if stated is not None and int(stated.group(1)) == value:
                rawpy_counts[1] += 1
                continue
            rawpy_counts[2] += 1
            found = 'nothing' if stated is None else f'{stated.group(1)}'
            add(rep, 'gates', 'WARN', 'A122-pytest-raw',
                f'{name}/pytest.json records {key}={value} but its summary line states '
                f'{found}; the artifact disagrees with itself', artifact)


A123_NOTE = re.compile(r'(\d+)\s*=\s*(\d+)\s+baseline[^+]*\+\s*(\d+)')


def check_suite_note_arithmetic(rep, paths, suitenote_counts=None):
    """A123: the arithmetic a row states in ``test_suite.note`` must be its own.

    Rows explain their suite result in prose -- "2200 = 2192 baseline ... + 8
    new tests" -- and A48 recomputes only the structured ``delta``, never the
    sentence: the note is free text beside numbers nobody re-reads.  A row
    whose note kept an older baseline, or whose growth was retyped, states an
    arithmetic the row itself contradicts while every checker stays green.
    This arm reads the three-number form and requires the result to be the
    row's ``passed``, the minuend to be its ``baseline``, and the sum to hold.
    """
    suitenote_counts = suitenote_counts if suitenote_counts is not None else []
    suitenote_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        for fname in ('no_gate.json', 'proposals_decision.json'):
            artifact = os.path.join(gates, name, fname)
            if not os.path.isfile(artifact):
                continue
            try:
                with open(artifact, encoding='utf-8') as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            suite = data.get('test_suite')
            if not isinstance(suite, dict):
                continue
            note = suite.get('note')
            if not isinstance(note, str):
                continue
            claim = A123_NOTE.search(note)
            if claim is None:
                continue
            total, base, grown = (int(x) for x in claim.groups())
            suitenote_counts[0] += 1
            problems = []
            if isinstance(suite.get('passed'), int) and suite['passed'] != total:
                problems.append(f'states {total} passed but records {suite["passed"]}')
            if isinstance(suite.get('baseline'), int) and suite['baseline'] != base:
                problems.append(f'states {base} baseline but records {suite["baseline"]}')
            if total != base + grown:
                problems.append(f'{total} is not {base} + {grown}')
            if problems:
                suitenote_counts[2] += 1
                add(rep, 'gates', 'WARN', 'A123-suite-note',
                    f'{name}/{fname} test_suite.note ' + '; '.join(problems) +
                    '; the row contradicts the arithmetic it states', artifact)
                break
            suitenote_counts[1] += 1
            break


#: A124: the fields a cycle records twice -- once in the proposal record and
#: once in the no-gate row -- must agree; nothing compared the two copies.
A124_FIELDS = ("cycle", "kind", "decision", "branch", "base_sha", "passed",
               "perf_index", "b8_tok_s", "main_touched")


def check_sibling_decision_agreement(rep, paths, sibdec_counts=None):
    """A124: the proposal record and the no-gate row must record one decision.

    A release-safety cycle writes its decision twice: ``proposals_decision.json``
    records what the TL approved and ``no_gate.json`` records what was decided,
    and both carry ``decision``, ``perf_index``, ``b8_tok_s``, ``branch``,
    ``base_sha`` and ``passed``.  A123 reads the note in whichever file it finds
    first, A10 walks a row to its artifact, but no arm opened the two siblings
    against each other: an artifact edited after the fact leaves one copy saying
    ``rejected`` and the other ``accepted`` while every checker stays green.
    This arm requires every field both copies carry to be equal.
    """
    sibdec_counts = sibdec_counts if sibdec_counts is not None else []
    sibdec_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        record = os.path.join(gates, name, "proposals_decision.json")
        row = os.path.join(gates, name, "no_gate.json")
        if not (os.path.isfile(record) and os.path.isfile(row)):
            continue
        loaded = []
        for artifact in (record, row):
            try:
                with open(artifact, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = None
            loaded.append(data if isinstance(data, dict) else None)
        if loaded[0] is None or loaded[1] is None:
            continue
        problems = []
        for field in A124_FIELDS:
            if field not in loaded[0] or field not in loaded[1]:
                continue
            sibdec_counts[0] += 1
            left, right = loaded[0][field], loaded[1][field]
            if left != right:
                sibdec_counts[2] += 1
                problems.append("%s is %r in the proposal record but %r in the row"
                                % (field, left, right))
            else:
                sibdec_counts[1] += 1
        if problems:
            add(rep, "gates", "WARN", "A124-sibling-decision",
                "%s: the two records of one decision disagree -- %s"
                % (name, "; ".join(problems)), record)


#: A125: a bundle stores a case's ratio beside the two numbers it came from;
#: the direction depends on the unit, and nothing re-divides them.
A125_LATENCY = ("prefill", "ttft", "_ms")


def _a125_latency(case):
    name = str(case).lower()
    return any(mark in name for mark in A125_LATENCY)


def check_bundle_ratio_arithmetic(rep, paths, bratio_counts=None):
    """A125: a bundle's ``ratio`` must be the ratio of its own two numbers.

    ``versions/vNNN/manifest.json`` stores, per case, ``baseline``,
    ``candidate`` and ``ratio``; ``metrics.csv`` restates the same triple.  A13
    binds the CSV cell to the manifest cell and A13's payload arm binds both to
    the ledger -- but every one of those readers compares one declaration with
    another declaration, so nothing in the tree ever divides the two numbers to
    see whether the ratio between them is the ratio that was written.  A ratio
    retyped, or divided the wrong way round after a unit change, agrees with
    itself everywhere while claiming a speedup the pair does not show.
    This arm recomputes each ratio: candidate/baseline for throughput, and
    baseline/candidate where smaller is better (prefill TTFT).
    """
    bratio_counts = bratio_counts if bratio_counts is not None else []
    bratio_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    if not os.path.isdir(vroot):
        return
    for name in sorted(os.listdir(vroot)):
        manifest = os.path.join(vroot, name, "manifest.json")
        if not os.path.isfile(manifest):
            continue
        try:
            with open(manifest, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        cases = data.get("cases") if isinstance(data, dict) else None
        if not isinstance(cases, dict):
            continue
        problems = []
        for case in sorted(cases):
            cell = cases[case]
            if not isinstance(cell, dict):
                continue
            try:
                base = float(cell["baseline"])
                cand = float(cell["candidate"])
                stated = float(cell["ratio"])
            except (KeyError, TypeError, ValueError):
                continue
            if base == 0 or cand == 0:
                continue
            bratio_counts[0] += 1
            want = base / cand if _a125_latency(case) else cand / base
            if abs(stated - want) > 1e-6 * max(1.0, abs(want)):
                bratio_counts[2] += 1
                problems.append("%s states ratio %.6f but %s/%s is %.6f"
                                % (case, stated, "baseline" if _a125_latency(case)
                                   else "candidate",
                                   "candidate" if _a125_latency(case) else "baseline",
                                   want))
            else:
                bratio_counts[1] += 1
        if problems:
            add(rep, "versions", "WARN", "A125-bundle-ratio",
                "%s manifest.json: %s" % (name, "; ".join(problems)), manifest)


def check_cumulative_chain(rep, paths, cumchain_counts=None):
    """A126: each bundle's ``cumulative`` must be the last one times its own gain.

    ``cumulative`` is the release chain: every accepted cycle multiplies the
    running product by its own ``perf_index`` and freezes the result in
    ``versions/vNNN/manifest.json``.  A13 binds that number to the ledger row
    and the dashboard reprints it, but every reader compares one declaration
    with another declaration -- nothing multiplies the chain, so a bundle whose
    ``perf_index`` was revised after the fact, or whose cumulative was retyped,
    leaves a product no factor of the archive produces while all readers agree.
    This arm re-multiplies the accepted bundles in version order.
    """
    cumchain_counts = cumchain_counts if cumchain_counts is not None else []
    cumchain_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    if not os.path.isdir(vroot):
        return
    running = 1.0
    for name in sorted(os.listdir(vroot)):
        manifest = os.path.join(vroot, name, "manifest.json")
        if not os.path.isfile(manifest):
            continue
        try:
            with open(manifest, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        try:
            stated = float(data["cumulative"])
            gain = float(data["perf_index"])
        except (KeyError, TypeError, ValueError):
            continue
        cumchain_counts[0] += 1
        want = running * gain
        if abs(stated - want) > 1e-9 * max(1.0, abs(want)):
            cumchain_counts[2] += 1
            add(rep, "versions", "WARN", "A126-cumulative-chain",
                "%s manifest.json states cumulative %.9f but %.9f x this "
                "cycle's perf_index %.6f is %.9f"
                % (name, stated, running, gain, want), manifest)
        else:
            cumchain_counts[1] += 1
        running = stated


def check_new_tests_changed(rep, paths, ntchg_counts=None):
    """A127: a cycle's ``new_tests`` must be files the cycle says it changed.

    ``pytest.json`` credits suite growth to ``new_tests`` and ``no_gate.json``
    lists the files the cycle touched in ``changed_files``.  A57 asks only
    whether the named file still exists, A19 only that the landed files are a
    subset of the row, so nothing ever opened the two lists of one cycle
    together: an artifact can credit its growth to a file the same cycle's own
    record does not claim to have written, and every checker stays green.
    Only the leading path token is read (some entries carry a prose note after
    the path, or a ``::node`` suffix); an entry naming no path makes no claim.
    """
    ntchg_counts = ntchg_counts if ntchg_counts is not None else []
    ntchg_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "pytest.json")
        record = os.path.join(gates, name, "no_gate.json")
        if not (os.path.isfile(artifact) and os.path.isfile(record)):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                suite = json.load(f)
            with open(record, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        entries = suite.get("new_tests") if isinstance(suite, dict) else None
        changed = row.get("changed_files") if isinstance(row, dict) else None
        if not isinstance(entries, list) or not isinstance(changed, list):
            continue
        set_changed = {str(c).strip() for c in changed}
        problems = []
        for entry in entries:
            parts = str(entry).split()
            token = str(entry).split("::")[0].split()[0] if parts else ""
            if not token or not token.startswith("tests/"):
                continue
            ntchg_counts[0] += 1
            if token in set_changed:
                ntchg_counts[1] += 1
            else:
                ntchg_counts[2] += 1
                problems.append(token)
        if problems:
            add(rep, "gates", "WARN", "A127-new-tests-changed",
                "%s: pytest.json credits growth to %s, which this cycle's own "
                "changed_files does not list" % (name, ", ".join(problems)),
                artifact)


def check_primary_statistic(rep, paths, primstat_counts=None):
    """A128: the statistic the gate compares must be the median of its sample.

    ``comparison.json`` stores, per case and arm, the sample it took
    (``primary_tok_s_values``) and the single number the gate compares
    (``primary_tok_s``).  Every reader -- the ledger row, the ratio, the
    ``perf_index``, the frozen bundle -- consumes the scalar; A? reads the CV of
    the sample beside it.  Nothing re-derives the scalar from the sample, so a
    comparison carrying a hand-edited or stale ``primary_tok_s`` (say the mean of
    one round, or a value from the other arm) states a performance the samples it
    ships do not support while every checker stays green.  This arm requires the
    scalar to be the median of the values stored beside it.
    """
    primstat_counts = primstat_counts if primstat_counts is not None else []
    primstat_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in sorted(metrics):
            cell = metrics[case]
            if not isinstance(cell, dict):
                continue
            for arm in ("baseline", "candidate"):
                side = cell.get(arm)
                if not isinstance(side, dict):
                    continue
                values = side.get("primary_tok_s_values")
                stated = side.get("primary_tok_s")
                if not isinstance(values, list) or not values:
                    continue
                if not isinstance(stated, (int, float)):
                    continue
                sample = [float(v) for v in values if isinstance(v, (int, float))]
                if not sample:
                    continue
                primstat_counts[0] += 1
                want = statistics.median(sample)
                if abs(float(stated) - want) > 1e-6 * max(1.0, abs(want)):
                    primstat_counts[2] += 1
                    problems.append("%s/%s states primary_tok_s %.6f but the median "
                                    "of its %d samples is %.6f"
                                    % (case, arm, float(stated), len(sample), want))
                else:
                    primstat_counts[1] += 1
        if problems:
            add(rep, "gates", "WARN", "A128-primary-statistic",
                "%s comparison.json: %s" % (name, "; ".join(problems)), artifact)


def check_ttft_p50_median(rep, paths, ttftmed_counts=None):
    """A129: the latency the ratio divides must be the median of its sample.

    ``comparison.json`` stores, per case and arm, the ttft sample it took
    (``ttft_values``) and the single number the gate compares (``ttft_p50_ms``).
    A129 checks the mirror-image of A128 on the latency side: the scalar is what
    ``case_ratio`` divides for ``prefill_512`` and what the ledger row and the
    frozen bundle quote as latency, while ``ttft_values`` is only read for its CV
    and its spread.  Nothing re-derives the scalar from the sample, so a
    comparison carrying a stale or hand-edited ``ttft_p50_ms`` (a p50 from an
    earlier run, the mean of the shallow rounds, or the other arm's number)
    states a latency its own samples do not support while every checker stays
    green.  A11 replays the medians of ``ttft_values`` to reproduce a *ledger
    row's* ``perf_index``; it never compares the replay to the stored
    ``ttft_p50_ms`` field, so a mis-stated scalar there is invisible.  This arm
    requires the scalar to be the median of the values stored beside it.
    """
    ttftmed_counts = ttftmed_counts if ttftmed_counts is not None else []
    ttftmed_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in sorted(metrics):
            cell = metrics[case]
            if not isinstance(cell, dict):
                continue
            for arm in ("baseline", "candidate"):
                side = cell.get(arm)
                if not isinstance(side, dict):
                    continue
                values = side.get("ttft_values")
                stated = side.get("ttft_p50_ms")
                if not isinstance(values, list) or not values:
                    continue
                if not isinstance(stated, (int, float)):
                    continue
                sample = [float(v) for v in values if isinstance(v, (int, float))]
                if not sample:
                    continue
                ttftmed_counts[0] += 1
                want = statistics.median(sample)
                if abs(float(stated) - want) > 1e-6 * max(1.0, abs(want)):
                    ttftmed_counts[2] += 1
                    problems.append("%s/%s states ttft_p50_ms %.6f but the median "
                                    "of its %d samples is %.6f"
                                    % (case, arm, float(stated), len(sample), want))
                else:
                    ttftmed_counts[1] += 1
        if problems:
            add(rep, "gates", "WARN", "A129-ttft-p50-median",
                "%s comparison.json: %s" % (name, "; ".join(problems)), artifact)


def check_decode_dual_throughput(rep, paths, dualtp_counts=None):
    """A130: the two throughputs a decode comparison publishes must agree.

    A decode cell of ``comparison.json`` stores the same measured token rate
    twice, under two names: ``decode_tok_s``, which is what the tables, the trend
    plots and the human-facing summaries quote, and ``primary_tok_s``, which is
    the scalar the gate divides and the ledger row records.  ``collect`` writes
    both from one number, but no arm compares them: A128 requires
    ``primary_tok_s`` to be the median of ``primary_tok_s_values`` and A66
    requires the CV to be that vector's dispersion, so a ``decode_tok_s`` that
    was edited, or copied from the other arm, makes the artifact publish two
    different speeds for one run while every checker stays green -- and the
    reader who quotes the number nobody gates is the one who is wrong.  For
    ``prefill_512`` the two fields are genuinely different quantities (overall
    versus decode-phase throughput), so the arm only speaks about the cases
    whose name starts with ``decode``.
    """
    dualtp_counts = dualtp_counts if dualtp_counts is not None else []
    dualtp_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in sorted(metrics):
            if not case.startswith("decode"):
                continue
            cell = metrics[case]
            if not isinstance(cell, dict):
                continue
            for arm in ("baseline", "candidate"):
                side = cell.get(arm)
                if not isinstance(side, dict):
                    continue
                primary = side.get("primary_tok_s")
                decode = side.get("decode_tok_s")
                if not isinstance(primary, (int, float)):
                    continue
                if not isinstance(decode, (int, float)):
                    continue
                dualtp_counts[0] += 1
                if abs(float(decode) - float(primary)) > 1e-9 * max(1.0, abs(float(primary))):
                    dualtp_counts[2] += 1
                    problems.append("%s/%s publishes decode_tok_s %.6f but the gated "
                                    "primary_tok_s is %.6f"
                                    % (case, arm, float(decode), float(primary)))
                else:
                    dualtp_counts[1] += 1
        if problems:
            add(rep, "gates", "WARN", "A130-decode-dual-throughput",
                "%s comparison.json: %s" % (name, "; ".join(problems)), artifact)


def check_token_agreement(rep, paths, tokagree_counts=None):
    """A131: the agreement a row is refused on must be its own cases' tokens.

    ``accuracy.json`` states ``token_agreement`` -- the per-token ratio that
    ``record_ledger.accuracy_gate()`` refuses a row on ("token_agreement=0.5")
    and that the gate's 12/12 claim is read beside.  A67 checks each case's
    ``exact`` flag and ``first_mismatch`` index against the two id lists stored
    in the same row, and says so in its own docstring: ``token_agreement`` is
    left alone.  So the one number that decides whether a version may land is
    the only value in the file nothing re-derives: a run whose cases all match
    but whose scalar was copied from another arm (or scaled to 1.0) reads as a
    clean pass while the ids beside it disagree.  This arm recomputes the field
    from the archived ids -- matching positions over the summed shorter length
    of each case, which reproduces all 122 archived files exactly.
    """
    tokagree_counts = tokagree_counts if tokagree_counts is not None else []
    tokagree_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "accuracy.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        cases = data.get("cases") if isinstance(data, dict) else None
        stated = data.get("token_agreement") if isinstance(data, dict) else None
        if not isinstance(cases, list) or not isinstance(stated, (int, float)):
            continue
        matched = 0
        compared = 0
        for case in cases:
            if not isinstance(case, dict):
                continue
            want = case.get("expected_token_ids")
            got = case.get("actual_token_ids")
            if not isinstance(want, list) or not isinstance(got, list):
                continue
            width = min(len(want), len(got))
            compared += width
            matched += sum(1 for a, b in zip(want[:width], got[:width]) if a == b)
        if not compared:
            continue
        tokagree_counts[0] += 1
        derived = matched / compared
        if abs(float(stated) - derived) > 1e-12 * max(1.0, abs(derived)):
            tokagree_counts[2] += 1
            add(rep, "gates", "WARN", "A131-token-agreement",
                "%s accuracy.json states token_agreement %r but its own cases' ids "
                "give %d of %d positions matching (%r); accuracy_gate refuses a row "
                "on this number, so a value the archived ids contradict decides a "
                "release" % (name, stated, matched, compared, derived), artifact)
        else:
            tokagree_counts[1] += 1


A132_REASON = re.compile(r"perf_index=([0-9]+\.[0-9]+)<([0-9]+\.[0-9]+)")


def check_failure_reason_numbers(rep, paths, frnum_counts=None):
    """A132: a gate's failure reason must quote the gate's own numbers.

    ``gate.json`` records a ``decision``, a ``perf_index`` and -- for the runs
    the gate refused -- a ``failure_reasons`` list such as
    ``"perf_index=0.994<1.03"``.  That sentence is the artifact's own voice:
    it is what the ledger prose, the dashboard and every post-mortem repeat,
    and what a reader checks the decision against.  Nothing re-reads it: A65
    recomputes a *stored* ``perf_index`` from the ratios in the same file and
    the verdict arm parses the decision, but the numbers embedded in the
    reason text are never compared with the fields beside them, so a reason
    line that quotes a friendlier index (or a threshold from an older gate
    rule) would document a refusal the file's own numbers do not support.

    The arm extracts every ``perf_index=<quoted><<`` pair, requires the quoted
    index to be the recorded ``perf_index`` rounded to the printed number of
    decimals (the writer formats it, so the tolerance is half a unit in the
    last place), and requires the printed threshold to be ``min_perf_index``
    when that field exists.  Files that quote no such pair, or record no finite
    index, make no claim.

    ``frnum_counts`` is [reason lines read, numbers compared, contradicted].
    """
    frnum_counts = frnum_counts if frnum_counts is not None else []
    frnum_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "gate.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        reasons = data.get("failure_reasons")
        if not isinstance(reasons, list):
            continue
        text = "; ".join(str(r) for r in reasons)
        match = A132_REASON.search(text)
        if match is None:
            continue
        frnum_counts[0] += 1
        quoted = float(match.group(1))
        threshold = float(match.group(2))
        stated = data.get("perf_index")
        if not isinstance(stated, (int, float)):
            continue
        decimals = len(match.group(1).split(".")[1])
        frnum_counts[1] += 1
        want = float(stated)
        if abs(want - quoted) > 0.5 * (10.0 ** -decimals) + 1e-12:
            frnum_counts[2] += 1
            add(rep, "gates", "WARN", "A132-failure-reason-number",
                "%s gate.json quotes perf_index=%s in its failure_reasons but "
                "records perf_index %r; the sentence is what every post-mortem "
                "repeats, and the file's own number contradicts it"
                % (name, match.group(1), want), artifact)
            continue
        bar = data.get("min_perf_index")
        if not isinstance(bar, (int, float)):
            continue
        frnum_counts[1] += 1
        if abs(float(bar) - threshold) > 1e-12 * max(1.0, abs(float(bar))):
            frnum_counts[2] += 1
            add(rep, "gates", "WARN", "A132-failure-reason-number",
                "%s gate.json quotes the bar as %s in its failure_reasons but "
                "records min_perf_index %r; the refusal is explained against a "
                "threshold the file does not apply" % (name, match.group(2), bar),
                artifact)


def check_sample_pairing(rep, paths, pairing_counts=None):
    """A133: a cell's latency sample and throughput sample must be one run.

    A ``comparison.json`` cell keeps two vectors taken in the same rounds: the
    token rates (``primary_tok_s_values``) and the latencies (``ttft_values``),
    and every scalar the gate divides is condensed from one of them -- the
    medians A128/A129 check, the CVs A66 checks.  A66 ties ``samples`` to the
    *primary* vector only, so nothing ties the two vectors to each other: a cell
    that kept eight throughput samples and three latency samples states a
    ``ttft_p50_ms``/``ttft_cv`` condensed from a shorter, different run than the
    throughput it is pooled with for ``perf_index``.  Both numbers look
    self-consistent in isolation; the pool they form is not a measurement.

    The arm requires ``len(ttft_values) == len(primary_tok_s_values)`` and
    ``samples == len(ttft_values)`` whenever the cell carries a sample count
    beside both vectors.  A cell missing either vector or the count makes no
    claim.

    ``pairing_counts`` is [cells read, counts compared, contradicted].
    """
    pairing_counts = pairing_counts if pairing_counts is not None else []
    pairing_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in sorted(metrics):
            cell = metrics[case]
            if not isinstance(cell, dict):
                continue
            for arm in ("baseline", "candidate"):
                side = cell.get(arm)
                if not isinstance(side, dict):
                    continue
                rates = side.get("primary_tok_s_values")
                latencies = side.get("ttft_values")
                if not isinstance(rates, list) or not isinstance(latencies, list):
                    continue
                pairing_counts[0] += 1
                problems_here = []
                if len(rates) != len(latencies):
                    problems_here.append("keeps %d token-rate sample(s) but %d "
                                         "latency sample(s)"
                                         % (len(rates), len(latencies)))
                count = side.get("samples")
                if isinstance(count, int) and count != len(latencies):
                    problems_here.append("states samples=%d but keeps %d latency "
                                         "sample(s)" % (count, len(latencies)))
                pairing_counts[1] += 1
                if problems_here:
                    pairing_counts[2] += 1
                    problems.append("%s/%s %s" % (case, arm, "; ".join(problems_here)))
        if problems:
            add(rep, "gates", "WARN", "A133-sample-pairing",
                "%s comparison.json: %s -- the two vectors of a cell are one run, "
                "so a shorter latency sample condenses a different run than the "
                "throughput it is pooled with" % (name, "; ".join(problems)), artifact)


def check_cell_ratio(rep, paths, cellratio_counts=None):
    """A134: a cell's stored ratio must be the ratio of the arms beside it.

    ``comparison.json`` stores each case's ratio twice: once as ``ratio_tok_s``
    (``ratio_ttft_base_over_candidate`` for the prefill case) and once implicitly
    as the two scalars -- ``baseline``/``candidate`` -- that ratio was formed
    from.  The stored ratio is the only part the index uses: A65 divides those
    three numbers into ``perf_index`` and the round rows, and A128/A129 keep each
    scalar honest against its own sample.  Nothing joins the two: a cell whose
    ``ratio_tok_s`` was edited (or copied with the arms from another case) gives
    A65 a self-consistent product of the wrong ratios -- the index, the round
    rows and the decision all agree with a ratio neither arm supports, and every
    arm stays green.

    The arm re-divides the two scalars in ``run_gate.case_ratio``'s direction
    (decode: candidate/base; prefill: base/candidate of the latency) and compares
    the result with the ratio stored in the same cell.  A cell missing a ratio
    key or a usable scalar makes no claim.

    ``cellratio_counts`` is [cells read, ratios compared, contradicted].
    """
    cellratio_counts = cellratio_counts if cellratio_counts is not None else []
    cellratio_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in sorted(metrics):
            cell = metrics[case]
            if not isinstance(cell, dict):
                continue
            if case == "prefill_512":
                key = "ratio_ttft_base_over_candidate"
                field = "ttft_p50_ms"
                base_first = True
            else:
                key = "ratio_tok_s"
                field = "primary_tok_s"
                base_first = False
            stated = cell.get(key)
            if not isinstance(stated, (int, float)):
                continue
            base = cell.get("baseline")
            cand = cell.get("candidate")
            if not isinstance(base, dict) or not isinstance(cand, dict):
                continue
            low = base.get(field)
            high = cand.get(field)
            if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
                continue
            low = float(low)
            high = float(high)
            if low <= 0 or high <= 0:
                continue
            cellratio_counts[0] += 1
            want = low / high if base_first else high / low
            cellratio_counts[1] += 1
            if abs(float(stated) - want) > 1e-12 * max(1.0, abs(want)):
                cellratio_counts[2] += 1
                problems.append("%s %s=%.12f but its own arms give %.12f "
                                "(%s=%.6f, %s=%.6f)"
                                % (case, key, float(stated), want,
                                   "baseline " + field, low,
                                   "candidate " + field, high))
        if problems:
            add(rep, "gates", "WARN", "A134-cell-ratio",
                "%s comparison.json: %s -- the index is divided from these ratios, "
                "so a ratio neither arm supports makes the whole verdict "
                "self-consistent and wrong" % (name, "; ".join(problems)), artifact)


def check_gate_config_frozen(rep, paths, gatecfg_counts=None):
    """A135: the config a gate artifact records must be the one the script enforces.

    Every gate writes the acceptance function it was judged by into its own
    ``comparison.json`` ``config`` -- the per-case floors, the perf-index bar, the
    CV ceiling, the sentinel limits, the burn-in and cooldown.  A71 compares the
    same fields on the *ledger* copy of a run, and A64 compares the source with
    the standard document; the artifact copy, which is the file a reader opens
    next to the numbers it explains, was read by nothing.  A gate artifact whose
    floors were looser than ``run_gate.py`` now holds would show a pass the script
    would not grant, and every other arm would agree with it, because the
    artifact is internally consistent and the index is divided from the ratios it
    stores.  The bar is something the archive asserts about its own evidence, so
    the artifact that carries the measurements has to carry the bar it met.

    The arm reads ``run_gate.py``'s source rather than importing it (the gate
    pulls in torch), asks every ``comparison.json`` that records a ``config``
    whether each value is the one the source states, and skips a key the artifact
    omits or a pattern the source no longer matches.  Advisory: the artifacts are
    immutable history, so drift is reported, never rewritten.

    ``gatecfg_counts`` is [artifacts with a config, values compared, drift].
    """
    gatecfg_counts = gatecfg_counts if gatecfg_counts is not None else []
    gatecfg_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    code = os.path.join(repo, "scripts", "run_gate.py")
    if not os.path.isdir(gates) or not os.path.isfile(code):
        return
    try:
        with open(code, encoding="utf-8") as f:
            src = f.read()
    except OSError:
        return
    want = _a71_source_conditions(src)
    if not want:
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        config = data.get("config") if isinstance(data, dict) else None
        if not isinstance(config, dict):
            continue
        gatecfg_counts[0] += 1
        problems = []
        for keys, _pattern, kind in A71_CONDITIONS:
            node, missing = config, False
            for key in keys:
                if not isinstance(node, dict) or key not in node:
                    missing = True
                    break
                node = node[key]
            if missing:
                continue
            target = want.get(".".join(keys))
            if target is None:
                continue
            gatecfg_counts[1] += 1
            if not _a71_same(node, target, kind):
                problems.append("%s: artifact=%r run_gate=%r"
                                % (".".join(keys), node, target))
        floors = config.get("floors")
        if isinstance(floors, dict):
            for case in A71_FLOOR_CASES:
                if case not in floors:
                    continue
                target = want.get("floors." + case)
                if target is None:
                    continue
                gatecfg_counts[1] += 1
                if not _a71_same(floors[case], target, "float"):
                    problems.append("floors.%s: artifact=%r run_gate=%r"
                                    % (case, floors[case], target))
        if not problems:
            continue
        gatecfg_counts[2] += len(problems)
        add(rep, "gates", "WARN", "A135-gate-config-frozen",
            "%s comparison.json records an acceptance function the gate script "
            "does not state: %s; the verdict beside it was produced under the "
            "recorded bar, so a reader comparing the artifact with the current "
            "gate is comparing two different tests -- the artifact is immutable, "
            "so the drift stays advisory" % (name, "; ".join(problems)), artifact)


def check_first_mismatch(rep, paths, fmis_counts=None):
    """A136: the first mismatch a case records must be where its tokens differ.

    ``accuracy.json`` writes, per case, the expected and actual token ids and a
    ``first_mismatch`` index -- the position a reader trusts to see how wrong a
    near miss was, and the field that tells a truncated answer from a divergent
    one.  A67 recounts ``exact``/``total``/``passed`` and the per-case flags, A68
    the ground truth and A131 the token agreement; the index itself was read by
    nothing.  A case that says ``first_mismatch: 3`` over tokens that diverge at
    0 would send a reader to the wrong token while every count around it stayed
    right, and the accuracy verdict would rest on a diagnosis no arm checked.

    The arm recomputes the index from the two token vectors: the smallest ``i``
    with ``expected[i] != actual[i]``, or the first position past the shorter
    vector when one is a prefix of the other, or ``null`` when they agree.  A
    case whose vectors are not lists, or which records no ``first_mismatch``, is
    skipped rather than accused.  Advisory: the artifacts are immutable history.

    ``fmis_counts`` is [cases read, indices compared, contradicted].
    """
    fmis_counts = fmis_counts if fmis_counts is not None else []
    fmis_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "accuracy.json")
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        cases = data.get("cases") if isinstance(data, dict) else None
        if not isinstance(cases, list):
            continue
        problems = []
        for case in cases:
            if not isinstance(case, dict):
                continue
            exp, act = case.get("expected_token_ids"), case.get("actual_token_ids")
            if not isinstance(exp, list) or not isinstance(act, list):
                continue
            if "first_mismatch" not in case:
                continue
            fmis_counts[0] += 1
            want = None
            for i in range(min(len(exp), len(act))):
                if exp[i] != act[i]:
                    want = i
                    break
            if want is None and len(exp) != len(act):
                want = min(len(exp), len(act))
            stated = case.get("first_mismatch")
            fmis_counts[1] += 1
            if stated != want:
                problems.append("%s: records %r, the tokens diverge at %r"
                                % (case.get("id"), stated, want))
        if not problems:
            continue
        fmis_counts[2] += len(problems)
        add(rep, "gates", "WARN", "A136-first-mismatch",
            "%s accuracy.json names a first mismatch the tokens do not show: %s; "
            "the index is how a near miss is diagnosed -- truncation versus "
            "divergence -- so a wrong one misreports the answer beside a correct "
            "exact/total -- the artifact is immutable, so the drift stays "
            "advisory" % (name, "; ".join(problems[:4])
                          + ("; +%d more" % (len(problems) - 4)
                             if len(problems) > 4 else "")), artifact)


def check_accuracy_branch(rep, paths, accprov_counts=None):
    """A137: the branch an accuracy artifact ran on must be its row's branch.

    ``accuracy.json`` records ``git_branch`` -- the branch the twelve answers were
    produced on -- and ``record_ledger.py`` records the branch the cycle was built
    on in the row beside it.  A67 already pairs the two files on the accuracy
    digest, including ``git_commit``, but neither of them read ``git_branch``: an
    accuracy run taken on another cycle's branch (a stale checkout, a reused
    terminal) would still certify this cycle's 12/12 while the row and the
    artifact quietly name different branches, and every count in both files would
    agree.  The branch is the artifact's own claim about where the measurement
    happened, so it is the kind of value this lane re-reads.

    The arm pairs each gate directory's ``accuracy.json`` with the row of the same
    run id and compares ``git_branch`` with ``branch``.  A row that records no
    branch, or an artifact without a string branch, is skipped.  Advisory: both
    files are immutable history, so a drift is reported, never rewritten.

    ``accprov_counts`` is [artifacts paired, branches compared, contradicted].
    """
    accprov_counts = accprov_counts if accprov_counts is not None else []
    accprov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "accuracy.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(artifact) or not os.path.isfile(row_path):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        branch, said = row.get("branch"), data.get("git_branch")
        if not isinstance(branch, str) or not isinstance(said, str):
            continue
        accprov_counts[0] += 1
        accprov_counts[1] += 1
        if said == branch:
            continue
        accprov_counts[2] += 1
        add(rep, "gates", "WARN", "A137-accuracy-provenance",
            "%s accuracy.json says it ran on branch %r but its row names %r; the "
            "artifact's 12/12 is a claim about where the code was measured, and "
            "the two files never met on it -- the artifact is immutable, so the "
            "drift stays advisory" % (name, said, branch), artifact)


A138_ACC_FIELDS = ("mode", "exact", "total", "token_agreement",
                   "invalid_token_ids", "passed", "git_commit", "git_branch",
                   "model_sha256", "golden_sha256")


def check_embedded_accuracy(rep, paths, embacc_counts=None):
    """A138: the accuracy report a gate embeds must be its sibling artifact.

    A gate run copies the whole accuracy report into ``comparison.json``'s
    ``accuracy`` block and also writes it as ``accuracy.json`` beside the
    artifact.  A67 binds the counts to the ledger row, A68 the expected tokens to
    the golden cases, A131 the token agreement and A136 the first mismatch -- all
    of them read the standalone file, and the embedded copy, which is what a
    reader of the gate result actually sees, was read by nothing.  Two reports of
    the same certification could then disagree inside one gate directory: the
    artifact a release cites would carry one twelve-answer run while the file
    beside it carried another, and every other arm would pass, because each file
    is individually coherent.

    The arm compares the certification-bearing fields of the embedded block with
    the sibling ``accuracy.json`` -- mode, exact, total, token_agreement,
    invalid_token_ids, passed, git_commit, git_branch, model_sha256 and
    golden_sha256 -- plus each case's ``exact`` flag and ``first_mismatch`` index
    for the case ids both copies carry.  A gate that embeds no accuracy block, or
    has no sibling file, is skipped.  Advisory: artifacts are immutable history.

    ``embacc_counts`` is [gate artifacts with an embedded report, values
    compared, contradicted].
    """
    embacc_counts = embacc_counts if embacc_counts is not None else []
    embacc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, "comparison.json")
        sibling = os.path.join(gates, name, "accuracy.json")
        if not os.path.isfile(artifact) or not os.path.isfile(sibling):
            continue
        try:
            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
            with open(sibling, encoding="utf-8") as f:
                alone = json.load(f)
        except (OSError, ValueError):
            continue
        embedded = data.get("accuracy") if isinstance(data, dict) else None
        if not isinstance(embedded, dict) or not isinstance(alone, dict):
            continue
        embacc_counts[0] += 1
        problems = []
        for key in A138_ACC_FIELDS:
            if key not in embedded or key not in alone:
                continue
            embacc_counts[1] += 1
            if embedded[key] != alone[key]:
                problems.append("%s: embedded %r != accuracy.json %r"
                                % (key, embedded[key], alone[key]))
        by_id = {}
        for case in alone.get("cases") or []:
            if isinstance(case, dict) and "id" in case:
                by_id[case["id"]] = case
        for case in embedded.get("cases") or []:
            if not isinstance(case, dict) or case.get("id") not in by_id:
                continue
            other = by_id[case["id"]]
            for key in ("exact", "first_mismatch"):
                if key not in case or key not in other:
                    continue
                embacc_counts[1] += 1
                if case[key] != other[key]:
                    problems.append("%s %s: embedded %r != accuracy.json %r"
                                    % (case.get("id"), key, case[key], other[key]))
        if not problems:
            continue
        embacc_counts[2] += len(problems)
        add(rep, "gates", "WARN", "A138-embedded-accuracy",
            "%s comparison.json embeds an accuracy report its sibling does not "
            "hold: %s; the release cites the artifact, so two runs inside one "
            "gate directory leave the certification it rests on ambiguous -- the "
            "artifact is immutable, so the drift stays advisory"
            % (name, "; ".join(problems[:4])
               + ("; +%d more" % (len(problems) - 4) if len(problems) > 4 else "")),
            artifact)


def check_accuracy_case_coverage(rep, paths, acccov_counts=None):
    """A139: a 12/12 verdict must have measured all twelve golden cases.

    A68 reads ``accuracy.json``'s per-case rows and asks each one whether its
    prompt and expected ids are the golden's -- but it looks cases up *from the
    artifact*, so a case the artifact simply omits is never asked about: the
    golden defines twelve questions and an eleven-row report would be checked
    eleven times and pass.  A67 recounts ``total`` from the rows it is given, so
    a report that dropped a case would also record ``total=11``, ``exact=11``
    and still be internally consistent, while the row it feeds claims 12/12.

    The arm compares the case ids the artifact reports with the ids the
    committed golden defines, as sets: a missing id, an id the golden does not
    define, or a duplicate id is a drift.  A file with no ``cases`` list, a
    golden that will not parse, or a case without a string id is skipped rather
    than guessed.  Advisory: artifacts are immutable history.

    ``acccov_counts`` is [accuracy files read, reports compared, drifted].
    """
    acccov_counts = acccov_counts if acccov_counts is not None else []
    acccov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    found = _a68_golden(repo)
    if found is None:
        return
    want = []
    for case in found[1].get("accuracy_cases") or []:
        if isinstance(case, dict) and isinstance(case.get("id"), str):
            want.append(case["id"])
    if not want:
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "accuracy.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        rows = data.get("cases")
        if not isinstance(rows, list):
            continue
        acccov_counts[0] += 1
        got = []
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                got.append(row["id"])
        if not got:
            continue
        acccov_counts[1] += 1
        missing = [cid for cid in want if cid not in got]
        extra = [cid for cid in got if cid not in want]
        dupes = sorted({cid for cid in got if got.count(cid) > 1})
        problems = []
        if missing:
            problems.append("%d golden case(s) never measured: %s"
                            % (len(missing), ", ".join(missing[:4])
                               + (", ..." if len(missing) > 4 else "")))
        if extra:
            problems.append("%d case(s) the golden does not define: %s"
                            % (len(extra), ", ".join(extra[:4])
                               + (", ..." if len(extra) > 4 else "")))
        if dupes:
            problems.append("case(s) reported twice: %s" % ", ".join(dupes[:4]))
        if not problems:
            continue
        acccov_counts[2] += 1
        add(rep, "gates", "WARN", "A139-accuracy-case-coverage",
            "%s/accuracy.json reports %d case(s) where benchmarks/golden/golden.json "
            "defines %d: %s; the 12/12 verdict is recounted from the rows the file "
            "itself carries, so a report that dropped a question can still certify "
            "the gate -- the artifact is immutable, so the drift stays advisory"
            % (name, len(got), len(want), "; ".join(problems)),
            path, loc(path, '"cases"'))


def check_perf_case_coverage(rep, paths, perfcov_counts=None):
    """A140: a gate comparison must carry all three frozen cases.

    ``perf_index`` is the cube root of a product over exactly three cases --
    ``decode_b1``, ``decode_b8`` and ``prefill_512``.  A81 does ask whether each
    stored round carries "the cases the row declares", but it takes that list
    from ``config.cases`` and falls back to the pooled ``metrics`` keys, so a
    comparison that dropped ``prefill_512`` from *both* would be judged against
    the two cases it kept and pass.  A11's replay and A65's per-round division
    both skip a case they cannot find, so they go quiet in exactly the same way.
    Nothing in the archive compares the case set with the three names the
    ``perf_index`` formula is defined over, so an artifact could report an index
    computed over whichever subset happened to look best while every arm read
    the artifact's own reduced declaration.

    The arm asks each ``comparison.json`` to carry exactly the three frozen case
    names in ``metrics`` and, when it records one, in ``config.cases``.  A
    missing name, an extra name, or the two lists disagreeing is a drift.  A
    file with no ``metrics`` object is skipped rather than accused.

    ``perfcov_counts`` is [comparisons read, case lists compared, drifted].
    """
    perfcov_counts = perfcov_counts if perfcov_counts is not None else []
    perfcov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    want = set(A11_CASES)
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        metrics = data.get("metrics")
        if not isinstance(metrics, dict):
            continue
        perfcov_counts[0] += 1
        problems = []
        got = set(str(k) for k in metrics)
        perfcov_counts[1] += 1
        if got != want:
            problems.append("metrics carry %s" % _a140_case_diff(got, want))
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        declared = config.get("cases")
        if isinstance(declared, list):
            perfcov_counts[1] += 1
            said = set(str(c) for c in declared)
            if said != want:
                problems.append("config.cases name %s"
                                % _a140_case_diff(said, want))
            elif got != said:
                problems.append("config.cases and metrics disagree")
        if not problems:
            continue
        perfcov_counts[2] += 1
        add(rep, "gates", "WARN", "A140-perf-case-coverage",
            "%s/comparison.json: %s; perf_index is the cube root over exactly "
            "decode_b1, decode_b8 and prefill_512, and A81/A11/A65 all take the "
            "case list from the artifact itself, so a comparison missing a case is "
            "judged against the subset it kept -- the artifact is immutable, so the "
            "drift stays advisory" % (name, "; ".join(problems)),
            path, loc(path, '"metrics"'))


def _a140_case_diff(got, want):
    """A one-line account of how a case set differs from the frozen three."""
    missing = sorted(want - got)
    extra = sorted(got - want)
    parts = []
    if missing:
        parts.append("no " + ", ".join(missing))
    if extra:
        parts.append("extra " + ", ".join(extra))
    if not parts:
        return "the frozen three" if got == want else "a different set"
    return "; ".join(parts)


def check_gate_golden_pointer(rep, paths, goldptr_counts=None):
    """A141: the golden a gate says it read must be the frozen one.

    ``comparison.json``'s ``config.golden`` is the artifact's own statement of
    which ground truth the run certified against.  A68 hashes
    ``benchmarks/golden/golden.json`` and asks each ``accuracy.json`` whether its
    digest is that file's -- but it tests the *digest*, never the pointer, so an
    artifact can record ``config.golden: "../../elsewhere/golden.json"`` while
    its accuracy block carries the frozen file's digest, and every arm stays
    green.  The pointer is the one field a reader would follow to re-run the
    certification, so it is worth binding to the file the archive freezes.

    The arm resolves ``config.golden`` the way the writer did -- an absolute path
    stays, a relative one resolves against the repository root, the directory the
    gate was launched from -- and compares it with that root's
    ``benchmarks/golden/golden.json``.  An artifact that records no pointer, or
    whose golden is missing from the tree, is skipped rather than accused.

    ``goldptr_counts`` is [comparisons read, pointers compared, drifted].
    """
    goldptr_counts = goldptr_counts if goldptr_counts is not None else []
    goldptr_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    frozen = os.path.normpath(os.path.join(repo, A68_GOLDEN))
    if not os.path.isdir(gates) or not os.path.isfile(frozen):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        goldptr_counts[0] += 1
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        said = config.get("golden")
        if not isinstance(said, str) or not said.strip():
            continue
        goldptr_counts[1] += 1
        resolved = _a75_path(said, repo)
        if resolved == frozen:
            continue
        goldptr_counts[2] += 1
        add(rep, "gates", "WARN", "A141-gate-golden-pointer",
            "%s/comparison.json records config.golden=%r, which resolves to %r, not "
            "the frozen %r; A68 tests the digest the accuracy block carries, not this "
            "pointer, so a gate can name a ground truth the repository does not "
            "freeze while its certification still hashes the frozen file -- the "
            "artifact is immutable, so the drift stays advisory"
            % (name, said, resolved, frozen),
            path, loc(path, '"golden"'))


def check_row_case_coverage(rep, paths, rowcov_counts=None):
    """A142: a row's metrics must carry the three cases its index divides.

    The ledger row restates the gate's case blocks under ``metrics``, and every
    reader of those blocks -- A11's replay, A65's round division, A66's
    dispersion, A128's median, A129's latency -- looks cases up *by name* and
    skips the ones it cannot find.  A81's completeness test asks a round for
    "the cases the row declares", taking that list from ``config.cases`` with the
    pooled ``metrics`` keys as its fallback, so a row that lost a case in both
    places is judged against the two it kept, while the ``perf_index`` it reports
    is the cube root over three.  Nothing compares the row's case set with the
    three names the index is defined over.

    The arm asks every row that stores a non-empty ``metrics`` block to carry
    exactly ``decode_b1``, ``decode_b8`` and ``prefill_512`` there and, when the
    row records one, in ``config.cases``.  A row whose ``metrics`` is an empty
    object is the pre-rounds admitted shape (11 of the archive's rows) and is
    skipped rather than accused, as is a row that records no metrics at all.

    ``rowcov_counts`` is [rows with a metrics block, case lists compared,
    drifted].
    """
    rowcov_counts = rowcov_counts if rowcov_counts is not None else []
    rowcov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    ledger = root
    if not os.path.isdir(ledger):
        return
    want = set(A11_CASES)
    for name in sorted(os.listdir(ledger)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(ledger, name)
        try:
            with open(path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        metrics = row.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            continue
        rowcov_counts[0] += 1
        got = set(str(k) for k in metrics)
        problems = []
        rowcov_counts[1] += 1
        if got != want:
            problems.append("metrics carry %s" % _a140_case_diff(got, want))
        config = row.get("config") if isinstance(row.get("config"), dict) else {}
        declared = config.get("cases")
        if isinstance(declared, list):
            rowcov_counts[1] += 1
            said = set(str(c) for c in declared)
            if said != want:
                problems.append("config.cases name %s"
                                % _a140_case_diff(said, want))
        if not problems:
            continue
        rowcov_counts[2] += 1
        add(rep, row.get("run_id") or name, "WARN", "A142-row-case-coverage",
            "%s: %s; the row's perf_index is the cube root over exactly decode_b1, "
            "decode_b8 and prefill_512, and A11/A65/A66/A81 all read the case set the "
            "row itself declares, so a row missing a case is judged against the subset "
            "it kept -- the row is immutable, so the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"metrics"'))


def check_version_case_coverage(rep, paths, csvcov_counts=None):
    """A143: a bundle's metrics.csv must carry every case the release divides.

    ``versions/vNNN/metrics.csv`` is the frozen account of a version's three
    cases, and both arms that read it walk the rows *the file prints*: A43 binds
    each row's label, unit and direction, A13 binds each row's numbers against
    the manifest.  Neither asks that the three cases be there at all, so a bundle
    whose csv had lost ``prefill_512`` would be checked on the two rows it kept
    while its manifest and its ``perf_index`` still multiplied three -- the
    release's headline number would rest on a file that no longer shows one of
    its limbs.

    The arm requires each bundle's ``metrics.csv`` to print at least one row for
    ``decode_b1``, ``decode_b8`` and ``prefill_512`` (duplicate rows are allowed:
    the writer emits two ``decode_b8`` lines when pooled and single-request
    measurements both exist).  A bundle with no csv is left to the arms that
    already refuse a missing file.

    ``csvcov_counts`` is [bundles read, case sets compared, drifted].
    """
    csvcov_counts = csvcov_counts if csvcov_counts is not None else []
    csvcov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    versions = os.path.join(repo, "benchmarks", "results", "versions")
    if not os.path.isdir(versions):
        return
    want = set(A11_CASES)
    for name in sorted(os.listdir(versions)):
        path = os.path.join(versions, name, "metrics.csv")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
        except (OSError, ValueError, csv.Error):
            continue
        csvcov_counts[0] += 1
        got = set(str(r.get("case")) for r in rows if isinstance(r, dict))
        csvcov_counts[1] += 1
        if got == want:
            continue
        csvcov_counts[2] += 1
        add(rep, name, "WARN", "A143-version-case-coverage",
            "%s/metrics.csv prints %s; the bundle's manifest and the release's "
            "perf_index both multiply decode_b1, decode_b8 and prefill_512, and A43 "
            "and A13 judge only the rows the file prints, so a bundle missing a case "
            "is certified on the subset it kept -- the bundle is frozen, so the drift "
            "stays advisory" % (name, _a140_case_diff(got, want)),
            path, loc(path, '"case"'))


def check_bundle_case_coverage(rep, paths, mancov_counts=None):
    """A144: a bundle's manifest must carry the three cases its index divides.

    The manifest's ``cases`` block is what A13 binds against the payload and what
    the bundle's ratios are recomputed from, but each of those arms walks the
    cases the block happens to hold -- none of them asks whether the block holds
    all three.  A bundle whose manifest had lost ``prefill_512`` would report a
    ``perf_index`` that multiplied three limbs while the manifest beside it
    showed two, and the csv's own rows (A143) would not be compared with the
    manifest at all.

    The arm requires every ``versions/vNNN/manifest.json`` to carry exactly
    ``decode_b1``, ``decode_b8`` and ``prefill_512`` in ``cases``, and to agree
    with the case rows its sibling ``metrics.csv`` prints.  A bundle with no
    manifest, or a manifest whose ``cases`` is not an object, is left to the arms
    that already refuse it.

    ``mancov_counts`` is [bundles read, case sets compared, drifted].
    """
    mancov_counts = mancov_counts if mancov_counts is not None else []
    mancov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    versions = os.path.join(repo, "benchmarks", "results", "versions")
    if not os.path.isdir(versions):
        return
    want = set(A11_CASES)
    for name in sorted(os.listdir(versions)):
        path = os.path.join(versions, name, "manifest.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        cases = data.get("cases") if isinstance(data, dict) else None
        if not isinstance(cases, dict) or not cases:
            continue
        mancov_counts[0] += 1
        problems = []
        got = set(str(k) for k in cases)
        mancov_counts[1] += 1
        if got != want:
            problems.append("manifest cases carry %s" % _a140_case_diff(got, want))
        csv_path = os.path.join(versions, name, "metrics.csv")
        if os.path.isfile(csv_path):
            try:
                with open(csv_path, encoding="utf-8", newline="") as f:
                    rows = list(csv.DictReader(f))
            except (OSError, ValueError, csv.Error):
                rows = []
            printed = set(str(r.get("case")) for r in rows if isinstance(r, dict))
            mancov_counts[1] += 1
            if printed and printed != got:
                problems.append("metrics.csv prints %s"
                                % _a140_case_diff(printed, got))
        if not problems:
            continue
        mancov_counts[2] += 1
        add(rep, name, "WARN", "A144-bundle-case-coverage",
            "%s/manifest.json: %s; the bundle's perf_index is the cube root over "
            "three cases and A13/A43 read only the cases the bundle happens to "
            "hold, so a manifest missing a case is certified on the subset it kept "
            "-- the bundle is frozen, so the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"cases"'))


def check_raw_case_coverage(rep, paths, rawcov_counts=None):
    """A145: a raw.json side must still carry the three cases the gate divided.

    ``raw.json`` keeps the unfiltered per-case samples a gate's pooled numbers
    were drawn from, and every reader of it looks cases up *by name*: the
    round-trace arm follows a single comparison field into the block it names and
    stops when the lookup misses, A66 reads the dispersion of whatever samples it
    finds, A128/A129 take their medians from the sample lists.  A81's
    completeness test reads the ledger row's stored rounds instead, so nothing
    asks the raw store itself whether a side still holds ``decode_b1``,
    ``decode_b8`` and ``prefill_512``.  A side that lost a case would leave every
    pooled number in the gate's comparison resting on samples no arm can trace
    back, while the row's ``perf_index`` still multiplies three limbs.

    The arm asks every ``gates/<id>/raw.json`` to carry both the ``baseline`` and
    the ``candidate`` block, and each block it does carry to hold exactly the
    three frozen cases, each with at least one stored sample.  A ``raw.json``
    that is not an object is left to the arms that refuse an unreadable artifact.

    ``rawcov_counts`` is [sides read, case lists compared, drifted].
    """
    rawcov_counts = rawcov_counts if rawcov_counts is not None else []
    rawcov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    want = set(A11_CASES)
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "raw.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        problems = []
        for side in ("baseline", "candidate"):
            block = data.get(side)
            if not isinstance(block, dict) or not block:
                problems.append("the %s block is absent" % side)
                continue
            rawcov_counts[0] += 1
            got = set(str(k) for k in block)
            rawcov_counts[1] += 1
            if got != want:
                problems.append("%s carries %s"
                                % (side, _a140_case_diff(got, want)))
                continue
            empty = [c for c in A11_CASES
                     if not isinstance(block.get(c), list) or not block.get(c)]
            rawcov_counts[1] += 1
            if empty:
                problems.append("%s stores no sample for %s" % (side, empty))
        if not problems:
            continue
        rawcov_counts[2] += 1
        add(rep, name, "WARN", "A145-raw-case-coverage",
            "%s/raw.json: %s; the gate's pooled numbers are drawn from these "
            "samples and A66/A128/A129 all read the cases the block happens to "
            "hold, so a side missing a case leaves the comparison resting on "
            "samples no arm reads -- the artifact is immutable, so the drift "
            "stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"baseline"'))


A146_SAMPLE_FIELDS = (
    "wall_s", "out_tokens", "out_tok_s", "decode_tok_s", "ttft_p50_ms",
    "ttft_p99_ms", "itl_p50_ms", "itl_p99_ms", "tpot_p50_ms", "e2e_p50_ms",
    "cpu_util", "peak_rss_mb",
)
A146_PREFILL_NULLS = frozenset(
    ("decode_tok_s", "itl_p50_ms", "itl_p99_ms", "tpot_p50_ms"))


def check_raw_sample_shape(rep, paths, rawshape_counts=None):
    """A146: a stored sample must state the measurement shape its case has.

    A sample carries twelve measurements, and the arms that read them look each
    one up on its own: A66 takes the dispersion of the fields it names, A128 and
    A129 take medians of ``ttft_p50_ms`` and the throughput pair, and the
    dashboard's resource tiles read ``cpu_util`` and ``peak_rss_mb``.  None of
    them asks whether a sample states all twelve, so a sample written without
    ``cpu_util`` would leave a resource tile averaged over the samples that kept
    it, and a decode sample whose ``itl_p50_ms`` came back ``null`` would be
    dropped from a latency median without the drop being recorded anywhere.

    The shape is not uniform, and the archive shows exactly one form per case:
    a single-request decode sample measures every field, while a ``prefill_512``
    sample cannot measure inter-token latency and stores ``decode_tok_s``,
    ``itl_p50_ms``, ``itl_p99_ms`` and ``tpot_p50_ms`` as ``null`` (3120 stored
    samples over 130 raw sides, no exception).  The arm asks every sample of a
    frozen case to state exactly the twelve fields, to leave ``null`` exactly the
    four a prefill sample cannot measure, and to hold a finite number in every
    other field.  A sample under a case name outside the frozen three is left to
    A145, which already reports the case set.

    ``rawshape_counts`` is [samples read, samples compared, drifted].
    """
    rawshape_counts = rawshape_counts if rawshape_counts is not None else []
    rawshape_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    want = set(A146_SAMPLE_FIELDS)
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "raw.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        problems = []
        for side in ("baseline", "candidate"):
            block = data.get(side)
            if not isinstance(block, dict):
                continue
            for case in A11_CASES:
                samples = block.get(case)
                if not isinstance(samples, list):
                    continue
                expected_nulls = (A146_PREFILL_NULLS
                                  if case == A82_PREFILL_PROMPT_NAME
                                  else frozenset())
                for index, sample in enumerate(samples):
                    if not isinstance(sample, dict):
                        rawshape_counts[0] += 1
                        rawshape_counts[1] += 1
                        rawshape_counts[2] += 1
                        problems.append("%s.%s sample %d is not an object"
                                        % (side, case, index))
                        continue
                    rawshape_counts[0] += 1
                    rawshape_counts[1] += 1
                    stated = set(str(k) for k in sample)
                    if stated != want:
                        rawshape_counts[2] += 1
                        problems.append("%s.%s sample %d states %s"
                                        % (side, case, index,
                                           _a140_case_diff(stated, want)))
                        continue
                    nulls = frozenset(k for k, v in sample.items()
                                      if v is None)
                    if nulls != expected_nulls:
                        rawshape_counts[2] += 1
                        problems.append("%s.%s sample %d leaves %s null"
                                        % (side, case, index,
                                           sorted(nulls ^ expected_nulls)))
                        continue
                    unreadable = sorted(
                        k for k, v in sample.items()
                        if v is not None
                        and (isinstance(v, bool)
                             or not isinstance(v, (int, float))
                             or not math.isfinite(float(v))))
                    if unreadable:
                        rawshape_counts[2] += 1
                        problems.append("%s.%s sample %d states no finite number "
                                        "for %s"
                                        % (side, case, index, unreadable))
        if not problems:
            continue
        add(rep, name, "WARN", "A146-raw-sample-shape",
            "%s/raw.json: %s; every pooled number and every resource tile in the "
            "gate is a function of these samples, and each arm reads only the "
            "field it names, so a sample that drops a field or a measurement "
            "leaves that statistic computed over the samples that kept it -- the "
            "artifact is immutable, so the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"baseline"'))


def check_accuracy_case_exact(rep, paths, accexact_counts=None):
    """A147: a case's exact flag must follow from the ids it stores.

    ``accuracy.json`` records, for every case, the expected and the actual token
    ids and a one-bit verdict.  The arms that read the bit are A67, which counts
    the cases it finds flagged ``exact`` into the report's ``exact`` total, and
    the release gate, which refuses a row whose ``exact`` falls short of
    ``total``.  A131 aligns the two id lists by their common width and A136
    derives ``first_mismatch`` from them, but neither asks whether the case's own
    flag follows from the ids beside it -- a case flagged ``exact`` whose ids
    differ, or a divergent case flagged ``False`` though the ids agree, would
    leave the count that decides the release resting on a bit no arm recomputes.

    The arm asks every case entry that stores both id lists to carry a boolean
    ``exact``, and that boolean to equal the comparison of the two lists --
    element-wise and in length, which is what the flag claims.  An entry without
    both lists is left to the arms that refuse an unreadable case.

    ``accexact_counts`` is [cases with both id lists, flags compared, drifted].
    """
    accexact_counts = accexact_counts if accexact_counts is not None else []
    accexact_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "accuracy.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        cases = data.get("cases") if isinstance(data, dict) else None
        if not isinstance(cases, list):
            continue
        problems = []
        for case in cases:
            if not isinstance(case, dict):
                continue
            exp = case.get("expected_token_ids")
            act = case.get("actual_token_ids")
            if not isinstance(exp, list) or not isinstance(act, list):
                continue
            accexact_counts[0] += 1
            accexact_counts[1] += 1
            stated = case.get("exact")
            derived = exp == act
            if not isinstance(stated, bool) or stated is not derived:
                accexact_counts[2] += 1
                problems.append("%s: records exact=%r, its ids give %r"
                                % (case.get("id"), stated, derived))
        if not problems:
            continue
        add(rep, "gates", "WARN", "A147-accuracy-case-exact",
            "%s accuracy.json states a per-case verdict its own ids contradict: %s; "
            "A67 counts the flagged cases into the report's exact total and the "
            "release gate refuses a row on that total, so a flag that does not "
            "follow from the tokens decides a certification no arm recomputes -- "
            "the artifact is immutable, so the drift stays advisory"
            % (name, "; ".join(problems[:4])
               + ("; +%d more" % (len(problems) - 4) if len(problems) > 4 else "")),
            path, loc(path, '"exact"'))


A148_CASE_RATIO = {
    "decode_b1": "ratio_tok_s",
    "decode_b8": "ratio_tok_s",
    A82_PREFILL_PROMPT_NAME: "ratio_ttft_base_over_candidate",
}


def check_comparison_metric_shape(rep, paths, cmpshape_counts=None):
    """A148: a case's pooled block must state the ratio its case is judged on.

    ``comparison.json`` pools each case into one block, and every reader of that
    block takes the fields it names: A11 replays ``baseline``/``candidate`` into
    the row, A65 divides the per-case ratios into the round's ``perf_index``, and
    the release gate compares the pooled ratio against its case floor.  A block
    that stored a decode ratio under the prefill key -- or lost its ``ratio``
    key altogether -- would leave the arms reading a field that is absent, and
    each of them skips what it cannot find rather than reporting it.

    The archive states exactly one shape per case: the two decode cases pool a
    throughput ratio under ``ratio_tok_s``, while ``prefill_512`` pools a latency
    ratio under ``ratio_ttft_base_over_candidate`` (207 blocks over 69
    comparisons, no exception), and in every one of those blocks the two sides
    are objects stating the same nine measurements.  The arm asks every pooled
    frozen-case block to state exactly ``baseline``, ``candidate`` and that
    case's ratio key, the ratio to be a finite positive number, and the two sides
    to be blocks that agree on the measurements they state and each report a
    positive integer ``samples``.  A comparison whose ``metrics`` is not an
    object is left to A140, which already reports its case set.

    ``cmpshape_counts`` is [case blocks read, blocks compared, drifted].
    """
    cmpshape_counts = cmpshape_counts if cmpshape_counts is not None else []
    cmpshape_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in A11_CASES:
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            cmpshape_counts[0] += 1
            cmpshape_counts[1] += 1
            ratio = A148_CASE_RATIO[case]
            want = {"baseline", "candidate", ratio}
            stated = set(str(k) for k in block)
            if stated != want:
                cmpshape_counts[2] += 1
                problems.append("%s states %s"
                                % (case, _a140_case_diff(stated, want)))
                continue
            bad = []
            value = block.get(ratio)
            if (isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(float(value))
                    or float(value) <= 0.0):
                bad.append("%s=%r" % (ratio, value))
            sides = {}
            for side in ("baseline", "candidate"):
                stated_side = block.get(side)
                if not isinstance(stated_side, dict) or not stated_side:
                    bad.append("%s is not a block" % side)
                    continue
                sides[side] = set(str(k) for k in stated_side)
                samples = stated_side.get("samples")
                if (isinstance(samples, bool)
                        or not isinstance(samples, int) or samples <= 0):
                    bad.append("%s.samples=%r" % (side, samples))
            if len(sides) == 2 and sides["baseline"] != sides["candidate"]:
                bad.append("baseline states %s"
                           % _a140_case_diff(sides["baseline"],
                                             sides["candidate"]))
            if bad:
                cmpshape_counts[2] += 1
                problems.append("%s states %s" % (case, ", ".join(bad)))
        if not problems:
            continue
        add(rep, name, "WARN", "A148-comparison-metric-shape",
            "%s/comparison.json pools a case in a shape its own ratio cannot be "
            "read from: %s; A11/A65 and the release gate each look a field up by "
            "name and skip what is missing, so a block that moved or lost its "
            "ratio is judged on the fields it kept -- the artifact is immutable, "
            "so the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"metrics"'))


A149_SIDE_FIELDS = (
    "out_tok_s", "decode_tok_s", "primary_tok_s", "primary_tok_s_values",
    "primary_tok_s_cv", "ttft_p50_ms", "ttft_values", "ttft_cv", "samples",
)
A149_SIDE_SERIES = ("primary_tok_s_values", "ttft_values")


def check_comparison_side_shape(rep, paths, cmpside_counts=None):
    """A149: a pooled side must state the nine measurements it is pooled from.

    Each side of a pooled case block summarizes one run of that case, and the
    arms read it one field at a time: A11 replays the pooled numbers into the
    ledger row, A66 takes the dispersion from ``primary_tok_s_cv`` and
    ``ttft_cv``, A128 and A129 take their medians from ``primary_tok_s`` and
    ``ttft_p50_ms``, and the sample-count readers take ``samples``.  Every one of
    them looks its field up and moves on when it misses, so a side written
    without ``ttft_cv`` or with an empty ``ttft_values`` would leave the
    dispersion and the median computed over the sides that kept them, with the
    drop recorded nowhere.

    The shape is uniform in the archive and differs only in one place: a decode
    side measures every field, while a ``prefill_512`` side stores
    ``decode_tok_s`` as ``null`` because a prefill run has no inter-token rate
    (414 sides over 69 comparisons, no exception).  The arm asks every side of a
    frozen case to state exactly the nine fields, to leave ``null`` exactly that
    one field for ``prefill_512`` and nowhere else, to hold a finite number in
    the remaining scalar fields, to carry a non-empty list of finite numbers in
    the two series, and a positive integer ``samples``.

    ``cmpside_counts`` is [sides read, sides compared, drifted].
    """
    cmpside_counts = cmpside_counts if cmpside_counts is not None else []
    cmpside_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    want = set(A149_SIDE_FIELDS)
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        metrics = data.get("metrics") if isinstance(data, dict) else None
        if not isinstance(metrics, dict):
            continue
        problems = []
        for case in A11_CASES:
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            expected_null = (A82_PREFILL_PROMPT_NAME == case)
            for side in ("baseline", "candidate"):
                stated_side = block.get(side)
                if not isinstance(stated_side, dict):
                    continue
                cmpside_counts[0] += 1
                cmpside_counts[1] += 1
                stated = set(str(k) for k in stated_side)
                if stated != want:
                    cmpside_counts[2] += 1
                    problems.append("%s %s states %s"
                                    % (case, side,
                                       _a140_case_diff(stated, want)))
                    continue
                bad = []
                for field in A149_SIDE_FIELDS:
                    value = stated_side.get(field)
                    if field in A149_SIDE_SERIES:
                        if (not isinstance(value, list) or not value
                                or any(isinstance(v, bool)
                                       or not isinstance(v, (int, float))
                                       or not math.isfinite(float(v))
                                       for v in value)):
                            bad.append("%s is not a list of finite numbers"
                                       % field)
                        continue
                    if field == "samples":
                        if (isinstance(value, bool) or not isinstance(value, int)
                                or value <= 0):
                            bad.append("samples=%r" % (value,))
                        continue
                    if field == "decode_tok_s" and expected_null:
                        if value is not None:
                            bad.append("decode_tok_s=%r for a prefill side"
                                       % (value,))
                        continue
                    if (isinstance(value, bool)
                            or not isinstance(value, (int, float))
                            or not math.isfinite(float(value))):
                        bad.append("%s=%r" % (field, value))
                if bad:
                    cmpside_counts[2] += 1
                    problems.append("%s %s: %s" % (case, side, ", ".join(bad)))
        if not problems:
            continue
        add(rep, name, "WARN", "A149-comparison-side-shape",
            "%s/comparison.json pools a side that does not state the nine "
            "measurements it is summarized from: %s; A11/A66/A128/A129 each look "
            "their own field up and skip what is absent or unreadable, so a side "
            "missing a measurement leaves that statistic computed over the sides "
            "that kept it -- the artifact is immutable, so the drift stays "
            "advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"baseline"'))


def check_row_decision_gate(rep, paths, decgate_counts=None):
    """A150: a row's G3 bit must agree with the decision it reports.

    Every row stores ``gates.G3_performance`` -- the ledger's own statement of
    whether the performance gate was cleared -- beside the ``decision`` the
    cycle reached.  A11's replay, the publish step and the dashboard all branch
    on ``decision``; nothing re-reads the bit, so a row can carry
    ``G3_performance: true`` under a ``rejected`` decision, or an ``accepted``
    decision with the gate marked false, and every arm stays quiet.  The two
    fields are the row's account of the same event read two ways, and a reader
    who trusts the bit instead of the prose would draw the opposite conclusion.

    The arm requires ``gates.G3_performance`` to be true exactly when
    ``decision`` is ``accepted``.  A row whose bit is absent or ``null`` is the
    "not evaluated" shape and is skipped rather than accused, as is a row with
    no ``gates`` block.

    ``decgate_counts`` is [rows read, G3 bit(s) compared, drifted].
    """
    decgate_counts = decgate_counts if decgate_counts is not None else []
    decgate_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    ledger = root
    if not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(ledger)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(ledger, name)
        try:
            with open(path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        decgate_counts[0] += 1
        gates = row.get("gates")
        if not isinstance(gates, dict):
            continue
        bit = gates.get("G3_performance")
        if not isinstance(bit, bool):
            continue
        decgate_counts[1] += 1
        decision = row.get("decision")
        decided = str(decision) == "accepted"
        if bit == decided:
            continue
        decgate_counts[2] += 1
        add(rep, name, "WARN", "A150-row-decision-gate",
            "%s records decision=%r but gates.G3_performance=%r; the bit is the "
            "row's own account of the same event and no arm re-reads it, so a row "
            "whose prose and bit disagree is quoted one way by A11's replay and the "
            "dashboard and the other way by any reader who trusts the bit -- the row "
            "is append-only, so the drift stays advisory"
            % (name, decision, bit),
            path, loc(path, '"G3_performance"'))


def check_comparison_round_cases(rep, paths, cmprnd_counts=None):
    """A151: a comparison round must state the three ratios its index divides.

    ``comparison.json`` states each pass twice: as one entry of ``rounds`` with
    that pass's three case ratios and its own ``perf_index``, and again pooled in
    ``metrics``.  A65 divides a round's ratios into the round's index, and its
    docstring is explicit about the hole it leaves: "A round that lost a case, or
    a ratio that is not a usable positive number, is skipped rather than guessed".
    Nothing else walks those entries -- A80's inventory and count live in the
    ledger and read the *row's* stored rounds, not the artifact's -- so a round
    that had lost ``prefill_512`` would simply drop out of A65's arithmetic and
    the file would keep claiming a four-pass run whose every pass was checked on
    two limbs.

    The arm requires every entry of a comparison's ``rounds`` array to state a
    finite number for ``decode_b1``, ``decode_b8`` and ``prefill_512`` -- the
    three cases the round's index and the release's index are defined over.  A
    file with no ``rounds`` array, or a ``rounds`` that is not a list, is left to
    A12's required-field check.

    ``cmprnd_counts`` is [comparisons read, round entries compared, drifted].
    """
    cmprnd_counts = cmprnd_counts if cmprnd_counts is not None else []
    cmprnd_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    want = A65_CASES
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        rounds = data.get("rounds")
        if not isinstance(rounds, list):
            continue
        cmprnd_counts[0] += 1
        for ent in rounds:
            if not isinstance(ent, dict):
                continue
            cmprnd_counts[1] += 1
            lost = [case for case in want
                    if not isinstance(ent.get(case), (int, float))
                    or isinstance(ent.get(case), bool)
                    or not math.isfinite(ent.get(case))]
            if not lost:
                continue
            cmprnd_counts[2] += 1
            add(rep, name, "WARN", "A151-comparison-round-cases",
                "%s round %r states no usable %s; A65 divides a round's three case "
                "ratios into its index and skips a round that lost a case, so this "
                "pass would leave the arithmetic without a word while the file still "
                "claims the round -- the artifact is immutable, so the drift stays "
                "advisory"
                % (name, ent.get("round"), ", ".join(lost)),
                path, loc(path, '"rounds"'))


def check_comparison_round_inventory(rep, paths, cmpinv_counts=None):
    """A152: a comparison's rounds array must be the sequence its design claims.

    A80 holds two identities over a gate's passes: ``config.rounds`` must equal
    the number of stored entries, and the entries must be numbered 1..N.  It
    holds them over the *ledger row*, though, and A12 -- the only arm that reads a
    row against the artifact it cites -- reaches exactly one of the eight accepted
    rows, so for the other 68 gate dirs nobody asks the artifact itself whether
    its array is still the run's sequence: a ``comparison.json`` that had lost a
    pass would keep ``config.rounds: 4`` beside three entries, and every arm that
    reads the file (A65 dividing the ratios it finds, A66's dispersion, A128/A129
    medians) would judge it on the passes it kept.

    The arm applies A80's two identities to every ``comparison.json`` that keeps
    a ``rounds`` array: the count agrees with ``config.rounds`` when the config
    states one, and the entries are numbered 1..N without a gap or a repeat.  A
    file with no usable ``config.rounds`` is judged on the numbering alone; a
    file with no ``rounds`` array is left to A12's required-field check.

    ``cmpinv_counts`` is [comparisons read, identit(ies) compared, drifted].
    """
    cmpinv_counts = cmpinv_counts if cmpinv_counts is not None else []
    cmpinv_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        stored = data.get("rounds")
        if not isinstance(stored, list) or not stored:
            continue
        cmpinv_counts[0] += 1
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        said = config.get("rounds")
        if num(said):
            cmpinv_counts[1] += 1
            if int(said) != len(stored):
                cmpinv_counts[2] += 1
                add(rep, name, "WARN", "A152-comparison-round-inventory",
                    "%s declares config.rounds=%r but keeps %d round entr(ies); A80 "
                    "holds that identity over the ledger row and A12 reaches only the "
                    "one row that cites a gate_artifact, so the artifact's own array is "
                    "re-read by nobody -- a lost pass would still be divided and "
                    "medianed as if the run had performed it -- the artifact is "
                    "immutable, so the drift stays advisory"
                    % (name, said, len(stored)),
                    path, loc(path, '"rounds"'))
        numbers = [e.get("round") for e in stored if isinstance(e, dict)]
        cmpinv_counts[1] += 1
        ok = (len(numbers) == len(stored)
              and all(isinstance(n, int) and not isinstance(n, bool) for n in numbers)
              and numbers == list(range(1, len(stored) + 1)))
        if ok:
            continue
        cmpinv_counts[2] += 1
        add(rep, name, "WARN", "A152-comparison-round-inventory",
            "%s's %d round entr(ies) are numbered %r; a gate numbers its passes 1..N, "
            "so a gap, a repeat or an unnumbered entry means the array is not the "
            "sequence the run performed and every number derived from it (A65's "
            "per-round ratios, A66's dispersion, A128/A129's medians) is taken over "
            "the wrong passes -- the artifact is immutable, so the drift stays "
            "advisory" % (name, len(stored), numbers),
            path, loc(path, '"rounds"'))


def check_load_witness_shape(rep, paths, loadw_counts=None):
    """A153: the machine-load witnesses a comparison records must be triples.

    ``run_gate`` records the box's load twice over: ``comparison.loadavg`` (the
    reading taken when the verdict was written) and, in the provenance era,
    ``provenance.env_start``/``env_end`` -- the pair the standard's "start/end
    loadavg" asks for, so that a reader can tell a slow measurement from a busy
    machine.  No arm reads any of the three: A75 reads ``provenance.argv``,
    A71 reads ``torch_version``, and the rest of the archive never mentions a
    load average at all.  A file that had stored ``loadavg: 6.7`` instead of
    ``[6.7, ...]``, or kept ``env_start`` without ``env_end``, would therefore
    pass every arm while its only record of the measurement's conditions had
    stopped being the ``os.getloadavg()`` triple the writer writes.

    The arm requires every recorded witness -- ``loadavg`` when present, and
    ``env_start``/``env_end`` when the provenance block carries either -- to be a
    list of exactly three finite non-negative numbers, and requires the two env
    snapshots to be present as a pair.  A file that records no witness at all is
    the era that predates them and is skipped rather than accused.

    ``loadw_counts`` is [comparisons read, witness(es) compared, drifted].
    """
    loadw_counts = loadw_counts if loadw_counts is not None else []
    loadw_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        prov = data.get("provenance") if isinstance(data.get("provenance"), dict) else {}
        said = []
        if "loadavg" in data:
            said.append(("loadavg", data.get("loadavg")))
        has_start = "env_start" in prov
        has_end = "env_end" in prov
        if has_start or has_end:
            if has_start and has_end:
                said.append(("env_start", prov.get("env_start")))
                said.append(("env_end", prov.get("env_end")))
            else:
                said.append(("env_start/env_end", None))
        if not said:
            continue
        loadw_counts[0] += 1
        for label, value in said:
            loadw_counts[1] += 1
            if value is None and label == "env_start/env_end":
                loadw_counts[2] += 1
                add(rep, name, "WARN", "A153-load-witness-shape",
                    "%s records only one of provenance.env_start/env_end; the pair is "
                    "the standard's start/end loadavg, and no arm reads either, so a "
                    "record that kept the start and dropped the end still passes while "
                    "the conditions the measurement ended under are gone -- the "
                    "artifact is immutable, so the drift stays advisory"
                    % name, path, loc(path, '"provenance"'))
                continue
            if isinstance(value, list) and len(value) == 3 and all(
                    isinstance(x, (int, float)) and not isinstance(x, bool)
                    and math.isfinite(x) and x >= 0 for x in value):
                continue
            loadw_counts[2] += 1
            add(rep, name, "WARN", "A153-load-witness-shape",
                "%s records %s=%r; run_gate writes the os.getloadavg() triple (1, 5 "
                "and 15 minute averages), and no arm reads it, so a witness that is no "
                "longer three non-negative numbers leaves the artifact's only record "
                "of the machine's load unreadable while every arm stays green -- the "
                "artifact is immutable, so the drift stays advisory"
                % (name, label, value), path, loc(path, '"' + label.split("/")[0] + '"'))


def check_comparison_case_coverage(rep, paths, cmpcov_counts=None):
    """A154: a comparison must pool all three cases its index divides.

    ``comparison.json`` restates the gate's verdict under ``metrics``, one block
    per case, and every arm that reads the file walks the blocks *the file
    holds*: A65 divides the top-level ratios it finds, A148 checks the shape of
    each block it meets, A149/A151 read the sides and rounds beside them.  A65 is
    explicit about the consequence -- it ``break``s and drops the identity when a
    case is missing -- so a comparison whose ``metrics`` had lost
    ``prefill_512`` would report a ``perf_index`` multiplied over three limbs
    while no arm divided the two it kept, and the file's own ``config.cases``
    would still name three.

    The arm requires every ``comparison.json``'s ``metrics`` to carry exactly
    ``decode_b1``, ``decode_b8`` and ``prefill_512``, and, when the file records
    one, its ``config.cases`` to list exactly those three names.  A file with no
    ``metrics`` object is left to A12's required-field check.

    ``cmpcov_counts`` is [comparisons with a metrics block, case sets compared,
    drifted].
    """
    cmpcov_counts = cmpcov_counts if cmpcov_counts is not None else []
    cmpcov_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    want = set(A11_CASES)
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        metrics = data.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            continue
        cmpcov_counts[0] += 1
        got = set(str(k) for k in metrics)
        cmpcov_counts[1] += 1
        if got != want:
            cmpcov_counts[2] += 1
            add(rep, name, "WARN", "A154-comparison-case-coverage",
                "%s/metrics pools %s; A65 breaks off its top-level identity when a "
                "case is absent rather than dividing the rest, so a comparison that "
                "lost a case keeps its perf_index and is checked on the blocks it kept "
                "-- the artifact is immutable, so the drift stays advisory"
                % (name, _a140_case_diff(got, want)),
                path, loc(path, '"metrics"'))
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        said = config.get("cases")
        if not isinstance(said, list):
            continue
        cmpcov_counts[1] += 1
        listed = set(str(c) for c in said)
        if listed == want:
            continue
        cmpcov_counts[2] += 1
        add(rep, name, "WARN", "A154-comparison-case-coverage",
            "%s/config.cases lists %s; the run is launched over the three cases the "
            "index multiplies, and no arm re-reads this list, so a config that names a "
            "case the gate never pooled (or omits one it did) still passes while the "
            "artifact's design and its payload disagree -- the artifact is immutable, "
            "so the drift stays advisory"
            % (name, _a140_case_diff(listed, want)),
            path, loc(path, '"cases"'))


def check_comparison_sample_pairing(rep, paths, cmpsamp_counts=None):
    """A155: a pooled side must hold as many measurements as it claims samples.

    Each pooled case side states ``samples`` beside the two vectors a reader would
    re-derive from: ``primary_tok_s_values`` (the throughputs) and ``ttft_values``
    (the latencies).  A66 owns that identity for the *ledger row*, and only for the
    primary vector; A148 asks a side for a positive integer ``samples`` but never
    divides it into the vectors, and A149 asks the vectors to be non-empty lists.
    A comparison side whose ``ttft_values`` had lost a repetition would therefore
    keep ``samples: 4`` while A65's pooled ratios, A128's median and A129's latency
    were recomputed from three numbers the file still calls four -- a mean over the
    wrong denominator, with every arm green.

    The arm also requires the two sides of a block to state the same count: a gate
    runs both servers for the same number of passes, so an unequal pair means the
    comparison was taken over different repetition budgets while its ratio treats
    them as one draw.

    ``cmpsamp_counts`` is [case block(s) read, identit(ies) compared, drifted].
    """
    cmpsamp_counts = cmpsamp_counts if cmpsamp_counts is not None else []
    cmpsamp_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        metrics = data.get("metrics")
        if not isinstance(metrics, dict):
            continue
        for case in sorted(metrics):
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            cmpsamp_counts[0] += 1
            sides = {}
            for side in ("baseline", "candidate"):
                sdict = block.get(side)
                if not isinstance(sdict, dict):
                    continue
                samples = sdict.get("samples")
                if not isinstance(samples, int) or isinstance(samples, bool):
                    continue
                sides[side] = samples
                for field in ("primary_tok_s_values", "ttft_values"):
                    series = sdict.get(field)
                    if not isinstance(series, list):
                        continue
                    cmpsamp_counts[1] += 1
                    if len(series) == samples:
                        continue
                    cmpsamp_counts[2] += 1
                    add(rep, name, "WARN", "A155-comparison-sample-pairing",
                        "%s/%s/%s states samples=%d but %s holds %d measurement(s); "
                        "A66 holds that identity for the ledger row's primary vector "
                        "only, so a comparison side can under-report its repetitions "
                        "while every number derived from it (A65's ratio, A128's "
                        "median, A129's latency) is taken over the wrong denominator "
                        "-- the artifact is immutable, so the drift stays advisory"
                        % (name, case, side, samples, field, len(series)),
                        path, loc(path, '"' + field + '"'))
            if len(sides) < 2:
                continue
            cmpsamp_counts[1] += 1
            if sides["baseline"] == sides["candidate"]:
                continue
            cmpsamp_counts[2] += 1
            add(rep, name, "WARN", "A155-comparison-sample-pairing",
                "%s/%s pools baseline samples=%d against candidate samples=%d; a gate "
                "runs both servers for the same number of passes, so the pair was "
                "taken over different repetition budgets while the ratio beside them "
                "treats the two as one draw -- the artifact is immutable, so the drift "
                "stays advisory"
                % (name, case, sides["baseline"], sides["candidate"]),
                path, loc(path, '"samples"'))


def check_dirty_candidate_verdict(rep, paths, dirtyv_counts=None):
    """A156: a comparison may not certify a tree it admits was modified.

    ``comparison.candidate`` records the four facts a reader needs to attribute
    the measurement: the repo, the branch, the ``sha`` and whether the worktree
    was ``dirty`` when the gate ran.  Nothing re-reads the last one -- the field
    appears in no arm -- so an artifact can state ``dirty: true`` beside
    ``passed: true`` and the release chain, which consumes ``passed`` and the
    ``sha``, would freeze a version whose numbers belong to code that no commit
    contains.  A refusal carries no such risk: the run is rejected on its own
    numbers, so an uncommitted tree cannot promote anything.

    The arm therefore asks only that a comparison not *pass* on a dirty
    candidate.  A file with no boolean ``candidate.dirty`` predates the field and
    is skipped rather than accused.

    ``dirtyv_counts`` is [comparisons read, dirty flags compared, drifted].
    """
    dirtyv_counts = dirtyv_counts if dirtyv_counts is not None else []
    dirtyv_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        cand = data.get("candidate")
        if not isinstance(cand, dict):
            continue
        dirty = cand.get("dirty")
        if not isinstance(dirty, bool):
            continue
        dirtyv_counts[0] += 1
        dirtyv_counts[1] += 1
        if not dirty or data.get("passed") is not True:
            continue
        dirtyv_counts[2] += 1
        add(rep, name, "WARN", "A156-dirty-candidate-verdict",
            "%s records candidate.dirty=true beside passed=true; the gate names sha "
            "%r as the code it measured, but its own field says the worktree was "
            "modified, so the numbers belong to no commit -- the release chain reads "
            "passed and the sha and would freeze a version from uncommitted code. No "
            "arm reads this flag, and the artifact is immutable, so the drift stays "
            "advisory"
            % (name, cand.get("sha")),
            path, loc(path, '"dirty"'))


def check_comparison_round_order(rep, paths, cmpord_counts=None):
    """A157: a comparison's passes must keep the measurement order they claim.

    ``run_gate`` counteracts drift three ways and writes each choice down:
    inside a pass it measures the two sides in a mirror-image sequence, kept as
    ``rounds[].order`` (``ABBA``/``BAAB`` -- each side once in each half, so the
    pass's own endpoints are the same side); from pass to pass it alternates that
    sequence; and it swaps which side goes first once, at the halfway point, kept
    as ``rounds[].start_order``.  No arm reads either field: A151 pairs a pass's
    cases with its pooled case blocks, A152 numbers the passes, A65/A66/A128/A129
    derive every figure from the samples, and neither field is mentioned anywhere
    else in this checker.  So a ``comparison.json`` whose passes had all kept one
    order, or whose first-side swap had been dropped, would still be medianed
    exactly as if the design it records had been performed: the archive's claim
    that the two sides were exposed equally rests on values nobody re-reads.

    The arm re-reads three claims.  Per pass, ``order`` is a non-empty even
    sequence over exactly two side labels, each used half the time, and reads the
    same reversed as forward.  Per file, the passes use exactly two such orders,
    each for half of them, and never the same one twice in a row.  And
    ``start_order`` takes exactly two values, each for half the passes, in one
    contiguous block apiece -- the swap happens once, not per pass, and no side is
    measured first throughout.  A file whose passes record neither field is the
    era that predates them and is skipped rather than accused.

    ``cmpord_counts`` is [comparisons read, claim(s) compared, drifted].
    """
    cmpord_counts = cmpord_counts if cmpord_counts is not None else []
    cmpord_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        stored = data.get("rounds")
        if not isinstance(stored, list) or not stored:
            continue
        entries = [e for e in stored if isinstance(e, dict)]
        if not any(("order" in e or "start_order" in e) for e in entries):
            continue
        cmpord_counts[0] += 1
        cmpord_counts[1] += 3
        problems = []
        orders, starts = [], []
        for entry in entries:
            order = entry.get("order")
            number = entry.get("round")
            if not isinstance(order, str) or len(order) < 2 or len(order) % 2:
                problems.append("pass %r records order %r, which is not a side "
                                "sequence" % (number, order))
                continue
            seen = {}
            for label in order:
                seen[label] = seen.get(label, 0) + 1
            if len(seen) != 2 or any(c != len(order) // 2 for c in seen.values()):
                problems.append("pass %r's order %r is not two sides used evenly"
                                % (number, order))
            elif order != order[::-1]:
                problems.append("pass %r's order %r does not read the same "
                                "reversed, so its endpoints are not the same "
                                "side" % (number, order))
            orders.append(order)
            start = entry.get("start_order")
            if not isinstance(start, str) or not start.strip():
                problems.append("pass %r records start_order %r, not the side "
                                "measured first" % (number, start))
            else:
                starts.append(start.strip())
        half = len(entries) // 2
        if len(set(orders)) != 2 or any(orders.count(o) != half
                                       for o in set(orders)):
            problems.append("the %d order(s) kept are %r; a run uses exactly two, "
                            "each for half the passes"
                            % (len(set(orders)), sorted(set(orders))))
        elif any(orders[i] == orders[i + 1] for i in range(len(orders) - 1)):
            problems.append("order %r repeats in consecutive passes, so the "
                            "alternation it records was not performed"
                            % (orders[0],))
        if starts:
            if len(set(starts)) != 2 or any(starts.count(s) != half
                                            for s in set(starts)):
                problems.append("start_order takes %r; a run swaps the first side "
                                "once and each value holds half the passes"
                                % (sorted(set(starts)),))
            else:
                blocks = [starts[0]]
                for start in starts[1:]:
                    if start != blocks[-1]:
                        blocks.append(start)
                if len(blocks) != 2:
                    problems.append("start_order runs %r; the first side must be "
                                    "swapped once, in two blocks" % (blocks,))
        if not problems:
            continue
        cmpord_counts[2] += 1
        add(rep, name, "WARN", "A157-comparison-round-order",
            "%s keeps a measurement order no arm re-reads: %s.  Every figure "
            "A65/A66/A128/A129 divide, disperse or median over these passes is "
            "taken as though the record's own claim of balanced exposure held; "
            "the artifact is immutable, so the drift stays advisory"
            % (name, "; ".join(problems[:3])),
            path, loc(path, '"rounds"'))


def check_decode_overall_rate(rep, paths, decrate_counts=None):
    """A158: a decode arm's overall rate may not beat its decode-phase rate.

    A decode cell publishes the same run's token rate twice: ``decode_tok_s``,
    the rate over the decoding phase alone, and ``out_tok_s``, the rate over the
    whole request -- the same output tokens divided by a strictly longer wall
    time, because the wall includes the prefill and the wait for the first
    token.  The two are therefore ordered by construction, and the order is the
    only thing that binds ``out_tok_s``: A130 compares ``decode_tok_s`` with
    ``primary_tok_s``, but ``out_tok_s`` is never checked -- it is only *used*,
    as the fallback the arms that divide a speed reach for when a cell has no
    ``primary_tok_s`` (A13's side reading, A30's ``_a22_case``, A23's metric
    lookup).  A cell that had stored the two fields swapped, or an
    ``out_tok_s`` copied from the decode phase, would publish a request that
    finished faster than it decoded, and any arm falling back to it would divide
    an impossible rate while every checker stayed green.

    The arm requires, for every decode case's side that records both rates,
    that both be positive and that ``out_tok_s <= decode_tok_s`` within a 1e-9
    relative slack.  ``prefill_512`` records no ``decode_tok_s`` -- the two
    quantities are not the same pair there -- so its sides are skipped rather
    than accused.

    ``decrate_counts`` is [comparisons read, side(s) compared, drifted].
    """
    decrate_counts = decrate_counts if decrate_counts is not None else []
    decrate_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        metrics = data.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            continue
        decrate_counts[0] += 1
        for case in sorted(metrics):
            if not str(case).startswith("decode"):
                continue
            block = metrics.get(case)
            if not isinstance(block, dict):
                continue
            for side in ("baseline", "candidate"):
                arm = block.get(side)
                if not isinstance(arm, dict):
                    continue
                overall = arm.get("out_tok_s")
                decode = arm.get("decode_tok_s")
                if not num(overall) or not num(decode):
                    continue
                decrate_counts[1] += 1
                if overall <= 0 or decode <= 0:
                    decrate_counts[2] += 1
                    add(rep, name, "WARN", "A158-decode-overall-rate",
                        "%s's %s %s arm records out_tok_s=%r and decode_tok_s=%r; a "
                        "rate over a measured window is positive, so a zero or "
                        "negative one is not a speed the run could have produced, "
                        "and the fallback arms that divide ``primary_tok_s`` or "
                        "``out_tok_s`` would divide it as though it were -- the "
                        "artifact is immutable, so the drift stays advisory"
                        % (name, case, side, overall, decode),
                        path, loc(path, '"metrics"'))
                    continue
                if overall <= decode * (1 + 1e-9):
                    continue
                decrate_counts[2] += 1
                add(rep, name, "WARN", "A158-decode-overall-rate",
                    "%s's %s %s arm records out_tok_s=%r above its own "
                    "decode_tok_s=%r; the overall rate is the same tokens over a "
                    "wall that includes the prefill and the first-token wait, so it "
                    "cannot exceed the decode-phase rate -- either the pair is "
                    "swapped or the overall rate was copied from the phase, and the "
                    "arms that fall back to it divide a speed the run never "
                    "delivered -- the artifact is immutable, so the drift stays "
                    "advisory"
                    % (name, case, side, overall, decode),
                    path, loc(path, '"metrics"'))


def check_comparison_model(rep, paths, cmpmod_counts=None):
    """A159: a comparison must name the golden's model, not just any model.

    A gate's ``comparison.json`` states at top level which weights it measured:
    a ``model`` path and a ``model_sha256`` digest, written beside the numbers a
    release would freeze.  The archive's two arms that speak about a model read
    the *accuracy* report instead -- A68 asks ``accuracy.json`` whether its
    ``model_sha256`` is the golden's, and A138 only binds the copy embedded in
    ``comparison.json`` to that sibling file -- so the top-level pair itself was
    compared against nothing.  A run that had measured a different checkpoint,
    or the same path re-exported, would keep a perf index over weights the
    golden's 12/12 was never recorded on, and every arm would still pass: the
    digest is a claim the artifact makes about its own inputs, and no reader
    re-derives it.

    The arm hashes nothing and clones nothing: it reads the committed golden,
    takes the ``model`` block's ``path`` and ``model_sha256`` as the yardstick,
    and requires every comparison that states either field to state the golden's
    value.  A golden without a model block, or a comparison that predates the
    field, is skipped rather than accused.

    ``cmpmod_counts`` is [comparisons read, claim(s) compared, drifted].
    """
    cmpmod_counts = cmpmod_counts if cmpmod_counts is not None else []
    cmpmod_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    found = _a68_golden(repo)
    if found is None:
        return
    golden = found[1]
    model = golden.get("model") if isinstance(golden.get("model"), dict) else {}
    want_path = model.get("path")
    want_digest = model.get("model_sha256")
    if not want_path and not want_digest:
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        said_path = data.get("model")
        said_digest = data.get("model_sha256")
        if said_path is None and said_digest is None:
            continue
        cmpmod_counts[0] += 1
        problems = []
        if want_path and said_path is not None:
            cmpmod_counts[1] += 1
            if said_path != want_path:
                problems.append("records model %r" % (said_path,))
        if want_digest and said_digest is not None:
            cmpmod_counts[1] += 1
            if said_digest != want_digest:
                problems.append("records model_sha256 %r"
                                % (str(said_digest)[:12],))
        if not problems:
            continue
        cmpmod_counts[2] += 1
        add(rep, name, "WARN", "A159-comparison-model",
            "%s's perf index was measured on a model the committed golden does "
            "not name: the gate %s, while benchmarks/golden/golden.json records "
            "path %r and digest %r.  The accuracy yardstick and these numbers "
            "would belong to different weights -- A68 asks only the sibling "
            "accuracy.json and A138 only the block embedded beside it, so the "
            "top-level pair a release reads is re-derived by nobody -- the "
            "artifact is immutable, so the drift stays advisory"
            % (name, " and ".join(problems), want_path, str(want_digest)[:12]),
            path, loc(path, '"model_sha256"'))


def check_gate_duration_containment(rep, paths, durc_counts=None):
    """A160: a gate may not record an accuracy pass longer than the gate itself.

    A gate's ``comparison.json`` timestamps the whole run in ``duration_s`` --
    the wall the throughput figures are divided over -- and copies the accuracy
    pass it ran inside that wall into ``accuracy.duration_s``.  The two are
    therefore ordered by construction: the accuracy certification happens
    between the gate's start and its verdict, so its share of the wall cannot
    exceed the wall.  No arm reads either field: ``duration_s`` appears nowhere
    else in this checker, and the accuracy copy is only compared field by field
    with its sibling artifact (A138), which binds the two reports to each other
    but never to the clock.  A gate that had recorded the accuracy pass as
    longer than the whole run would be telling a reader that the certification
    outlasted the measurement it was part of, and every figure A65/A66/A128/A129
    derive would still be medianed as though the run's own duration described
    it.

    The arm requires, for every comparison that records both fields, that both
    be positive finite numbers and that the accuracy duration not exceed the
    gate's.  A gate that records only one of the two -- the era before the
    accuracy pass was timed, or a gate run without accuracy -- is skipped rather
    than accused.

    ``durc_counts`` is [comparisons read, pair(s) compared, drifted].
    """
    durc_counts = durc_counts if durc_counts is not None else []
    durc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        durc_counts[0] += 1
        total = data.get("duration_s")
        accuracy = data.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        part = accuracy.get("duration_s")
        if not num(total) or not num(part):
            continue
        durc_counts[1] += 1
        if total <= 0 or part <= 0:
            durc_counts[2] += 1
            add(rep, name, "WARN", "A160-gate-duration-containment",
                "%s records duration_s=%r with an accuracy pass timed at %r; a "
                "wall clock over a measured run is positive, so a zero or "
                "negative one does not describe the run whose figures the "
                "archive divides -- the artifact is immutable, so the drift "
                "stays advisory" % (name, total, part),
                path, loc(path, '"duration_s"'))
            continue
        if part <= total * (1 + 1e-9):
            continue
        durc_counts[2] += 1
        add(rep, name, "WARN", "A160-gate-duration-containment",
            "%s records an accuracy pass of %rs inside a gate that lasted %rs; "
            "the certification runs between the gate's start and its verdict, so "
            "its share cannot exceed the wall the throughput figures are divided "
            "over -- either the accuracy copy came from another run or the gate's "
            "own clock was overwritten, and A138 only binds the copy to its "
            "sibling file, never to the clock -- the artifact is immutable, so "
            "the drift stays advisory" % (name, part, total),
            path, loc(path, '"duration_s"'))


def _a161_when(text):
    """The datetime an ISO-8601 record states, or ``None`` when it will not parse."""
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        return datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def check_gate_clock_order(rep, paths, clock_counts=None):
    """A161: a gate writes its verdict before it certifies the run.

    ``run_gate`` does two things in a fixed order: it measures the passes, writes
    ``comparison.json`` with ``created_at`` as the verdict's clock, and only then
    runs the twelve-case accuracy pass, which records its own ``started_at``
    inside the ``accuracy`` block it copies back.  Both clocks therefore sit in
    one artifact, and their order is the only evidence of which of the two ran
    when: A160 binds the accuracy pass's *duration* into the gate's, and A138
    binds the copy to its sibling file, but neither reads ``created_at`` or
    ``started_at`` -- the words appear nowhere else in this checker.  A gate
    whose accuracy pass had started before the verdict was written would be
    carrying a certification taken out of order (an earlier run's, or one
    started before the numbers it certifies), and every arm would stay green
    because the block is internally coherent and its sibling agrees with it.

    The arm parses both stamps and requires the accuracy pass to have started at
    or after the verdict's clock, with the pass's own end (``started_at`` plus
    ``duration_s``, when recorded) no earlier than its start.  A gate that
    records only one of the two clocks, or a stamp that will not parse, is left
    to the other arms rather than accused.

    ``clock_counts`` is [comparisons read, pair(s) compared, drifted].
    """
    clock_counts = clock_counts if clock_counts is not None else []
    clock_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        clock_counts[0] += 1
        accuracy = data.get("accuracy")
        if not isinstance(accuracy, dict):
            continue
        verdict_at = _a161_when(data.get("created_at"))
        started_at = _a161_when(accuracy.get("started_at"))
        if verdict_at is None or started_at is None:
            continue
        clock_counts[1] += 1
        try:
            ordered = started_at >= verdict_at
        except TypeError:
            continue
        if not ordered:
            clock_counts[2] += 1
            add(rep, name, "WARN", "A161-gate-clock-order",
                "%s records its verdict at %r but the accuracy pass it embeds "
                "started at %r, earlier than the verdict; a gate measures the "
                "passes, writes the artifact and only then certifies them, so a "
                "certification stamped before the verdict belongs to another run "
                "or to an order the gate did not perform -- A160 binds the pass's "
                "duration into the gate's and A138 binds the copy to its sibling "
                "file, but neither reads either clock -- the artifact is "
                "immutable, so the drift stays advisory"
                % (name, data.get("created_at"), accuracy.get("started_at")),
                path, loc(path, '"created_at"'))
            continue
        part = accuracy.get("duration_s")
        if not num(part) or part < 0:
            continue
        clock_counts[1] += 1
        end = started_at + datetime.timedelta(seconds=part)
        if end < started_at:
            clock_counts[2] += 1
            add(rep, name, "WARN", "A161-gate-clock-order",
                "%s records an accuracy pass that starts at %r and lasts %rs, so "
                "it would end before it began; the pass's clock and its duration "
                "are recorded together and no arm reads either, so the block's "
                "claim about when the certification happened is checked by "
                "nothing -- the artifact is immutable, so the drift stays "
                "advisory" % (name, accuracy.get("started_at"), part),
                path, loc(path, '"started_at"'))


def check_candidate_identity(rep, paths, cmpid_counts=None):
    """A162: the tree a comparison measured is the tree its ledger row names.

    Both a gate's ``comparison.json`` and the ledger row the same cycle writes
    state where the timed code lived: the artifact in its ``candidate`` block
    (``repo``, ``branch``, ``sha``) and the row in its own ``candidate`` block
    with the same three keys.  A159 binds the comparison's *model* to the
    golden, A73 binds its argv flags to ``candidate.repo``, A74 and A137 bind
    the accuracy payload to ``candidate.sha`` and the row's ``branch`` -- but
    nothing compares the artifact's ``candidate`` block against the row's, so
    the pair that says "this verdict is about commit X on branch Y in checkout
    Z" is never read as a pair.  A hand-copied or re-pointed comparison therefore
    keeps two answers about which tree its numbers describe, and every arm stays
    green because each file is internally coherent.

    The arm walks gate directories that have both files, takes the three
    identity fields, and requires them to agree once stripped.  A field either
    file omits, or states as a non-string or an empty string, is not a claim and
    is left to the arms that own existence.

    ``cmpid_counts`` is [comparison(s) with a row, field(s) compared, drifted].
    """
    cmpid_counts = cmpid_counts if cmpid_counts is not None else []
    cmpid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        cmpid_counts[0] += 1
        seen = data.get("candidate")
        named = row.get("candidate")
        if not isinstance(seen, dict) or not isinstance(named, dict):
            continue
        for field in ("repo", "branch", "sha"):
            got, want = seen.get(field), named.get(field)
            if not isinstance(got, str) or not isinstance(want, str):
                continue
            if not got.strip() or not want.strip():
                continue
            cmpid_counts[1] += 1
            if got.strip() == want.strip():
                continue
            cmpid_counts[2] += 1
            add(rep, name, "WARN", "A162-candidate-identity",
                "%s says it measured candidate %s %r, but its ledger row names "
                "%r for the same field; the artifact and the row are the two "
                "statements of which tree the verdict describes, and A73/A74/"
                "A137/A159 read each one against something else, never against "
                "each other -- a copied or re-pointed comparison keeps two "
                "answers about its own candidate and every arm stays green -- "
                "the artifact is immutable, so the drift stays advisory"
                % (name, field, got, want),
                path, loc(path, '"candidate"'))


def check_baseline_identity(rep, paths, basid_counts=None):
    """A163: the baseline a comparison measured is the baseline its row names.

    The mirror of A162 on the other side of the same gate.  A comparison's
    ``baseline`` block records the ref it measured against, that ref's commit and
    the worktree the checkout was made in; the ledger row for the same cycle
    carries its own ``baseline`` block with the same three keys.  A159 binds the
    comparison's model to the golden, A73 binds its argv flags to
    ``baseline.ref``, A162 binds its ``candidate`` block to the row's -- but the
    ``baseline`` pair, the two statements of what the numbers were divided by,
    was never compared, and ``worktree`` in particular is read by no arm at all.
    A re-pointed or hand-edited comparison can therefore claim a different
    reference commit than the row that files it while both files stay internally
    coherent.

    The arm walks gate directories that have both files, takes ``ref``, ``sha``
    and ``worktree``, and requires them to agree once stripped.  A field either
    file omits, or states as a non-string or an empty string, is not a claim and
    is left to the arms that own existence.

    ``basid_counts`` is [comparison(s) with a row, field(s) compared, drifted].
    """
    basid_counts = basid_counts if basid_counts is not None else []
    basid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        basid_counts[0] += 1
        seen = data.get("baseline")
        named = row.get("baseline")
        if not isinstance(seen, dict) or not isinstance(named, dict):
            continue
        for field in ("ref", "sha", "worktree"):
            got, want = seen.get(field), named.get(field)
            if not isinstance(got, str) or not isinstance(want, str):
                continue
            if not got.strip() or not want.strip():
                continue
            basid_counts[1] += 1
            if got.strip() == want.strip():
                continue
            basid_counts[2] += 1
            add(rep, name, "WARN", "A163-baseline-identity",
                "%s says it measured baseline %s %r, but its ledger row names "
                "%r for the same field; the artifact and the row are the two "
                "statements of what the numbers were divided by, and A73 binds "
                "the argv, A159 the model and A162 the candidate side, leaving "
                "this pair and its worktree read by no arm -- a re-pointed "
                "comparison can name a different reference than the row that "
                "files it while both stay internally coherent -- the artifact is "
                "immutable, so the drift stays advisory"
                % (name, field, got, want),
                path, loc(path, '"baseline"'))


def check_dirty_flag_pairing(rep, paths, dirtyp_counts=None):
    """A164: whether the tree was modified is one fact, recorded twice.

    ``candidate.dirty`` is the fourth field of the identity block A162 pairs: a
    boolean saying whether the worktree held uncommitted changes when the timed
    passes ran.  A156 reads the comparison's copy against its own verdict (a
    dirty tree may not certify a pass), and A162 pairs the block's three string
    fields with the ledger row -- but the boolean is skipped by both, since A162
    takes only strings, so the artifact may say ``dirty: true`` while the row
    filing it says ``false`` and the archive keeps two answers to a question it
    asks once.  The pair is what a reader would use to decide whether the numbers
    belong to a commit at all, so the two copies have to agree.

    The arm walks gate directories that have both files and requires the two
    booleans to match.  A file that omits the field, or states it as anything
    other than a boolean, is not a claim and is left to A156.

    ``dirtyp_counts`` is [comparison(s) with a row, flag(s) compared, drifted].
    """
    dirtyp_counts = dirtyp_counts if dirtyp_counts is not None else []
    dirtyp_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        dirtyp_counts[0] += 1
        seen = data.get("candidate")
        named = row.get("candidate")
        if not isinstance(seen, dict) or not isinstance(named, dict):
            continue
        got, want = seen.get("dirty"), named.get("dirty")
        if not isinstance(got, bool) or not isinstance(want, bool):
            continue
        dirtyp_counts[1] += 1
        if got is want:
            continue
        dirtyp_counts[2] += 1
        add(rep, name, "WARN", "A164-dirty-flag-pairing",
            "%s records candidate.dirty=%r, but its ledger row records %r for the "
            "same fact; A156 reads the comparison's flag against its own verdict "
            "and A162 pairs only the block's three string fields, so the two "
            "copies of whether the timed tree was modified were never compared -- "
            "a reader deciding whether these numbers belong to a commit gets two "
            "answers, and the artifact is immutable, so the drift stays advisory"
            % (name, got, want),
            path, loc(path, '"candidate"'))


A165_CASES = ("decode_b1", "decode_b8", "prefill_512")
A165_SIDES = ("baseline", "candidate")


def check_metrics_identity(rep, paths, metid_counts=None):
    """A165: the numbers a comparison reports are the numbers its row files.

    ``run_gate`` writes ``comparison.json`` and then feeds the same three-case
    block into the ledger row, so the two files carry an identical copy of every
    measured scalar -- token rates, TTFTs, CVs, sample counts.  Arms read each
    copy against something else: A145-A160 read the artifact against its
    ``raw.json``, A13/A30 read the row's block into the bundle's ``metrics.csv``
    and the dashboard's cards, A142 checks only which *cases* appear.  Nothing
    compares the two copies with each other, so an edited or re-generated row can
    file numbers the gate never produced (or vice versa) and every reader keeps
    its own coherent answer, because each file is internally consistent and its
    own consumers agree with it.

    The arm walks gate directories that have a comparison and a ledger row, and
    compares the three gate cases side by side and scalar by scalar, allowing
    only floating-point noise (``1e-9`` relative).  A scalar either side omits,
    or states as a non-number, is not a claim and is left to the arms that own
    existence and shape.

    ``metid_counts`` is [comparison(s) with a row, scalar(s) compared, drifted].
    """
    metid_counts = metid_counts if metid_counts is not None else []
    metid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        metid_counts[0] += 1
        seen = data.get("metrics")
        named = row.get("metrics")
        if not isinstance(seen, dict) or not isinstance(named, dict):
            continue
        problems = []
        for case in A165_CASES:
            got = seen.get(case)
            want = named.get(case)
            if not isinstance(got, dict) or not isinstance(want, dict):
                continue
            for side in A165_SIDES:
                mine = got.get(side)
                theirs = want.get(side)
                if not isinstance(mine, dict) or not isinstance(theirs, dict):
                    continue
                for key in sorted(mine):
                    a, b = mine.get(key), theirs.get(key)
                    if isinstance(a, bool) or isinstance(b, bool):
                        continue
                    if not num(a) or not num(b):
                        continue
                    metid_counts[1] += 1
                    if abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b)):
                        continue
                    metid_counts[2] += 1
                    problems.append("%s.%s.%s: artifact %r, row %r" % (case, side, key, a, b))
        if not problems:
            continue
        add(rep, name, "WARN", "A165-metrics-identity",
            "%s: %s; the comparison and its ledger row are two copies of the "
            "numbers the cycle is judged on -- A145-A160 read the artifact against "
            "its raw samples and A13/A30 read the row into the bundle and the "
            "dashboard, but no arm compares the copies with each other, so an "
            "edited or re-generated row files numbers the gate never produced and "
            "each reader keeps its own coherent answer -- both records are "
            "immutable, so the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"metrics"'))


def _a166_leaves(value, prefix=""):
    """Flatten a config block to ``(path, leaf)`` pairs, keeping lists as leaves."""
    out = []
    if isinstance(value, dict):
        for key in sorted(value):
            out.extend(_a166_leaves(value[key], "%s.%s" % (prefix, key) if prefix else str(key)))
        return out
    out.append((prefix, value))
    return out


def check_config_identity(rep, paths, cfgid_counts=None):
    """A166: the thresholds a comparison was judged by are the ones its row files.

    ``comparison.json`` writes the whole gate configuration it ran under --
    ``min_perf_index``, ``max_cv``, the per-case ``floors``, ``rounds``, ``reps``,
    the case list, the golden path -- and the ledger row keeps its own copy of the
    same block.  A135 re-derives the floors from the source and A142 reads which
    cases the row declares, but nothing compares the artifact's configuration with
    the row's, so the two records of the rule a cycle was judged by can disagree:
    a re-generated row can file a looser floor, a lower CV ceiling or a smaller
    round count than the gate actually applied, and every reader stays green
    because each file states one coherent set of thresholds.

    The arm flattens both blocks to leaf paths (lists compared whole, so the case
    list is one claim) and requires each shared leaf to agree, allowing only
    floating-point noise (``1e-9`` relative) on numbers.  A leaf either side omits,
    or that changes type, is not a comparable claim and is left to A135 and A142.

    ``cfgid_counts`` is [comparison(s) with a row, leaf value(s) compared, drifted].
    """
    cfgid_counts = cfgid_counts if cfgid_counts is not None else []
    cfgid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        cfgid_counts[0] += 1
        seen = data.get("config")
        named = row.get("config")
        if not isinstance(seen, dict) or not isinstance(named, dict):
            continue
        theirs = dict(_a166_leaves(named))
        problems = []
        for field, mine in _a166_leaves(seen):
            if field not in theirs:
                continue
            other = theirs[field]
            if isinstance(mine, bool) or isinstance(other, bool):
                continue
            if num(mine) and num(other):
                cfgid_counts[1] += 1
                if abs(mine - other) <= 1e-9 * max(1.0, abs(mine), abs(other)):
                    continue
                cfgid_counts[2] += 1
                problems.append("%s: artifact %r, row %r" % (field, mine, other))
                continue
            if type(mine) is not type(other):
                continue
            cfgid_counts[1] += 1
            if mine == other:
                continue
            cfgid_counts[2] += 1
            problems.append("%s: artifact %r, row %r" % (field, mine, other))
        if not problems:
            continue
        add(rep, name, "WARN", "A166-config-identity",
            "%s: %s; the comparison records the configuration the gate ran under and "
            "its ledger row keeps a second copy -- A135 re-derives the floors from the "
            "source and A142 reads the row's case list, but no arm compares the two "
            "copies, so a re-generated row can file a looser floor, a wider CV ceiling "
            "or a smaller round count than the gate applied while both files stay "
            "coherent -- both records are immutable, so the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"config"'))


def check_rounds_identity(rep, paths, rndid_counts=None):
    """A167: the passes a comparison reports are the passes its row files.

    ``comparison.rounds`` is the raw evidence behind every number the release
    chain consumes: one block per timed pass, each carrying the pass's case and
    side order and the samples it took.  The ledger row keeps its own copy of the
    same list, and arms read each copy separately -- A157 checks the artifact's
    ``order`` is a mirror image of the pass before it, A152 counts the passes and
    A81 checks the row's rounds are all present -- but no arm compares the two
    copies, so a re-generated or hand-edited row can file different samples for
    the same pass while both files keep a coherent, complete-looking list.

    The arm walks gate directories that have both files, requires the two lists
    to be the same length, and compares each pass leaf by leaf (numbers within
    ``1e-9`` relative).  A pair that states no list, or lists of different
    lengths, is left to A81 and A152 rather than compared.

    ``rndid_counts`` is [comparison(s) with a row, pass(es) compared, drifted].
    """
    rndid_counts = rndid_counts if rndid_counts is not None else []
    rndid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        rndid_counts[0] += 1
        seen = data.get("rounds")
        named = row.get("rounds")
        if not isinstance(seen, list) or not isinstance(named, list):
            continue
        if len(seen) != len(named):
            continue
        problems = []
        for index, (mine, theirs) in enumerate(zip(seen, named)):
            if not isinstance(mine, dict) or not isinstance(theirs, dict):
                continue
            rndid_counts[1] += 1
            other = dict(_a166_leaves(theirs))
            drifted = []
            for field, value in _a166_leaves(mine):
                if field not in other:
                    continue
                want = other[field]
                if isinstance(value, bool) or isinstance(want, bool):
                    continue
                if num(value) and num(want):
                    if abs(value - want) <= 1e-9 * max(1.0, abs(value), abs(want)):
                        continue
                elif type(value) is type(want) and value == want:
                    continue
                drifted.append("%s: artifact %r, row %r" % (field, value, want))
            if not drifted:
                continue
            rndid_counts[2] += 1
            problems.append("round %d: %s" % (index + 1, "; ".join(drifted)))
        if not problems:
            continue
        add(rep, name, "WARN", "A167-rounds-identity",
            "%s: %s; the comparison and its ledger row keep two copies of the raw "
            "pass blocks every number in the cycle is derived from -- A157 reads the "
            "artifact's pass order against the pass before it, A152 counts the passes "
            "and A81 checks the row's are all present, but the copies were never "
            "compared, so a re-generated row can file different samples for the same "
            "pass while both lists look complete -- both records are immutable, so "
            "the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"rounds"'))


def check_provenance_identity(rep, paths, provid_counts=None):
    """A168: the machine and command a gate ran under are recorded twice.

    ``comparison.provenance`` is the run's witness: the argv the gate was invoked
    with, the CPU count, the load average before and after, the interpreter and
    torch versions.  The ledger row keeps its own copy of the same block.  Arms
    read each copy in isolation -- A73/A74/A75 read the artifact's argv flags
    against the fields they should reproduce, A156-era arms read the row's
    ``env_start`` witnesses -- but the copies are never compared, so a
    re-generated row can describe a machine or a command line the artifact does
    not claim while both blocks remain internally consistent.

    The arm flattens both blocks to leaf paths (lists compared whole, so ``argv``
    is one claim) and requires every shared leaf to agree, allowing only
    floating-point noise (``1e-9`` relative) on numbers.  A leaf either side
    omits, or that changes type, is not a comparable claim and is left to the arms
    that own it; the nine legacy comparisons that record no provenance at all are
    therefore skipped rather than accused.

    ``provid_counts`` is [comparison(s) with a row, leaf value(s) compared, drifted].
    """
    provid_counts = provid_counts if provid_counts is not None else []
    provid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    ledger = os.path.join(repo, "benchmarks", "ledger")
    if not os.path.isdir(gates) or not os.path.isdir(ledger):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        row_path = os.path.join(ledger, name + ".json")
        if not os.path.isfile(path) or not os.path.isfile(row_path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(row, dict):
            continue
        provid_counts[0] += 1
        seen = data.get("provenance")
        named = row.get("provenance")
        if not isinstance(seen, dict) or not isinstance(named, dict):
            continue
        theirs = dict(_a166_leaves(named))
        problems = []
        for field, mine in _a166_leaves(seen):
            if field not in theirs:
                continue
            other = theirs[field]
            if isinstance(mine, bool) or isinstance(other, bool):
                continue
            if num(mine) and num(other):
                provid_counts[1] += 1
                if abs(mine - other) <= 1e-9 * max(1.0, abs(mine), abs(other)):
                    continue
                provid_counts[2] += 1
                problems.append("%s: artifact %r, row %r" % (field, mine, other))
                continue
            if type(mine) is not type(other):
                continue
            provid_counts[1] += 1
            if mine == other:
                continue
            provid_counts[2] += 1
            problems.append("%s: artifact %r, row %r" % (field, mine, other))
        if not problems:
            continue
        add(rep, name, "WARN", "A168-provenance-identity",
            "%s: %s; the comparison and its ledger row keep two copies of the witness "
            "that says what machine and command line produced the numbers -- A73/A75 "
            "read the artifact's argv against the fields it should reproduce and the "
            "row's env witnesses are read in isolation, but the copies were never "
            "compared, so a re-generated row can describe a machine or a command the "
            "artifact does not claim while both blocks stay coherent -- both records "
            "are immutable, so the drift stays advisory"
            % (name, "; ".join(problems)),
            path, loc(path, '"provenance"'))


A169_FIELDS = ("cycle", "run_id", "branch", "base_sha", "decision", "kind", "passed",
               "perf_index", "b8_tok_s", "approved_proposal", "one_variable",
               "main_touched", "failure_reasons", "proposals")


def check_gate_dir_copy_pairing(rep, paths, gatedup_counts=None):
    """A169: a gate directory states its verdict twice and the two copies never met.

    A cycle records its decision in two files that sit side by side in the same
    ``benchmarks/results/gates/<id>/`` directory: ``no_gate.json``, the artifact the
    gate suite writes, and ``proposals_decision.json``, the transcript of what the TL
    approved.  Both carry the same decision block -- the cycle id, the branch and base,
    the decision word, ``passed``, ``perf_index``, ``b8_tok_s``, the approved proposal,
    the ``one_variable`` sentence, ``main_touched``, ``failure_reasons`` and the
    ``proposals`` record.  Arms read each file for what only it holds (A6/A7 the
    artifact's shape, A183 the approval a row cites against the decision file, A26 the
    ledger index) but no arm ever read the second copy of the decision itself, so a
    regenerated or hand-edited copy keeps a coherent directory that states one cycle
    made two different calls.

    The arm compares the duplicated decision fields: same key, same value, numbers to
    floating-point noise (``1e-9`` relative), lists and mappings whole.  A field either
    file omits, or records as null, is not a claim the directory makes twice and is
    skipped -- the older directories that predate the field or record the approval as
    prose are therefore left alone rather than accused.

    ``gatedup_counts`` is [gate dir with both files, field claim(s) compared, disagreeing].
    """
    gatedup_counts = gatedup_counts if gatedup_counts is not None else []
    gatedup_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        directory = os.path.join(gates, name)
        side = os.path.join(directory, "no_gate.json")
        other = os.path.join(directory, "proposals_decision.json")
        if not os.path.isfile(side) or not os.path.isfile(other):
            continue
        try:
            with open(side, encoding="utf-8") as f:
                mine = json.load(f)
            with open(other, encoding="utf-8") as f:
                theirs = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(mine, dict) or not isinstance(theirs, dict):
            continue
        gatedup_counts[0] += 1
        problems = []
        for field in A169_FIELDS:
            one = mine.get(field)
            two = theirs.get(field)
            if one is None or two is None:
                continue
            if isinstance(one, bool) or isinstance(two, bool):
                gatedup_counts[1] += 1
                if one == two:
                    continue
                gatedup_counts[2] += 1
                problems.append("%s: no_gate %r, proposals_decision %r" % (field, one, two))
                continue
            if num(one) and num(two):
                gatedup_counts[1] += 1
                if abs(one - two) <= 1e-9 * max(1.0, abs(one), abs(two)):
                    continue
                gatedup_counts[2] += 1
                problems.append("%s: no_gate %r, proposals_decision %r" % (field, one, two))
                continue
            if type(one) is not type(two):
                continue
            gatedup_counts[1] += 1
            if one == two:
                continue
            gatedup_counts[2] += 1
            problems.append("%s: no_gate %r, proposals_decision %r" % (field, one, two))
        if not problems:
            continue
        add(rep, name, "WARN", "A169-gate-dir-copy-pairing",
            "%s: %s; a gate directory keeps two copies of its own decision -- "
            "no_gate.json from the gate suite and proposals_decision.json from the TL "
            "transcript -- and A6/A7/A183 each read one file for what only it holds, so "
            "the duplicated decision was never compared and a regenerated or edited copy "
            "leaves the directory stating two different verdicts while every other claim "
            "in it still adds up -- both files are immutable archive, so the drift stays "
            "advisory" % (name, "; ".join(problems)),
            side, loc(side, '"%s"' % A169_FIELDS[0]))


def _a170_verdict(value):
    """A170: the verdict word a record publishes, or None when it publishes none.

    The archive's decision vocabulary spans eras -- ``rejected``, ``inconclusive``,
    ``timeout`` and annotated forms such as ``rejected (gate-inert correctness
    landing, no gate burned)`` -- all of which say the cycle was not accepted.  The
    arm compares the verdict, not its spelling, so a difference of word or a
    parenthetical note is never accused; only an accepted/not-accepted reversal is.
    """
    if not isinstance(value, str):
        return None
    word = value.strip().lower().split(" ")[0].strip("(),.:;")
    if not word:
        return None
    return "accepted" if word == "accepted" else "not-accepted"


def check_no_gate_row_pairing(rep, paths, ngrow_counts=None):
    """A170: the verdict a no-gate artifact publishes is compared with its ledger row.

    Most cycles in this archive are release-safety rounds: they build no performance
    variable, so their gate directory holds ``no_gate.json`` and no
    ``comparison.json``.  The ledger row is derived from that one file, and every
    pairing arm (A162-A169) needs a ``comparison.json`` to open, so for these rows the
    only evidence artifact in the archive was never read against the row that cites
    it.  A regenerated or hand-edited artifact therefore states one verdict, a
    ``perf_index`` and a ``main_touched`` flag while the row that is the record of
    record states another, and no checker notices.

    The arm reads the three claims both sides make -- the decision the cycle reached
    (compared as a verdict, so the archive's older words and annotated spellings
    agree), the ``perf_index`` the artifact publishes (numbers to ``1e-9`` relative)
    and the ``main_touched`` flag -- and requires them to be the same claim.  A field
    either side omits is not a claim made twice and is skipped rather than accused.

    ``ngrow_counts`` is [row with a no-gate artifact, claim(s) compared, disagreeing].
    """
    ngrow_counts = ngrow_counts if ngrow_counts is not None else []
    ngrow_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for row_path in sorted(glob.glob(os.path.join(root, "*.json"))):
        name = os.path.basename(row_path)[:-len(".json")]
        directory = os.path.join(gates, name)
        artifact = os.path.join(directory, "no_gate.json")
        if not os.path.isfile(artifact):
            continue
        if os.path.isfile(os.path.join(directory, "comparison.json")):
            continue
        try:
            with open(row_path, encoding="utf-8") as f:
                row = json.load(f)
            with open(artifact, encoding="utf-8") as f:
                said = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict) or not isinstance(said, dict):
            continue
        ngrow_counts[0] += 1
        problems = []
        mine = _a170_verdict(row.get("decision"))
        theirs = _a170_verdict(said.get("decision"))
        if mine is not None and theirs is not None:
            ngrow_counts[1] += 1
            if mine != theirs:
                ngrow_counts[2] += 1
                problems.append("decision: row %r, artifact %r"
                                % (row.get("decision"), said.get("decision")))
        one = row.get("perf_index")
        two = said.get("perf_index")
        if (isinstance(one, (int, float)) and not isinstance(one, bool)
                and isinstance(two, (int, float)) and not isinstance(two, bool)):
            ngrow_counts[1] += 1
            if abs(one - two) > 1e-9 * max(1.0, abs(one), abs(two)):
                ngrow_counts[2] += 1
                problems.append("perf_index: row %r, artifact %r" % (one, two))
        one = row.get("main_touched")
        two = said.get("main_touched")
        if isinstance(one, bool) and isinstance(two, bool):
            ngrow_counts[1] += 1
            if one != two:
                ngrow_counts[2] += 1
                problems.append("main_touched: row %r, artifact %r" % (one, two))
        if not problems:
            continue
        add(rep, name, "WARN", "A170-no-gate-row-pairing",
            "%s: %s; a release-safety cycle's only evidence artifact is the "
            "no_gate.json beside its row, and every pairing arm needs a comparison.json "
            "to open, so the verdict the artifact publishes and the verdict the row "
            "records were never read together -- a regenerated or edited artifact can "
            "state one decision, perf_index and main_touched while the row states "
            "another, and both files stay internally coherent -- the row and the "
            "artifact are immutable archive, so the drift stays advisory"
            % (name, "; ".join(problems)),
            artifact, loc(artifact, '"decision"'))


A171_FIELDS = ("mode", "exact", "total", "token_agreement", "passed")


def check_accuracy_summary_pairing(rep, paths, accsum_counts=None):
    """A171: the accuracy summary a gate record copies is the certificate beside it.

    A correctness check writes ``accuracy.json`` and every record of the cycle quotes a
    summary of it: ``comparison.json`` embeds the report itself, but ``no_gate.json``
    and ``gate.json`` copy only the five scalars that matter -- the mode, the exact and
    total counts, the token agreement and the pass flag -- plus a pointer to the file.
    A138 compares the *comparison's* embedded report with the sibling; nothing read the
    copied summary in the two record files, so a cycle can claim 12/12 beside a
    certificate that says 11/12 and every checker stays green, because the certificate
    is valid on its own and the summary is internally plausible.

    Only the fields both copies state as the same kind of scalar are compared (a count,
    a rate to ``1e-9`` relative, or the pass flag); the ``git_commit`` the older records
    abbreviate to seven characters and the ``invalid`` count they state where the
    certificate keeps a list are left to A16/A138, which own the certificate.  A field
    either side omits is not a claim made twice and is skipped.

    ``accsum_counts`` is [record with a certificate, field claim(s) compared, disagreeing].
    """
    accsum_counts = accsum_counts if accsum_counts is not None else []
    accsum_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        directory = os.path.join(gates, name)
        cert_path = os.path.join(directory, "accuracy.json")
        if not os.path.isfile(cert_path):
            continue
        try:
            with open(cert_path, encoding="utf-8") as f:
                cert = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(cert, dict):
            continue
        for record in ("no_gate.json", "gate.json"):
            path = os.path.join(directory, record)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            claim = data.get("accuracy") if isinstance(data, dict) else None
            if not isinstance(claim, dict):
                continue
            accsum_counts[0] += 1
            problems = []
            for field in A171_FIELDS:
                if field not in claim or field not in cert:
                    continue
                mine, theirs = claim[field], cert[field]
                if isinstance(mine, bool) or isinstance(theirs, bool):
                    accsum_counts[1] += 1
                    if mine == theirs:
                        continue
                elif num(mine) and num(theirs):
                    accsum_counts[1] += 1
                    if abs(mine - theirs) <= 1e-9 * max(1.0, abs(mine), abs(theirs)):
                        continue
                elif type(mine) is type(theirs):
                    accsum_counts[1] += 1
                    if mine == theirs:
                        continue
                else:
                    continue
                accsum_counts[2] += 1
                problems.append("%s: record %r, accuracy.json %r" % (field, mine, theirs))
            if not problems:
                continue
            add(rep, name, "WARN", "A171-accuracy-summary-pairing",
                "%s: %s; the record copies an accuracy summary out of the certificate "
                "beside it, and while A138 compares the comparison's own embedded report "
                "with that certificate, the copy inside %s had no reader -- so a record "
                "can certify 12/12 next to a certificate that says otherwise and the "
                "artifact stays plausible on its own -- both files are immutable archive, "
                "so the drift stays advisory" % (name, "; ".join(problems), record),
                path, loc(path, '"accuracy"'))


A172_RUNID = re.compile(r"^\d{6}(-r\d+)?$")
A172_RECORDS = ("no_gate.json", "gate.json", "proposals_decision.json")


def check_artifact_cycle_identity(rep, paths, artcyc_counts=None):
    """A172: a gate artifact must name the cycle whose directory holds it.

    Every record under ``benchmarks/results/gates/<name>/`` states the cycle it is about
    in its own ``cycle`` or ``run_id`` field, and the archive files it by directory name
    -- the ledger index (A10) and the dashboard (A26) both join on that path.  Nothing
    ever read the two together, so an artifact copied into another cycle's directory (a
    template, a re-run, a hand-moved record) names its true cycle while every field check
    on it passes: the shape arms read the artifact, the pairing arms read it against its
    row, and the index arms read the path, but the identity the file asserts about itself
    was never compared with the identity the tree gives it.

    Only a value shaped like a run id (six digits, optionally ``-rN``) is a claim about
    which cycle the file records; a numeric ``cycle`` counter, a timestamp ``run_id`` or
    an absent field belongs to the era that wrote it and is skipped, not accused.

    ``artcyc_counts`` is [gate dir(s) read, identity claim(s) compared, disagreeing].
    """
    artcyc_counts = artcyc_counts if artcyc_counts is not None else []
    artcyc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        directory = os.path.join(gates, name)
        if not os.path.isdir(directory):
            continue
        artcyc_counts[0] += 1
        problems = []
        for record in A172_RECORDS:
            path = os.path.join(directory, record)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            for field in ("cycle", "run_id"):
                value = data.get(field)
                if not isinstance(value, str) or not A172_RUNID.match(value):
                    continue
                artcyc_counts[1] += 1
                if value == name:
                    continue
                artcyc_counts[2] += 1
                problems.append("%s %s: %r in the %s directory"
                                % (record, field, value, name))
        if not problems:
            continue
        add(rep, name, "WARN", "A172-artifact-cycle-identity",
            "%s: %s; the file states which cycle it records and the tree files it under a "
            "directory of that name -- the ledger index and the dashboard both join on the "
            "path, and every shape and pairing arm reads the artifact's fields without ever "
            "comparing them with the location that gives the record its identity, so a "
            "copied or re-run artifact states its true cycle and still answers every check "
            "-- the archive is immutable, so the drift stays advisory"
            % (name, "; ".join(problems)),
            os.path.join(directory, A172_RECORDS[0]),
            loc(os.path.join(directory, A172_RECORDS[0]), '"cycle"'))


A173_RECORDS = ("no_gate.json", "gate.json")


def check_test_suite_artifact_pointer(rep, paths, tsaver_counts=None):
    """A173: the suite evidence a gate record names must be the file beside it.

    A gate record states where its test-suite evidence lives: ``test_suite.artifact``
    is the path of the ``pytest.json`` the cycle wrote, and it is the only way a
    reader -- or ``scripts/check_evidence.py`` itself -- learns which file the
    numbers in the record come from.  The arms that read that evidence take the
    sibling path for granted (A122 opens ``pytest.json`` because it is there, and
    A16/A171 compare numbers once the file is found), so the pointer itself was
    never resolved: a record could name a file that no longer exists, or name one
    in another cycle's directory, and every check on it would still pass while the
    evidence it points a reader at was somewhere else or gone.

    Only the pointer is judged here, not the numbers behind it.  A record that
    keeps no ``test_suite`` block, or one whose ``artifact`` is absent or empty,
    belongs to an era that recorded its suite another way and is skipped.

    ``tsaver_counts`` is [record(s) naming a suite artifact, pointer(s) checked,
    not resolving to the file beside the record].
    """
    tsaver_counts = tsaver_counts if tsaver_counts is not None else []
    tsaver_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        directory = os.path.join(gates, name)
        if not os.path.isdir(directory):
            continue
        for record in A173_RECORDS:
            path = os.path.join(directory, record)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            suite = data.get("test_suite")
            if not isinstance(suite, dict):
                continue
            stated = suite.get("artifact")
            if not isinstance(stated, str) or not stated.strip():
                continue
            tsaver_counts[0] += 1
            tsaver_counts[1] += 1
            target = stated if os.path.isabs(stated) else os.path.join(repo, stated)
            target = os.path.normpath(target)
            problems = []
            if not os.path.isfile(target):
                problems.append("names %r, which is not a file in the archive"
                                % stated)
            elif os.path.dirname(target) != os.path.normpath(directory):
                problems.append("names %r, which sits in another directory"
                                % stated)
            if not problems:
                continue
            tsaver_counts[2] += 1
            add(rep, name, "WARN", "A173-test-suite-artifact-pointer",
                "%s: the record's own test_suite.artifact %s; the record says where its "
                "suite evidence lives and nothing resolved that path -- the arms that "
                "read the evidence follow the sibling file the schema implies, so a "
                "record pointing elsewhere leaves a reader at the wrong file while the "
                "numbers in it stay internally consistent -- the archive is immutable, "
                "so the drift stays advisory"
                % (record, problems[0]),
                path, loc(path, '"test_suite"'))


A174_COMMIT = re.compile(r"^[0-9a-f]{7,40}$")


def _a174_changed_files(repo, commit):
    """The files one commit changed, or None when git cannot answer."""
    try:
        done = subprocess.run(
            ["git", "-C", repo, "diff-tree", "--root", "-r", "--name-only",
             "--no-commit-id", commit],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def check_proposal_landed_work(rep, paths, propwork_counts=None):
    """A174: the work a proposal says it landed is the work its commit carries.

    A worker's proposal ends with a ``landed`` block: the construction commit that
    built the accepted proposal and the files it touched.  The block is the only
    record tying a proposal to the history -- ``.orchestrator`` is gitignored, the
    ledger row names the branch but no commit, and no other arm reads a proposal at
    all -- and nothing ever resolved it.  A proposal can name a commit the history
    does not hold, or a commit that changed a different set of files, and the block
    still reads as a truthful account of what the cycle did, so the trail from idea
    to patch is only a sentence.

    Only the two claims a ``landed`` block makes about itself are judged.  A
    proposal without a ``landed`` block, or one whose ``commit`` is absent or not
    commit-shaped, predates the block and is skipped; a repository where git cannot
    answer is skipped rather than accused.

    ``propwork_counts`` is [proposal(s) claiming landed work, commit(s) the history
    resolves, disagreeing with the files the commit changed].
    """
    propwork_counts = propwork_counts if propwork_counts is not None else []
    propwork_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    proposals = os.path.join(repo, ".orchestrator", "proposals")
    if not os.path.isdir(proposals):
        return
    for name in sorted(os.listdir(proposals)):
        directory = os.path.join(proposals, name)
        if not os.path.isdir(directory) or name == "tl":
            continue
        for fname in sorted(os.listdir(directory)):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(directory, fname)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            landed = data.get("landed")
            if not isinstance(landed, dict):
                continue
            commit = landed.get("commit")
            files = landed.get("files")
            if not isinstance(commit, str) or not A174_COMMIT.match(commit.strip()):
                continue
            if not isinstance(files, list):
                continue
            files = [f for f in files if isinstance(f, str) and f.strip()]
            if not files:
                continue
            propwork_counts[0] += 1
            changed = _a174_changed_files(repo, commit.strip())
            if changed is None:
                propwork_counts[2] += 1
                add(rep, name, "WARN", "A174-proposal-landed-work",
                    "%s: the landed block names commit %r and %d file(s), and the history "
                    "does not hold that commit; the block is the only trail from the "
                    "accepted proposal to the patch -- the branch is named by the row and "
                    "no commit is -- so a proposal can point at work that does not exist "
                    "while every number it measured stays true -- the drift stays advisory"
                    % (fname, commit, len(files)),
                    path, loc(path, '"landed"'))
                continue
            propwork_counts[1] += 1
            if sorted(changed) == sorted(files):
                continue
            propwork_counts[2] += 1
            only_proposal = sorted(set(files) - set(changed))
            only_commit = sorted(set(changed) - set(files))
            add(rep, name, "WARN", "A174-proposal-landed-work",
                "%s: the landed block says commit %r changed %d file(s) and the commit "
                "changed %d -- only in the proposal: %s; only in the commit: %s; the block "
                "is the only account of which patch landed the proposal, so a proposal can "
                "claim work its commit never touched and still read as a truthful record of "
                "the cycle -- the drift stays advisory"
                % (fname, commit, len(files), len(changed),
                   only_proposal or "none", only_commit or "none"),
                path, loc(path, '"landed"'))


A175_SHA = re.compile(r"^[0-9a-f]{7,40}$")


def _a175_missing_commits(repo, shas):
    """Which of *shas* the repository cannot resolve, or None when git cannot answer."""
    if not shas:
        return set()
    specs = ("\n".join("%s^{commit}" % sha for sha in shas) + "\n").encode()
    try:
        done = subprocess.run(["git", "-C", repo, "cat-file", "--batch-check"],
                              input=specs, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    missing = set()
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    for sha, line in zip(shas, lines):
        if line.rstrip().endswith(" missing"):
            missing.add(sha)
    return missing


def check_base_sha_resolvable(rep, paths, basesha_counts=None):
    """A175: the commit a gate record says it started from must exist.

    Every cycle records the commit it branched from in ``base_sha`` -- the point
    the improvement is measured against and the object a reader would check out to
    replay the run.  The copies of that field are held equal to each other (A123,
    A169), so the two files of one directory cannot disagree, but no arm ever asked
    the repository whether the commit exists at all: a record can name a spelling
    no object answers to and every copy of it still agrees, leaving a reader unable
    to reach the tree the cycle actually started from.

    Only resolution is judged, not ancestry or identity with any other cycle: the
    record says "an object with this name exists in this history", and nothing read
    that claim.  A record without a commit-shaped ``base_sha`` predates the field or
    spells it another way and is skipped; a repository where git cannot answer is
    skipped rather than accused.

    ``basesha_counts`` is [record(s) stating a base_sha, distinct commit(s) asked
    about, unresolvable].
    """
    basesha_counts = basesha_counts if basesha_counts is not None else []
    basesha_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(gates):
        return
    records = []
    for name in sorted(os.listdir(gates)):
        directory = os.path.join(gates, name)
        if not os.path.isdir(directory):
            continue
        for record in ("no_gate.json", "gate.json"):
            path = os.path.join(directory, record)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            value = data.get("base_sha")
            if not isinstance(value, str) or not A175_SHA.match(value.strip()):
                continue
            records.append((name, record, path, value.strip()))
    if not records:
        return
    basesha_counts[0] = len(records)
    shas = sorted({item[3] for item in records})
    missing = _a175_missing_commits(repo, shas)
    if missing is None:
        return
    basesha_counts[1] = len(shas) - len(missing)
    basesha_counts[2] = sum(1 for item in records if item[3] in missing)
    for name, record, path, value in records:
        if value not in missing:
            continue
        add(rep, name, "WARN", "A175-base-sha-unresolvable",
            "%s: base_sha %r; the record states the commit the cycle started from and "
            "the repository holds no object with that name -- the copies of the field are "
            "held equal to each other but nothing asked the history whether the point "
            "exists, so a reader cannot reach the tree the improvement was measured "
            "against -- the archive is immutable, so the miss stays advisory"
            % (record, value),
            path, loc(path, '"base_sha"'))


A176_RUNID = re.compile(r"^\d{6}(-r\d+)?$")


def check_proposal_cycle_identity(rep, paths, propcyc_counts=None):
    """A176: a worker's proposal must name the cycle whose directory holds it.

    Every proposal states ``run_id`` -- the cycle it was filed for -- and
    ``.orchestrator/proposals/<cycle>/`` files it by directory name.  A172 holds the
    archive's immutable gate records to that rule, but the workers' own filings were
    never read that way, and they are exactly where a wrong-cycle copy is produced:
    a proposal is written from the previous cycle's template, and a worker that
    forgets to change the id files today's idea under yesterday's number.  A174 now
    resolves a proposal's ``landed`` block against history, so which cycle a filing
    belongs to is no longer decorative.

    Only a run-id-shaped ``run_id`` is a claim about the cycle: a numeric counter, a
    timestamp or an absent field belongs to the era that wrote it and is skipped, and
    the ``tl`` directory holds the team lead's decisions rather than a worker's
    filing.  ``propcyc_counts`` is [cycle dir(s) read, claim(s) compared,
    disagreeing].
    """
    propcyc_counts = propcyc_counts if propcyc_counts is not None else []
    propcyc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    proposals = os.path.join(repo, ".orchestrator", "proposals")
    if not os.path.isdir(proposals):
        return
    for name in sorted(os.listdir(proposals)):
        directory = os.path.join(proposals, name)
        if not os.path.isdir(directory) or name == "tl":
            continue
        propcyc_counts[0] += 1
        problems = []
        for fname in sorted(os.listdir(directory)):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(directory, fname)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            value = data.get("run_id")
            if not isinstance(value, str) or not A176_RUNID.match(value.strip()):
                continue
            propcyc_counts[1] += 1
            if value.strip() == name:
                continue
            propcyc_counts[2] += 1
            problems.append("%s states run_id %r" % (fname, value))
        if not problems:
            continue
        add(rep, name, "WARN", "A176-proposal-cycle-identity",
            "%s; the proposal states which cycle it was filed for and the tree files it "
            "under a directory of that name -- a filing is written from the previous "
            "cycle's template, and A174 ties its landed block to the history, so a "
            "proposal left in the wrong cycle's folder records today's idea under "
            "yesterday's number while every field in it stays coherent -- .orchestrator "
            "is not versioned, so the drift stays advisory"
            % "; ".join(problems),
            os.path.join(directory, problems[0].split(" states ")[0]),
            loc(os.path.join(directory, problems[0].split(" states ")[0]), '"run_id"'))


def check_proposal_tests_added(rep, paths, proptest_counts=None):
    """A177: the tests a proposal says it added must be the tests the suite gained.

    A worker's ``landed`` block states ``tests_added``: how many tests the accepted
    proposal put into the suite.  The cycle's own ``pytest.json`` records where the
    suite started (``baseline``) and where it ended (``passed``), so the two numbers
    of the same claim sit one tree apart -- the proposal says what it contributed, the
    gate evidence says what the suite grew by -- and nothing compared them.  A worker
    can under-count the tests it shipped, or claim tests another commit added, and
    each document stays true on its own: A174 ties the block's commit and files to the
    history, but not the size of the suite it changed.

    Only a proposal whose block states an integer count and whose cycle has a
    ``pytest.json`` stating both ends is judged; everything else predates the shape
    and is skipped.  ``proptest_counts`` is [proposal(s) stating a count beside a
    measured suite, claim(s) compared, disagreeing with the suite's growth].
    """
    proptest_counts = proptest_counts if proptest_counts is not None else []
    proptest_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    proposals = os.path.join(repo, ".orchestrator", "proposals")
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    if not os.path.isdir(proposals) or not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(proposals)):
        directory = os.path.join(proposals, name)
        if not os.path.isdir(directory) or name == "tl":
            continue
        evidence = os.path.join(gates, name, "pytest.json")
        if not os.path.isfile(evidence):
            continue
        try:
            with open(evidence, encoding="utf-8") as f:
                suite = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(suite, dict):
            continue
        baseline, passed = suite.get("baseline"), suite.get("passed")
        if not isinstance(baseline, int) or not isinstance(passed, int):
            continue
        for fname in sorted(os.listdir(directory)):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(directory, fname)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            landed = data.get("landed")
            if not isinstance(landed, dict):
                continue
            stated = landed.get("tests_added")
            if not isinstance(stated, int) or isinstance(stated, bool):
                continue
            proptest_counts[0] += 1
            proptest_counts[1] += 1
            grown = passed - baseline
            if stated == grown:
                continue
            proptest_counts[2] += 1
            add(rep, name, "WARN", "A177-proposal-tests-added",
                "%s: the landed block says tests_added=%d and the cycle's pytest.json "
                "grew the suite by %d (%d -> %d); the proposal states what it contributed "
                "and the gate evidence states what the suite gained, and A174 ties the "
                "block to its commit's files but not to the size of the suite it changed, "
                "so a worker can under-count what it shipped or claim another commit's "
                "tests while both documents stay true alone -- the drift stays advisory"
                % (fname, stated, grown, baseline, passed),
                path, loc(path, '"tests_added"'))


def check_accuracy_case_ledger(rep, paths, acccase_counts=None):
    """A178: an accuracy certificate's headline numbers must match its own case list.

    Every certificate states its coverage twice: as the totals ``total``/``exact``
    and again as the per-case ``cases`` it evaluated.  Nothing re-counted the second
    copy, so a certificate can report full coverage while listing fewer cases, call
    itself passed while its cases say otherwise, or list one case twice and still
    look complete -- the summary and the detail of the same run drift apart in a file
    that is never opened again.  ``acccase_counts`` is [certificate(s) stating totals
    beside a case list, claim(s) re-counted, certificate(s) whose totals and cases
    disagree].
    """
    acccase_counts = acccase_counts if acccase_counts is not None else []
    acccase_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    base = os.path.join(repo, "benchmarks", "results")
    if not os.path.isdir(base):
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for fname in sorted(filenames):
            if not fname.startswith("accuracy") or not fname.endswith(".json"):
                continue
            path = os.path.join(dirpath, fname)
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            cases = data.get("cases")
            total = data.get("total")
            if not isinstance(total, int) or isinstance(total, bool):
                continue
            if not isinstance(cases, list):
                continue
            acccase_counts[0] += 1
            problems = []
            claims = 1
            if total != len(cases):
                problems.append("total=%d but %d case(s) are listed"
                                % (total, len(cases)))
            ids = []
            for case in cases:
                if isinstance(case, dict) and isinstance(case.get("id"), str):
                    ids.append(case["id"])
            claims += 1
            if len(set(ids)) != len(ids):
                problems.append("case ids repeat (%d id(s) for %d case(s))"
                                % (len(set(ids)), len(ids)))
            exact = data.get("exact")
            if isinstance(exact, int) and not isinstance(exact, bool):
                claims += 1
                hit = sum(1 for case in cases
                          if isinstance(case, dict) and case.get("exact") is True)
                if exact != hit:
                    problems.append("exact=%d but %d case(s) match" % (exact, hit))
                passed = data.get("passed")
                if isinstance(passed, bool):
                    claims += 1
                if isinstance(passed, bool) and passed != (exact == total):
                    problems.append("passed=%s but exact=%d of total=%d"
                                    % (passed, exact, total))
            acccase_counts[1] += claims
            if not problems:
                continue
            acccase_counts[2] += 1
            cyc = os.path.basename(dirpath)
            add(rep, cyc, "WARN", "A178-accuracy-case-ledger",
                "%s: the certificate states its coverage twice -- as totals and as "
                "the cases it lists -- and they disagree: %s; nothing re-counted the "
                "detail against the summary, so a run can report coverage it did not "
                "evaluate and the drift stays advisory"
                % (os.path.join(os.path.basename(dirpath), fname), "; ".join(problems)),
                path, loc(path, '"total"'))


def _a179_blocks(node):
    """Every dict inside ``node`` that claims accuracy ground truth."""
    if isinstance(node, dict):
        if "expected_token_ids" in node or "golden_sha256" in node:
            yield node
        for value in node.values():
            yield from _a179_blocks(value)
    elif isinstance(node, list):
        for value in node:
            yield from _a179_blocks(value)


def check_quoted_accuracy_golden(rep, paths, accquote_counts=None):
    """A179: an accuracy block quoted inside another artifact is still the golden's.

    A68 asks the standalone ``gates/<id>/accuracy.json`` whether its digest, model and
    expected ids are the frozen golden's, but a certificate is also copied into other
    documents -- a ``comparison.json``, a ``no_gate.json``, a version snapshot -- and
    those copies are what a reader and the release notes usually see.  A block copied
    once and then left behind when the original was regenerated, or a hand-written
    summary that pins a digest nobody recomputes, keeps every field self-consistent and
    is never compared with the golden again.  Every accuracy block that is not the
    standalone certificate is re-derived here.

    ``accquote_counts`` is [quoted block(s) outside the certificate, claim(s)
    re-derived, block(s) the golden does not support].
    """
    accquote_counts = accquote_counts if accquote_counts is not None else []
    accquote_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    golden_path = os.path.join(repo, "benchmarks", "golden", "golden.json")
    if not os.path.isfile(golden_path):
        return
    try:
        with open(golden_path, "rb") as f:
            raw = f.read()
        golden = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(golden, dict):
        return
    by_id = {}
    for case in golden.get("accuracy_cases") or []:
        if isinstance(case, dict) and isinstance(case.get("id"), str):
            by_id[case["id"]] = case
    if not by_id:
        return
    digest = hashlib.sha256(raw).hexdigest()
    model = golden.get("model") if isinstance(golden.get("model"), dict) else {}
    model_sha = model.get("model_sha256")
    base = os.path.join(repo, "benchmarks", "results")
    if not os.path.isdir(base):
        return
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        in_gates = (os.sep + "gates" + os.sep) in (dirpath + os.sep)
        for fname in sorted(filenames):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(dirpath, fname)
            if in_gates and fname == "accuracy.json":
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            for block in _a179_blocks(data):
                accquote_counts[0] += 1
                problems, claims = [], 0
                stated = block.get("golden_sha256")
                if isinstance(stated, str):
                    claims += 1
                    if stated != digest:
                        problems.append("golden_sha256=%s but the golden hashes to %s"
                                        % (stated[:12], digest[:12]))
                stated_model = block.get("model_sha256")
                if isinstance(stated_model, str) and isinstance(model_sha, str):
                    claims += 1
                    if stated_model != model_sha:
                        problems.append("model_sha256=%s but the golden records %s"
                                        % (stated_model[:12], model_sha[:12]))
                cid = block.get("id")
                if isinstance(cid, str):
                    reference = by_id.get(cid)
                    if reference is not None:
                        claims += 1
                        if block.get("prompt") != reference.get("prompt"):
                            problems.append("%s: the quoted prompt differs" % cid)
                        claims += 1
                        if block.get("expected_token_ids") != reference.get(
                                "expected_token_ids"):
                            problems.append("%s: the quoted expected tokens differ" % cid)
                accquote_counts[1] += claims
                if not problems:
                    continue
                accquote_counts[2] += 1
                add(rep, os.path.basename(os.path.dirname(path)) or os.path.basename(path),
                    "WARN", "A179-quoted-accuracy-golden",
                    "%s: an accuracy block quoted in this artifact is not the frozen benchmark "
                    "-- %s; the standalone certificate is checked but a copy inside another "
                    "document is not, so a stale quote can certify a run against expectations "
                    "nobody re-derived, and the drift stays advisory"
                    % (os.path.join(os.path.basename(dirpath), fname),
                       "; ".join(problems[:4])),
                    path, loc(path, '"golden_sha256"'))


def check_index_manifest_quote(rep, paths, idxman_counts=None):
    """A180: the version index must quote the snapshot it points at.

    ``versions/index.json`` is the table readers and the dashboard browse: one row per
    release, carrying that release's ``perf_index``, ``cumulative``, run, candidate and
    per-case numbers.  Each row is a copy of ``versions/vNNN/manifest.json`` and nothing
    compared the two, so a row can keep an older number after a snapshot was corrected
    -- the index says 1.09 while the manifest says 1.06 -- and both documents stay
    internally consistent.  A126 multiplies the manifests' own chain and A13 binds the
    manifest to its ledger row, so this is the one copy no arm re-reads.

    ``idxman_counts`` is [index row(s) matched to a snapshot, field(s) compared,
    field(s) the snapshot does not agree with].
    """
    idxman_counts = idxman_counts if idxman_counts is not None else []
    idxman_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    index_path = os.path.join(vroot, "index.json")
    if not os.path.isfile(index_path):
        return
    try:
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(index, dict) or not isinstance(index.get("versions"), list):
        return
    fields = ("perf_index", "cumulative", "run_id", "candidate_sha",
              "proposal_id", "decision")
    for entry in index["versions"]:
        if not isinstance(entry, dict):
            continue
        name = entry.get("version")
        if not isinstance(name, str):
            continue
        manifest_path = os.path.join(vroot, name, "manifest.json")
        if not os.path.isfile(manifest_path):
            continue
        try:
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        idxman_counts[0] += 1
        problems, claims = [], 0
        for field in fields:
            if field not in entry or field not in manifest:
                continue
            claims += 1
            left, right = entry[field], manifest[field]
            if isinstance(left, (int, float)) and isinstance(right, (int, float)) \
                    and not isinstance(left, bool) and not isinstance(right, bool):
                if abs(float(left) - float(right)) > 1e-9 * max(1.0, abs(float(right))):
                    problems.append("%s: index %.9g vs manifest %.9g"
                                    % (field, float(left), float(right)))
            elif left != right:
                problems.append("%s: index %r vs manifest %r" % (field, left, right))
        index_cases = entry.get("cases") if isinstance(entry.get("cases"), dict) else {}
        manifest_cases = (manifest.get("cases")
                          if isinstance(manifest.get("cases"), dict) else {})
        for case, quoted in index_cases.items():
            reference = manifest_cases.get(case)
            if not isinstance(quoted, dict) or not isinstance(reference, dict):
                continue
            for field in ("baseline", "candidate", "ratio"):
                if field not in quoted or field not in reference:
                    continue
                claims += 1
                try:
                    left, right = float(quoted[field]), float(reference[field])
                except (TypeError, ValueError):
                    continue
                if abs(left - right) > 1e-9 * max(1.0, abs(right)):
                    problems.append("%s.%s: index %.9g vs manifest %.9g"
                                    % (case, field, left, right))
        idxman_counts[1] += claims
        if not problems:
            continue
        idxman_counts[2] += len(problems)
        add(rep, name, "WARN", "A180-index-manifest-quote",
            "%s: the index row and the snapshot it points at disagree -- %s; the index is "
            "the copy a reader and the dashboard browse, and a row left behind after the "
            "snapshot was corrected keeps both documents self-consistent, so the drift "
            "stays advisory"
            % (name, "; ".join(problems[:4])),
            index_path, loc(index_path, '"%s"' % name))


def check_version_metrics_csv(rep, paths, vcsv_counts=None):
    """A181: the ``metrics.csv`` beside a snapshot must be that snapshot's numbers.

    Each version directory ships a ``metrics.csv`` "可直接进表格": three rows of
    baseline/candidate/ratio copied out of ``manifest.json`` at a fixed number of
    decimals.  The CSV is the copy a reader pastes into a report, and nothing compared
    it back, so a re-measured snapshot leaves a table quoting the old run while both
    files stay plausible -- the manifest is bound to its ledger row (A13) and to the
    index (A180), but the table was not bound to anything.

    Only cells present on both sides are judged; a value is compared at the precision
    the CSV prints, so ``1.0558`` must be ``manifest.ratio`` rounded to four places and
    not a different run's ratio.  ``vcsv_counts`` is [snapshot(s) with a table, cell(s)
    compared, cell(s) the manifest does not produce].
    """
    vcsv_counts = vcsv_counts if vcsv_counts is not None else []
    vcsv_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    if not os.path.isdir(vroot):
        return
    columns = (("baseline", "baseline"), ("candidate", "candidate"),
               ("ratio_vs_baseline", "ratio"))
    for name in sorted(os.listdir(vroot)):
        table = os.path.join(vroot, name, "metrics.csv")
        manifest_path = os.path.join(vroot, name, "manifest.json")
        if not (os.path.isfile(table) and os.path.isfile(manifest_path)):
            continue
        try:
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        cases = manifest.get("cases")
        if not isinstance(cases, dict):
            continue
        try:
            with open(table, encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
        except (OSError, ValueError, csv.Error):
            continue
        vcsv_counts[0] += 1
        problems, claims = [], 0
        listed = set()
        for row in rows:
            case = row.get("case")
            if not isinstance(case, str):
                continue
            listed.add(case)
            reference = cases.get(case)
            if not isinstance(reference, dict):
                problems.append("%s: no such case in the manifest" % case)
                continue
            for column, key in columns:
                cell = row.get(column)
                expected = reference.get(key)
                if not isinstance(cell, str) or not cell.strip():
                    continue
                if not isinstance(expected, (int, float)) or isinstance(expected, bool):
                    continue
                claims += 1
                try:
                    shown = float(cell)
                except ValueError:
                    problems.append("%s.%s: %r is not a number" % (case, column, cell))
                    continue
                places = len(cell.split(".", 1)[1]) if "." in cell else 0
                if abs(shown - round(float(expected), places)) > 1e-9:
                    problems.append("%s.%s: table %.6g vs manifest %.6g"
                                    % (case, column, shown, float(expected)))
        claims += len(cases)
        for case in sorted(cases):
            if case not in listed:
                problems.append("%s: the manifest has this case and the table omits it"
                                % case)
        vcsv_counts[1] += claims
        if not problems:
            continue
        vcsv_counts[2] += len(problems)
        add(rep, name, "WARN", "A181-version-metrics-csv",
            "%s/metrics.csv is not this snapshot's numbers -- %s; the manifest is bound to "
            "its ledger row and to the index, but the table a reader pastes into a report "
            "was never re-derived, so a re-measured snapshot can leave a table quoting the "
            "old run and the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            table, loc(table, "case"))


def check_trend_point_chain(rep, paths, tpchain_counts=None):
    """A182: a version's ``trend.json`` curve must be the chain it draws.

    ``trend.json`` is "该版本在全局曲线上的位置": one point per cycle with its decision,
    ``perf_index`` and the ``cumulative`` in force after it.  The fence says the curve
    is the complete series up to that version, and nothing walked it: a point can carry
    a cumulative that no product of the accepted points produces, or a ``n`` that skips
    a cycle, and the curve still looks like a series.  A126 multiplies the manifests and
    A180 binds the index row to its manifest; the per-point curve the dashboard plots
    was read by neither.

    Each point's ``n`` must be its position and its ``cumulative`` must be the running
    product of the accepted ``perf_index`` up to and including it.  A13 binds the
    payload's three scalars and its last point to the manifest beside it, so the walk
    over the earlier points is what this arm adds.
    ``tpchain_counts`` is [curve(s) read, point/claim(s) recomputed, claim(s) the points
    do not produce].
    """
    tpchain_counts = tpchain_counts if tpchain_counts is not None else []
    tpchain_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    if not os.path.isdir(vroot):
        return
    for name in sorted(os.listdir(vroot)):
        path = os.path.join(vroot, name, "trend.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("points"), list):
            continue
        tpchain_counts[0] += 1
        problems, claims = [], 0
        running = 1.0
        for position, point in enumerate(data["points"], 1):
            if not isinstance(point, dict):
                continue
            claims += 1
            if point.get("n") != position:
                problems.append("point %d states n=%r"
                                % (position, point.get("n")))
            if point.get("decision") == "accepted":
                gain = point.get("perf_index")
                if isinstance(gain, (int, float)) and not isinstance(gain, bool):
                    running *= float(gain)
            stated = point.get("cumulative")
            if isinstance(stated, (int, float)) and not isinstance(stated, bool):
                claims += 1
                if abs(float(stated) - running) > 1e-9 * max(1.0, abs(running)):
                    problems.append("point %d (%s) states cumulative %.9g but the accepted "
                                    "points multiply to %.9g"
                                    % (position, point.get("run_id"), float(stated),
                                       running))
        tpchain_counts[1] += claims
        if not problems:
            continue
        tpchain_counts[2] += len(problems)
        add(rep, name, "WARN", "A182-trend-point-chain",
            "%s/trend.json is not the curve its own points draw -- %s; the fence says the "
            "file is the complete series up to this version, and a point whose cumulative "
            "no accepted product produces keeps the curve looking like a series, so the "
            "drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"cumulative"'))


def check_doc_quoted_decimals(rep, paths, docdec_counts=None):
    """A183: a long decimal in the docs must be a number the archive carries.

    ``docs/*.md`` and ``README.md`` are the pages a reader trusts without opening
    the artifact: ``docs/FINDING_THREAD_REACHABILITY.md`` prints the cumulative it
    recomputed (``2.21309818056774``, "等于 v009 的累计值"), ``docs/CLOSED_DOORS.md``
    prints candidate tok/s, the release standard prints CV.  Every one of those is
    a copy of a number that lives in an artifact, and nothing re-read the copy, so
    a page can keep printing a figure the archive no longer holds -- or never held
    -- and still read as a measured result.

    The page prints fewer digits than the archive keeps, so the witness is the
    printed value: a doc decimal matches when some number under
    ``benchmarks/results`` or ``benchmarks/ledger`` lands within half a unit of
    the last digit the page shows.  A number from another round, another run or no
    round at all misses by far more than that.  Numbers that are not in the archive
    at all may of course be arithmetic the page did on its own; this arm only says
    the figure is not one of the archive's, so the drift stays advisory.

    ``docdec_counts`` is [page(s) read, decimal claim(s), claim(s) the archive does
    not carry].
    """
    docdec_counts = docdec_counts if docdec_counts is not None else []
    docdec_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    results = os.path.join(repo, "benchmarks", "results")
    if not os.path.isdir(results):
        return
    vals = set()

    def walk(node):
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, float):
            vals.add(float(node))
        elif isinstance(node, str):
            for m in re.finditer(r"\d+\.\d{4,}", node):
                try:
                    vals.add(float(m.group(0)))
                except ValueError:
                    pass

    for dirpath, _dirs, files in os.walk(results):
        for fname in files:
            if not fname.endswith(".json"):
                continue
            try:
                with open(os.path.join(dirpath, fname), encoding="utf-8") as f:
                    walk(json.load(f))
            except (OSError, ValueError):
                continue
    if not vals:
        return
    ordered = sorted(vals)
    pages = [os.path.join(repo, "README.md")]
    docs = os.path.join(repo, "docs")
    if os.path.isdir(docs):
        pages += [os.path.join(docs, n) for n in sorted(os.listdir(docs))
                  if n.endswith(".md")]
    for page in pages:
        if not os.path.isfile(page):
            continue
        try:
            with open(page, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        docdec_counts[0] += 1
        problems = []
        for number, line in _a183_decimals(text):
            docdec_counts[1] += 1
            want = float(number)
            digits = len(number.split(".")[1])
            half = 0.5 * 10.0 ** (-digits)
            lo = bisect.bisect_left(ordered, want - half)
            near = ordered[lo:lo + 2] if lo < len(ordered) else []
            if not any(abs(v - want) <= half for v in near):
                problems.append(number)
        docdec_counts[2] += len(problems)
        if not problems:
            continue
        add(rep, "docs", "WARN", "A183-doc-quoted-decimal",
            "%s prints %d decimal(s) the archive does not carry (%s); the page is read "
            "as a measured number without opening the artifact, so a figure from another "
            "round reads exactly like a current one -- the drift stays advisory"
            % (os.path.relpath(page, repo), len(problems),
               ", ".join(problems[:4])),
            page)


def _a183_decimals(text):
    """(number, line no) for each long decimal a page prints."""
    token = re.compile(r"(?<![\w.])(\d+\.\d{6,})(?![\w.])")
    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in token.finditer(line):
            out.append((m.group(1), lineno))
    return out


def check_doc_links(rep, paths, doclink_counts=None):
    """A184: a relative link a doc page prints must resolve in the tree.

    ``docs/*.md`` and ``README.md`` link each other and the artifacts they talk
    about, and no arm resolved a single link target: A118 reads the README's
    commands and file table, A100/A101/A102 the runbook's commands, A179 and A183
    the numbers a page prints -- the links themselves were read by nobody.  A page
    can point at a document that was renamed, deleted or never existed and still
    read as a working cross-reference, which is how a reader ends up at a 404
    while every checker stays green.

    A target is resolved against the page's own directory, then against the repo
    root (the two conventions the pages use).  Absolute URLs, mail links and bare
    ``#anchor`` fragments are not the tree's business and are skipped; a target
    that resolves to a directory counts as resolved.

    ``doclink_counts`` is [page(s) read, relative link(s), target(s) that do not
    resolve].
    """
    doclink_counts = doclink_counts if doclink_counts is not None else []
    doclink_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    pages = [os.path.join(repo, "README.md")]
    docs = os.path.join(repo, "docs")
    if os.path.isdir(docs):
        pages += [os.path.join(docs, n) for n in sorted(os.listdir(docs))
                  if n.endswith(".md")]
    link = re.compile(r"\]\(\s*([^)\s]+)\s*\)")
    for page in pages:
        if not os.path.isfile(page):
            continue
        try:
            with open(page, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        doclink_counts[0] += 1
        base = os.path.dirname(page)
        broken = []
        for line in text.splitlines():
            for m in link.finditer(line):
                target = m.group(1)
                if (target.startswith(("http://", "https://", "mailto:", "#"))
                        or "://" in target):
                    continue
                path = target.split("#", 1)[0].strip()
                if not path:
                    continue
                doclink_counts[1] += 1
                here = os.path.normpath(os.path.join(base, path))
                top = os.path.normpath(os.path.join(repo, path.lstrip("/")))
                if os.path.exists(here) or os.path.exists(top):
                    continue
                broken.append(target)
        doclink_counts[2] += len(broken)
        if not broken:
            continue
        add(rep, "docs", "WARN", "A184-doc-link",
            "%s links %d target(s) that do not resolve (%s); the page is the "
            "cross-reference a reader follows, so a renamed document leaves a dead "
            "pointer that reads exactly like a live one -- the drift stays advisory"
            % (os.path.relpath(page, repo), len(broken), ", ".join(broken[:4])),
            page)


def _a185_ulp(value):
    """One unit of the last digit a printed rate shows (``133.8`` -> 0.1)."""
    text = repr(float(value))
    digits = len(text.split(".")[1]) if "." in text else 0
    return 10.0 ** (-min(digits, 6))


def check_raw_trace_summary(rep, paths, rawsum_counts=None):
    """A185: a trace file's summary record must be the trace it summarizes.

    ``benchmarks/results/raw/*.jsonl`` holds one run per file: a ``summary``
    record, one ``request`` per finished request and the step timeline.  The
    summary is the only line anyone reads -- ``make_report.py`` turns it into
    ``summary.csv`` and A88 renders ``RESULTS.md`` from that table -- and no arm
    opened a raw file at all.  A summary can name a concurrency, a prompt length
    or a rate that its own requests do not produce, and the table, the report and
    every page quoting them inherit the invented number.

    A185 re-derives from the trace's own records: ``n_requests`` is the number of
    request records, ``prompt_len``/``output_len`` are the lengths those requests
    report, each printed p50 lies between the smallest and largest value of its
    own requests (a percentile is a value from the sample), and ``out_tok_s``,
    ``total_tok_s`` and ``req_s`` are tokens or requests over the summary's own
    ``wall_s``.  A rate is compared to within one unit of its last printed digit,
    because the writer's rounding and the wall it divides by can each move that
    digit; a length or a count is exact.

    ``rawsum_counts`` is [trace(s) read, claim(s) recomputed, claim(s) the trace
    does not produce].
    """
    rawsum_counts = rawsum_counts if rawsum_counts is not None else []
    rawsum_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(raw, name)
        records = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        records.append(item)
        except OSError:
            continue
        summary = next((r for r in records if r.get("type") == "summary"), None)
        if not isinstance(summary, dict):
            continue
        rawsum_counts[0] += 1
        requests = [r for r in records if r.get("type") == "request"]
        problems, claims = [], 0
        wall = summary.get("wall_s")
        if requests:
            claims += 1
            if summary.get("n_requests") != len(requests):
                problems.append("summary says n_requests=%r but the trace holds %d request "
                                "record(s)" % (summary.get("n_requests"), len(requests)))
            for key, source, label in (("prompt_len", "prompt_len", "prompt length"),
                                       ("output_len", "out_tokens", "output length")):
                claims += 1
                want = {r.get(source) for r in requests if source in r}
                if want != {summary.get(key)}:
                    problems.append("summary says %s=%r but its requests report %s"
                                    % (key, summary.get(key), sorted(map(str, want))))
            for key, source in (("ttft_p50_ms", "ttft_ms"), ("e2e_p50_ms", "e2e_ms")):
                stated = summary.get(key)
                vals = [float(r[source]) for r in requests
                        if isinstance(r.get(source), (int, float))
                        and not isinstance(r.get(source), bool)]
                if isinstance(stated, (int, float)) and vals:
                    claims += 1
                    slack = _a185_ulp(stated)
                    if not (min(vals) - slack <= float(stated) <= max(vals) + slack):
                        problems.append("summary says %s=%r but its requests span %.3f..%.3f"
                                        % (key, stated, min(vals), max(vals)))
        if isinstance(wall, (int, float)) and not isinstance(wall, bool) and wall:
            out_tokens = sum(int(r.get("out_tokens") or 0) for r in requests
                             if isinstance(r.get("out_tokens"), int))
            all_tokens = out_tokens + sum(int(r.get("prompt_len") or 0) for r in requests
                                          if isinstance(r.get("prompt_len"), int))
            for key, numerator in (("out_tok_s", out_tokens),
                                   ("total_tok_s", all_tokens),
                                   ("req_s", len(requests))):
                stated = summary.get(key)
                if not isinstance(stated, (int, float)) or isinstance(stated, bool):
                    continue
                claims += 1
                got = numerator / float(wall)
                if abs(got - float(stated)) > _a185_ulp(stated) + 1e-9:
                    problems.append("summary says %s=%r but its own counts over wall_s=%r "
                                    "give %.4f" % (key, stated, wall, got))
        rawsum_counts[1] += claims
        if not problems:
            continue
        rawsum_counts[2] += len(problems)
        add(rep, "raw", "WARN", "A185-raw-trace-summary",
            "benchmarks/results/raw/%s carries a summary its own records do not produce -- "
            "%s; make_report.py turns that line into summary.csv and RESULTS.md, so the "
            "invented number is what every report quotes -- the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"summary"'))


def check_step_decomposition(rep, paths, stepdec_counts=None):
    """A186: a trace's step record must be the sum of the phases it reports.

    Each ``{"type": "steps"}`` record in ``benchmarks/results/raw/*.jsonl`` holds
    one entry per engine step: ``schedule_ms``, ``forward_ms``, ``postprocess_ms``
    and the ``step_ms`` they are supposed to add up to, plus the phase flag and the
    token count.  The timeline is what any reader opens when a run looks slow, and
    nothing recomputed a single entry: A185 reads the summary line, A88 renders
    ``RESULTS.md`` from it, and the per-step table in the docs is a hand-picked
    excerpt.  A step whose total is not its parts -- a lost phase, a unit slip, a
    hand-edited number -- reads exactly like a measured one and shifts any average
    taken from the timeline.

    A186 re-adds the three phases for every step and compares them to ``step_ms``
    within one unit of the last printed digit of the total (float sums are not
    exact); a step missing any of its parts is skipped rather than accused.  It
    then checks the timeline against the trace: the steps' own ``step_ms`` sum
    must fit inside the summary's ``wall_s`` converted to ms, since a run cannot
    spend more time stepping than it took end to end.

    ``stepdec_counts`` is [trace(s) read, claim(s) recomputed, claim(s) the trace
    does not produce].
    """
    stepdec_counts = stepdec_counts if stepdec_counts is not None else []
    stepdec_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(raw, name)
        records = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        records.append(item)
        except OSError:
            continue
        steps = []
        for record in records:
            if record.get("type") != "steps":
                continue
            kept = record.get("steps")
            if isinstance(kept, list):
                steps.extend(x for x in kept if isinstance(x, dict))
        if not steps:
            continue
        stepdec_counts[0] += 1
        problems, claims = [], 0
        total_ms = 0.0
        for entry in steps:
            parts = [entry.get(k) for k in ("schedule_ms", "forward_ms", "postprocess_ms")]
            total = entry.get("step_ms")
            if not isinstance(total, (int, float)) or isinstance(total, bool):
                continue
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in parts):
                continue
            claims += 1
            total_ms += float(total)
            got = sum(float(v) for v in parts)
            slack = max(_a185_ulp(total), 1e-3 * abs(float(total)))
            if abs(got - float(total)) > slack:
                problems.append("a step reports step_ms=%r but its own phases add to %.4f "
                                "(schedule_ms=%r + forward_ms=%r + postprocess_ms=%r)"
                                % (total, got, parts[0], parts[1], parts[2]))
        summary = next((r for r in records if r.get("type") == "summary"), None)
        wall = summary.get("wall_s") if isinstance(summary, dict) else None
        if claims and isinstance(wall, (int, float)) and not isinstance(wall, bool) and wall:
            claims += 1
            budget = float(wall) * 1000.0
            if total_ms > budget * (1.0 + 1e-3):
                problems.append("the timeline's steps add to %.2f ms but the run's own "
                                "wall_s=%r is %.2f ms" % (total_ms, wall, budget))
        stepdec_counts[1] += claims
        if not problems:
            continue
        stepdec_counts[2] += len(problems)
        add(rep, "raw", "WARN", "A186-step-decomposition",
            "benchmarks/results/raw/%s carries a step timeline its own fields do not add up "
            "to -- %s; the per-step table is what a reader opens when a run looks slow, so a "
            "total that is not its parts publishes a time the engine never spent -- the "
            "drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"steps"'))


def check_request_itl_closure(rep, paths, itlclose_counts=None):
    """A187: a request's token intervals must account for its own decode time.

    Every ``{"type": "request"}`` record in ``benchmarks/results/raw/*.jsonl``
    reports a first-token latency and an end-to-end latency, and then the list of
    intervals between its output tokens.  The list is the only per-token timing
    the archive keeps, and it is what any inter-token claim is read from; nothing
    checked it against the two numbers beside it.  A list that is short, long or
    scaled by the wrong unit still reads like a measurement, and every average,
    p50 or "tokens/s" computed from it inherits the error while the request's own
    e2e and ttft stay correct.

    A187 recomputes each request's decode window as ``e2e_ms - ttft_ms`` and
    requires the intervals to add up to it within 1 ms or 0.2% (the writer keeps
    three decimals and the clock is not exact), and requires one interval per
    output token after the first: ``len(itl_ms) == out_tokens - 1``.  A request
    whose list is empty, or whose lengths are not integers, is skipped rather
    than accused -- the archived run may predate the list.

    ``itlclose_counts`` is [request(s) read, claim(s) recomputed, claim(s) the
    request's own latencies do not account for].
    """
    itlclose_counts = itlclose_counts if itlclose_counts is not None else []
    itlclose_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(raw, name)
        records = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        records.append(item)
        except OSError:
            continue
        requests = [r for r in records if r.get("type") == "request"]
        if not requests:
            continue
        itlclose_counts[0] += len(requests)
        problems, claims = [], 0
        for entry in requests:
            intervals = entry.get("itl_ms")
            out_tokens = entry.get("out_tokens")
            if not isinstance(intervals, list) or not isinstance(out_tokens, int):
                continue
            if not intervals:
                continue
            if isinstance(out_tokens, bool) or out_tokens < 2:
                continue
            claims += 1
            if len(intervals) != out_tokens - 1:
                problems.append("request %r reports %d interval(s) for %d output token(s), "
                                "which is %d too %s"
                                % (entry.get("req_id"), len(intervals), out_tokens,
                                   abs(len(intervals) - (out_tokens - 1)),
                                   "many" if len(intervals) > out_tokens - 1 else "few"))
            values = [float(v) for v in intervals
                      if isinstance(v, (int, float)) and not isinstance(v, bool)]
            ttft, e2e = entry.get("ttft_ms"), entry.get("e2e_ms")
            if len(values) == len(intervals) and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) for v in (ttft, e2e)):
                claims += 1
                want = float(e2e) - float(ttft)
                got = sum(values)
                if abs(got - want) > max(1.0, abs(want) * 2e-3):
                    problems.append("request %r reports intervals adding to %.2f ms but its own "
                                    "e2e_ms=%r - ttft_ms=%r is %.2f ms"
                                    % (entry.get("req_id"), got, e2e, ttft, want))
        itlclose_counts[1] += claims
        if not problems:
            continue
        itlclose_counts[2] += len(problems)
        add(rep, "raw", "WARN", "A187-request-itl-closure",
            "benchmarks/results/raw/%s carries a request whose token intervals do not account "
            "for its own latencies -- %s; the interval list is the only per-token timing the "
            "archive keeps, so a list that is not the request's decode window publishes a "
            "latency the run never spent -- the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"itl_ms"'))


def check_timeline_request_closure(rep, paths, tlreq_counts=None):
    """A188: a trace's step timeline must be the run its requests report.

    ``benchmarks/results/raw/*.jsonl`` keeps three accounts of the same run: the
    ``request`` records with their latencies, the ``steps`` timeline, and the
    ``summary`` line.  A185 re-derives the summary from the requests, A186 adds
    each step's phases up and A187 closes a request's intervals -- but nothing
    tied the timeline to the requests, so the per-step table and the request
    table can describe two different runs and both read as measured.

    A188 compares the two records.  The steps' own ``step_ms`` sum is the run's
    elapsed time, so on a trace with one request it must equal that request's
    ``e2e_ms``, and the sum of its prefill steps must equal its ``prefill_ms``.
    On a trace with several requests the run ends when the last one does, so the
    sum must equal the largest ``e2e_ms`` it reports -- the prefill total is
    shared in a batch and has no per-request witness, so it is not compared
    there.  Bounds are 1 ms or 0.2% of the compared value, because the writer
    keeps a fixed number of decimals.

    ``tlreq_counts`` is [trace(s) read, claim(s) recomputed, claim(s) the
    timeline and the requests disagree on].
    """
    tlreq_counts = tlreq_counts if tlreq_counts is not None else []
    tlreq_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(raw, name)
        records = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        records.append(item)
        except OSError:
            continue
        requests = [r for r in records if r.get("type") == "request"]
        steps = []
        for record in records:
            if record.get("type") != "steps":
                continue
            kept = record.get("steps")
            if isinstance(kept, list):
                steps.extend(x for x in kept if isinstance(x, dict))
        if not requests or not steps:
            continue
        timed = [(float(x["step_ms"]), bool(x.get("is_prefill")))
                 for x in steps
                 if isinstance(x.get("step_ms"), (int, float))
                 and not isinstance(x.get("step_ms"), bool)]
        if not timed:
            continue
        e2e = [float(r["e2e_ms"]) for r in requests
               if isinstance(r.get("e2e_ms"), (int, float))
               and not isinstance(r.get("e2e_ms"), bool)]
        if not e2e:
            continue
        tlreq_counts[0] += 1
        problems, claims = [], 0
        total = sum(ms for ms, _ in timed)
        if len(requests) == 1:
            claims += 1
            want = e2e[0]
            if abs(total - want) > max(1.0, abs(want) * 2e-3):
                problems.append("the timeline's steps add to %.2f ms but the trace's only "
                                "request reports e2e_ms=%r" % (total, requests[0].get("e2e_ms")))
            prefill_ms = requests[0].get("prefill_ms")
            if isinstance(prefill_ms, (int, float)) and not isinstance(prefill_ms, bool):
                claims += 1
                prefill = sum(ms for ms, is_prefill in timed if is_prefill)
                if abs(prefill - float(prefill_ms)) > max(1.0, abs(float(prefill_ms)) * 2e-3):
                    problems.append("the timeline's prefill steps add to %.2f ms but the "
                                    "request reports prefill_ms=%r" % (prefill, prefill_ms))
        else:
            claims += 1
            want = max(e2e)
            if abs(total - want) > max(1.0, abs(want) * 2e-3):
                problems.append("the timeline's steps add to %.2f ms but the last of the "
                                "%d requests finishes at %.2f ms" % (total, len(requests), want))
        tlreq_counts[1] += claims
        if not problems:
            continue
        tlreq_counts[2] += len(problems)
        add(rep, "raw", "WARN", "A188-timeline-request-closure",
            "benchmarks/results/raw/%s carries a step timeline and a request table that "
            "describe different runs -- %s; the two tables are read side by side, so a "
            "timeline that is not the run its requests report publishes a time the engine "
            "never spent -- the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"steps"'))


_A189_NAMES = (
    # S<scenario>_B<batch>_L<prompt>_out<out>_T<threads>_r<repeat>
    (re.compile(r"^S(\d+)_B(\d+)_L(\d+)_out(\d+)_T(\d+)_r(\d+)$"),
     (("scenario", lambda g: "S" + g[0]), ("batch", lambda g: int(g[1])),
      ("prompt_len", lambda g: int(g[2])), ("output_len", lambda g: int(g[3])),
      ("threads", lambda g: int(g[4])))),
    # S<scenario><variant>_B<batch>_L<prompt>_out<out>_T<threads>_r<repeat>
    (re.compile(r"^S(\d+)([A-Za-z]*)_B(\d+)_L(\d+)_out(\d+)_T(\d+)_r(\d+)$"),
     (("scenario", lambda g: "S" + g[0] + g[1]), ("batch", lambda g: int(g[2])),
      ("prompt_len", lambda g: int(g[3])), ("output_len", lambda g: int(g[4])),
      ("threads", lambda g: int(g[5])))),
    # S<scenario>_C<concurrency>
    (re.compile(r"^S(\d+)_C(\d+)$"),
     (("scenario", lambda g: "S" + g[0]), ("batch", lambda g: int(g[1])))),
)


def check_trace_filename(rep, paths, tracename_counts=None):
    """A189: a trace file's name must be the configuration it reports.

    ``benchmarks/results/raw/<name>.jsonl`` encodes the run in the file name --
    ``S1_B8_L128_out32_T16_r0`` is scenario 1, batch 8, 128 prompt tokens, 32
    output tokens, 16 threads, repeat 0 -- and every table, page and comparison
    that cites a trace names it by that file.  Nothing re-read the name against
    the summary inside it, so a renamed file, a copied run or a hand-written
    filename leaves a table row whose label describes a configuration the run
    never used; the summary stays correct and the citation becomes wrong.

    A189 parses the name with the two shapes the archive uses and compares each
    field it encodes with the summary's own value.  A name that matches neither
    shape, or a file with no summary, is skipped rather than accused -- the
    naming convention is the writer's, not the archive's contract.

    ``tracename_counts`` is [trace(s) read, field(s) compared, field(s) the name
    and the summary disagree on].
    """
    tracename_counts = tracename_counts if tracename_counts is not None else []
    tracename_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        stem = name[:-len(".jsonl")]
        parsed = None
        for pattern, fields in _A189_NAMES:
            match = pattern.match(stem)
            if match:
                parsed = (match.groups(), fields)
                break
        if parsed is None:
            continue
        path = os.path.join(raw, name)
        summary = None
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict) and item.get("type") == "summary":
                        summary = item
                        break
        except OSError:
            continue
        if not isinstance(summary, dict):
            continue
        groups, fields = parsed
        tracename_counts[0] += 1
        problems, claims = [], 0
        for key, build in fields:
            try:
                want = build(groups)
            except (TypeError, ValueError, IndexError):
                continue
            claims += 1
            if summary.get(key) != want:
                problems.append("the name says %s=%r but its summary reports %r"
                                % (key, want, summary.get(key)))
        tracename_counts[1] += claims
        if not problems:
            continue
        tracename_counts[2] += len(problems)
        add(rep, "raw", "WARN", "A189-trace-filename",
            "benchmarks/results/raw/%s is named for a configuration its own summary does "
            "not report -- %s; every table that cites this run cites it by this name, so a "
            "label that is not the run leaves the citation describing a configuration the "
            "engine never ran -- the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"summary"'))


def check_trace_contract(rep, paths, tracecontract_counts=None):
    """A190: a published trace must report the environment the release pins.

    Every ``summary`` record in ``benchmarks/results/raw/*.jsonl`` names the
    ``model``, the ``dtype`` and the ``device`` it was measured on, and the
    release pins all three in the ``contract`` block of every version manifest.
    Nothing compared the two: the contract is what makes a trace's number
    admissible -- the precision floor forbids a lower dtype, and a rate measured
    on another model is not this release's rate -- yet a trace could be recorded
    at bf16 or against a different checkpoint and its published number would read
    exactly like a contract run.

    A190 reads the contract from the manifest of the version ``index.json`` calls
    ``latest`` and requires each trace's ``model`` and ``dtype`` to equal it and
    its ``device`` to name the same device family (``cpu`` also admits the
    ``cpu+http`` transport label).  A repo with no version snapshot, no contract,
    or a trace missing the field is skipped; ``threads`` is not compared, because
    the trace grid varies it on purpose.

    ``tracecontract_counts`` is [trace(s) read, field(s) compared, field(s) the
    contract and the trace disagree on].
    """
    tracecontract_counts = tracecontract_counts if tracecontract_counts is not None else []
    tracecontract_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    base = os.path.join(repo, "benchmarks", "results")
    index_path = os.path.join(base, "versions", "index.json")
    contract = None
    try:
        with open(index_path, encoding="utf-8") as f:
            index = json.load(f)
        latest = index.get("latest") if isinstance(index, dict) else None
        if isinstance(latest, str) and latest:
            with open(os.path.join(base, "versions", latest, "manifest.json"),
                      encoding="utf-8") as f:
                contract = (json.load(f) or {}).get("contract")
    except (OSError, ValueError):
        return
    if not isinstance(contract, dict):
        return
    model, dtype, device = (contract.get("model"), contract.get("dtype"),
                            contract.get("device"))
    if not all(isinstance(v, str) and v for v in (model, dtype, device)):
        return
    raw = os.path.join(base, "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(raw, name)
        summary = None
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict) and item.get("type") == "summary":
                        summary = item
                        break
        except OSError:
            continue
        if not isinstance(summary, dict):
            continue
        tracecontract_counts[0] += 1
        problems, claims = [], 0
        for key, want in (("model", model), ("dtype", dtype)):
            stated = summary.get(key)
            if not isinstance(stated, str) or not stated:
                continue
            claims += 1
            if stated != want:
                problems.append("its summary reports %s=%r but the release contract pins %r"
                                % (key, stated, want))
        stated = summary.get("device")
        if isinstance(stated, str) and stated:
            claims += 1
            if stated != device and not stated.startswith(device + "+"):
                problems.append("its summary reports device=%r but the release contract pins "
                                "%r" % (stated, device))
        tracecontract_counts[1] += claims
        if not problems:
            continue
        tracecontract_counts[2] += len(problems)
        add(rep, "raw", "WARN", "A190-trace-contract",
            "benchmarks/results/raw/%s publishes a number measured off the release's pinned "
            "environment -- %s; the contract is what makes the number admissible, so a trace "
            "outside it publishes a rate this release cannot claim -- the drift stays advisory"
            % (name, "; ".join(problems[:4])),
            path, loc(path, '"summary"'))


_A191_REPEAT = re.compile(r"^(.*)_r(\d+)$")


def check_trace_repetitions(rep, paths, tracereps_counts=None):
    """A191: a trace's declared repetition count must be the repeats it has.

    The trace grid names its runs ``<cell>_r<k>`` and each summary carries
    ``reps``, the number of repetitions the cell was run for.  A mean over a cell
    is only as trustworthy as the repetitions behind it, and both the filename
    and ``reps`` are the only evidence a reader has that a cell was run more than
    once: nothing compared them, so a cell that kept two files but declares four
    repetitions, or lost one and still claims two, reads as a replicated
    measurement while resting on a single run.

    A191 groups the archived trace names by their ``<cell>`` prefix and requires
    each summary's ``reps`` to equal the number of files in its own cell.  A name
    without the ``_r<k>`` suffix, a cell of one file, and a summary without a
    numeric ``reps`` are skipped -- the archive holds transport runs (``S9_*``)
    that the grid does not describe.

    ``tracereps_counts`` is [trace(s) read, cell(s) compared, cell(s) whose
    declared repetition count is not the number of its runs].
    """
    tracereps_counts = tracereps_counts if tracereps_counts is not None else []
    tracereps_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    cells = {}
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        match = _A191_REPEAT.match(name[:-len(".jsonl")])
        if match:
            cells.setdefault(match.group(1), []).append(name)
    if not cells:
        return
    for cell in sorted(cells):
        names = cells[cell]
        if len(names) < 2:
            continue
        for name in names:
            path = os.path.join(raw, name)
            summary = None
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            item = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(item, dict) and item.get("type") == "summary":
                            summary = item
                            break
            except OSError:
                continue
            if not isinstance(summary, dict):
                continue
            reps = summary.get("reps")
            if not isinstance(reps, int) or isinstance(reps, bool):
                continue
            tracereps_counts[0] += 1
            tracereps_counts[1] += 1
            if reps != len(names):
                tracereps_counts[2] += 1
                add(rep, "raw", "WARN", "A191-trace-repetitions",
                    "benchmarks/results/raw/%s declares reps=%r but its cell %r holds %d "
                    "trace(s); a cell whose repetition count is not the number of runs it "
                    "kept is a mean standing on fewer measurements than it claims -- the "
                    "drift stays advisory"
                    % (name, reps, cell, len(names)),
                    path, loc(path, '"reps"'))


_A192_ACCEPTED = re.compile(r"accepted / 总轮次：\*\*(\d+) / (\d+)\*\*")
_A192_LATEST = re.compile(r"最近 accepted：`([^`]+)`，perf_index \*\*([\d.]+)\*\*")


def check_trend_summary(rep, paths, trendsum_counts=None):
    """A192: the trend page's headline must be the table it prints.

    ``benchmarks/results/PERF_TREND.md`` opens with four headline claims -- how
    many cycles were accepted out of how many ran, which cycle was the latest
    accepted one and what perf_index it carried -- and then prints one table row
    per ledger entry.  The prose is what a reader quotes; the table is what the
    archive can check.  Nothing re-read them against each other, so a page whose
    headline kept an old count, or named a cycle the table shows as rejected,
    would read as a summary of a different archive.

    A192 re-derives the headline from the page's own rows: the accepted count and
    total must be the row counts, the latest accepted run_id must be the last
    accepted row's, and its perf_index must be that row's to three decimals.  It
    also requires the row count to equal the number of ledger entries, so a page
    that stopped absorbing new cycles is visible.  A page without the headline,
    or without a table, is skipped.

    ``trendsum_counts`` is [page(s) read, claim(s) recomputed, claim(s) the
    headline and the table disagree on].
    """
    trendsum_counts = trendsum_counts if trendsum_counts is not None else []
    trendsum_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    page = os.path.join(repo, "benchmarks", "results", "PERF_TREND.md")
    if not os.path.isfile(page):
        return
    try:
        with open(page, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return
    head = "\n".join(lines[:12])
    accepted_m = _A192_ACCEPTED.search(head)
    latest_m = _A192_LATEST.search(head)
    rows = []
    for line in lines:
        if not line.startswith("| ") or line.startswith("| #") or line.startswith("| ---"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 7:
            continue
        rows.append(cells)
    if not rows or not accepted_m:
        return
    trendsum_counts[0] += 1
    accepted_rows = [r for r in rows if r[4] == "accepted"]
    ledger_rows = [n for n in os.listdir(root) if n.endswith(".json")]
    problems = []
    claims = 0
    claims += 1
    if (int(accepted_m.group(1)), int(accepted_m.group(2))) != (len(accepted_rows), len(rows)):
        problems.append("headline says %s accepted of %s cycles but the table prints %d of %d"
                        % (accepted_m.group(1), accepted_m.group(2), len(accepted_rows), len(rows)))
    claims += 1
    if len(rows) != len(ledger_rows):
        problems.append("table prints %d row(s) but the ledger holds %d entr(ies)"
                        % (len(rows), len(ledger_rows)))
    if latest_m and accepted_rows:
        last = accepted_rows[-1]
        claims += 1
        if last[2].strip("`") != latest_m.group(1):
            problems.append("headline names `%s` as the latest accepted cycle but the last "
                            "accepted row is `%s`" % (latest_m.group(1), last[2].strip("`")))
        claims += 1
        try:
            row_perf = float(last[5])
            head_perf = float(latest_m.group(2))
        except ValueError:
            row_perf = head_perf = None
        if row_perf is not None and abs(row_perf - head_perf) > 0.0006:
            problems.append("headline gives perf_index %s for that cycle but its row gives %s"
                            % (latest_m.group(2), last[5]))
    trendsum_counts[1] += claims
    if problems:
        trendsum_counts[2] += 1
        add(rep, "doc", "WARN", "A192-trend-summary",
            "benchmarks/results/PERF_TREND.md headline and its own table disagree: %s; the "
            "page would read as a summary of a different archive and the drift stays advisory"
            % "; ".join(problems), page, 1)


A194_FRACTIONS = ("cpu_util", "kv_usage_peak")


def check_trace_fraction_range(rep, paths, tracefrac_counts=None):
    """A194: a trace's utilisation numbers must be fractions of the machine.

    A trace summary reports two utilisation figures beside its throughput:
    ``cpu_util`` (how much of the allocated CPU the run actually held) and
    ``kv_usage_peak`` (the high-water mark of the paged KV cache).  Both are
    fractions of a whole, and the dashboard tiles and the report read them as
    such.  A185 recomputes the throughput figures and the percentiles from the
    trace's own records, A189 and A190 read its name and its environment, but
    nothing asks whether the two fractions are fractions -- a run that stored
    ``cpu_util`` as a percentage (480.0) or a KV mark above its own budget (3.2)
    would print a resource tile several times the machine and read as a busy
    measurement rather than as a broken one.

    A194 requires each stored value to be a finite number inside the closed unit
    interval.  A field the summary does not carry, or carries as ``null``, is
    skipped: the transport runs (``S9_*``) keep no KV mark.

    ``tracefrac_counts`` is [trace(s) read, field(s) compared, field(s) outside
    the unit interval].
    """
    tracefrac_counts = tracefrac_counts if tracefrac_counts is not None else []
    tracefrac_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    raw = os.path.join(repo, "benchmarks", "results", "raw")
    if not os.path.isdir(raw):
        return
    for name in sorted(os.listdir(raw)):
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(raw, name)
        summary = None
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict) and item.get("type") == "summary":
                        summary = item
                        break
        except OSError:
            continue
        if not isinstance(summary, dict):
            continue
        tracefrac_counts[0] += 1
        for field in A194_FRACTIONS:
            value = summary.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if value != value or value in (float("inf"), float("-inf")):
                continue
            tracefrac_counts[1] += 1
            if value < 0.0 or value > 1.0:
                tracefrac_counts[2] += 1
                add(rep, "raw", "WARN", "A194-trace-fraction",
                    "benchmarks/results/raw/%s reports %s=%r, which is not a fraction of the "
                    "machine (cpu_util and kv_usage_peak are stored as fractions of the whole, "
                    "not percentages or multiples), so the resource figure is not a utilisation "
                    "and the drift stays advisory" % (name, field, value),
                    path, loc(path, '\"%s\"' % field))


A195_GATE_FIELDS = ("cpu_count", "python_version", "torch_version", "platform")


def check_machine_envelope(rep, paths, envelope_counts=None):
    """A195: the archive states the machine it ran on in three places, uncompared.

    ``benchmarks/results/env.json`` and ``benchmarks/results/hw.json`` are both
    snapshots of the host the numbers were taken on -- env.json records the CPU
    count, the interpreter and torch builds and the kernel line; hw.json records
    the same logical CPU count and torch thread count beside its micro-benchmarks
    -- and every gate's ``provenance`` block repeats the CPU count, the two
    versions and the platform line for its own run.  A88 re-renders the report
    from these files as *inputs*, A168 compares a gate's provenance with its own
    ledger row and A71 reads the device tag out of ``torch_version``, but no arm
    ever asks whether the three records describe the same machine.  A host swap
    (a re-probe on a bigger box) or a wheel upgrade between snapshots would leave
    every document internally coherent and the archive claiming one machine while
    its evidence came from another.

    The arm requires env.json's ``cpus.logical`` and ``threads.torch`` to equal
    hw.json's ``logical_cpus`` and ``torch_threads``, and each gate provenance
    block's ``cpu_count``/``python_version``/``torch_version`` to equal the
    env.json values with its ``platform`` beginning ``Linux-<env kernel>-``.  A
    document that does not exist, or a provenance block the pre-provenance era
    never wrote, is skipped rather than accused, and a later run on a different
    machine is exactly the drift this arm is meant to surface -- both records are
    immutable snapshots, so the drift stays advisory.

    ``envelope_counts`` is [block(s) read, claim(s) compared, drifted].
    """
    envelope_counts = envelope_counts if envelope_counts is not None else []
    envelope_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    results = os.path.join(repo, "benchmarks", "results")
    env_path = os.path.join(results, "env.json")
    hw_path = os.path.join(results, "hw.json")

    def load(path):
        if not os.path.isfile(path):
            return None
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    env = load(env_path)
    hw = load(hw_path)
    if env is None:
        return
    cpus = env.get("cpus") if isinstance(env.get("cpus"), dict) else {}
    threads = env.get("threads") if isinstance(env.get("threads"), dict) else {}
    logical = cpus.get("logical")
    torch_threads = threads.get("torch")
    kernel = env.get("kernel")

    if hw is not None:
        envelope_counts[0] += 1
        pairs = (("logical_cpus", logical, "cpus.logical"),
                 ("torch_threads", torch_threads, "threads.torch"))
        problems = []
        for field, want, label in pairs:
            got = hw.get(field)
            if isinstance(want, bool) or isinstance(got, bool) or not num(want) or not num(got):
                continue
            envelope_counts[1] += 1
            if got == want:
                continue
            envelope_counts[2] += 1
            problems.append("hw.json %s=%r, env.json %s=%r" % (field, got, label, want))
        if problems:
            add(rep, "results", "WARN", "A195-machine-envelope",
                "benchmarks/results/hw.json and env.json are two snapshots of the same host and "
                "disagree on it: %s; the micro-benchmark figures and the venv record the archive "
                "prints come from a machine whose own description is not one machine, so the "
                "envelope is advisory" % "; ".join(problems),
                hw_path, loc(hw_path, '"%s"' % problems[0].split("=")[0].split()[-1]))

    gates = os.path.join(results, "gates")
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        path = os.path.join(gates, name, "comparison.json")
        if not os.path.isfile(path):
            continue
        data = load(path)
        if data is None:
            continue
        provenance = data.get("provenance")
        if not isinstance(provenance, dict):
            continue
        envelope_counts[0] += 1
        problems = []
        for field in A195_GATE_FIELDS:
            want = {"cpu_count": logical, "python_version": env.get("python"),
                    "torch_version": env.get("torch")}.get(field)
            got = provenance.get(field)
            if field == "platform":
                if not isinstance(got, str) or not isinstance(kernel, str) or not kernel:
                    continue
                envelope_counts[1] += 1
                if got.startswith("Linux-" + kernel + "-"):
                    continue
                envelope_counts[2] += 1
                problems.append("platform=%r does not begin 'Linux-%s-'" % (got, kernel))
                continue
            if field in ("python_version", "torch_version"):
                if not isinstance(got, str) or not isinstance(want, str):
                    continue
            elif isinstance(want, bool) or isinstance(got, bool) or not num(want) or not num(got):
                continue
            envelope_counts[1] += 1
            if got == want:
                continue
            envelope_counts[2] += 1
            problems.append("%s=%r, env.json says %r" % (field, got, want))
        if problems:
            add(rep, name, "WARN", "A195-machine-envelope",
                "%s: %s; the gate's provenance says which machine produced the numbers and "
                "env.json says which machine the archive describes -- A71 reads the wheel tag, "
                "A168 matches the block to its own ledger row, and nothing compared either with "
                "the environment snapshot, so a run from a different host or interpreter would "
                "read as the same machine; both records are immutable, so the drift stays "
                "advisory" % (name, "; ".join(problems)),
                path, loc(path, '"provenance"'))


def check_env_geometry(rep, paths, envgeo_counts=None):
    """A196: env.json's own geometry must close.

    ``benchmarks/results/env.json`` is the archive's record of the box the
    numbers were taken on: a CPU block (``physical``/``logical``/``affinity``)
    and a KV-cache block (``block_size``/``num_blocks``/``tokens_capacity``).
    A195 compares that document with hw.json and the gate witnesses, and A88
    renders the report from it, but no arm asks whether the document's own
    numbers are consistent with each other.  A snapshot that claims more
    affinities than logical CPUs, more physical cores than logical ones, or a
    token capacity that is not its block size times its block count would still
    be quoted by every downstream consumer as the machine's description.

    The arm recomputes three closures from env.json alone: ``physical <=
    logical``, ``affinity <= logical``, and ``tokens_capacity == block_size *
    num_blocks``.  A field the document omits, or carries as a non-number, is
    skipped rather than accused.  The snapshot is immutable, so the drift stays
    advisory.

    ``envgeo_counts`` is [document(s) read, value(s) recomputed, incoherent].
    """
    envgeo_counts = envgeo_counts if envgeo_counts is not None else []
    envgeo_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    path = os.path.join(repo, "benchmarks", "results", "env.json")
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    envgeo_counts[0] += 1
    cpus = data.get("cpus") if isinstance(data.get("cpus"), dict) else {}
    extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
    kvcache = extra.get("kvcache") if isinstance(extra.get("kvcache"), dict) else {}
    problems = []
    logical = cpus.get("logical")
    for field, label in (("physical", "physical cores"), ("affinity", "affinity")):
        value = cpus.get(field)
        if not num(logical) or not num(value) or isinstance(logical, bool) or isinstance(value, bool):
            continue
        envgeo_counts[1] += 1
        if value <= logical:
            continue
        envgeo_counts[2] += 1
        problems.append("%s=%r above logical=%r" % (label, value, logical))
    block_size = kvcache.get("block_size")
    num_blocks = kvcache.get("num_blocks")
    capacity = kvcache.get("tokens_capacity")
    if (num(block_size) and num(num_blocks) and num(capacity)
            and not isinstance(block_size, bool) and not isinstance(num_blocks, bool)
            and not isinstance(capacity, bool)):
        envgeo_counts[1] += 1
        if int(block_size) * int(num_blocks) != int(capacity):
            envgeo_counts[2] += 1
            problems.append("tokens_capacity=%r is not block_size %r x num_blocks %r = %d"
                            % (capacity, block_size, num_blocks, int(block_size) * int(num_blocks)))
    if not problems:
        return
    add(rep, "results", "WARN", "A196-env-geometry",
        "benchmarks/results/env.json states a host whose own numbers do not close: %s; the "
        "snapshot is quoted as the machine's description by the report, the dashboard and A195, so "
        "a geometry that contradicts itself describes a host that cannot exist -- the document is "
        "immutable, so the drift stays advisory" % "; ".join(problems),
        path, loc(path, '"cpus"' if "logical" in problems[0] else '"kvcache"'))


A197_DOCSTRING = re.compile(r'^\s*"""A(\d{2,3})[: ]')
A197_LABEL = re.compile(r'["\'](A\d{2,3})-[A-Za-z0-9-]+["\']')


def check_test_docstring_arm(rep, paths, testdoc_counts=None):
    """A197: a test file names the arm it covers, and that arm must exist.

    Every ``tests/test_check_evidence_*.py`` opens with a one-line docstring
    naming the arm it was written for -- ``A194: a trace's utilisation figures
    must be fractions of the machine``.  That claim is the reader's
    only pointer from a test file back to the check it pins, and no arm re-reads
    it: a rename that moves an arm to a new id in ``scripts/check_evidence.py``
    and in the test's own assertions leaves the docstring pointing at an id the
    checker can no longer emit, so the suite is catalogued under an arm that does
    not exist.

    The arm collects every check label the checker's ``add(...)`` calls can
    produce, then requires each test file whose docstring declares an arm id to
    name one of them.  A file whose opening line does not declare a single arm id
    (the scan-scope test covers A8/A9 together) is skipped rather than accused,
    and a missing ``tests/`` or checker is a silent skip, so the archive stays
    portable.

    ``testdoc_counts`` is [file(s) read, arm id(s) resolved, unresolved].
    """
    testdoc_counts = testdoc_counts if testdoc_counts is not None else []
    testdoc_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    tests = os.path.join(repo, "tests")
    checker = os.path.join(repo, "scripts", "check_evidence.py")
    if not os.path.isdir(tests) or not os.path.isfile(checker):
        return
    try:
        with open(checker, encoding="utf-8") as f:
            source = f.read()
    except OSError:
        return
    known = set(A197_LABEL.findall(source))
    if not known:
        return
    for name in sorted(os.listdir(tests)):
        if not name.startswith("test_check_evidence_") or not name.endswith(".py"):
            continue
        path = os.path.join(tests, name)
        try:
            with open(path, encoding="utf-8") as f:
                first = f.readline()
        except OSError:
            continue
        found = A197_DOCSTRING.match(first)
        if not found:
            continue
        testdoc_counts[0] += 1
        arm = "A" + found.group(1)
        if arm in known:
            testdoc_counts[1] += 1
            continue
        testdoc_counts[2] += 1
        add(rep, "tests", "WARN", "A197-test-docstring-arm",
            "tests/%s opens by naming %s, but scripts/check_evidence.py emits no check under that "
            "id; the docstring is the reader's only pointer from the test back to the arm it pins, "
            "so a renamed arm leaves the suite catalogued under an id the checker can no longer "
            "produce -- the test file and the checker are both immutable, so the drift stays "
            "advisory" % (name, arm), path, 1)


def check_basis_citations(rep, paths, basiscit_counts=None):
    """A113: the ledger rows a gate artifact cites must exist in the archive.

    A ``no_gate.json`` explains its ``b8_tok_s`` with ``b8_basis``, and that prose
    names the row the number came from (``ledger/132037.json``, ``row 033005``).
    Nothing reads those names: A6 resolves the paths a row lists in
    ``changed_files``/``gate_artifact``, and A10 walks a row to its artifact, but
    the citation inside the artifact's own prose is a string no checker opened, so
    a row renamed or pruned after the fact leaves a B8 whose stated provenance
    cannot be opened -- and the artifact still reads as evidence.  This arm
    resolves every six-digit row id a ``no_gate.json``'s ``b8_basis`` names.
    Only names of rows are claims here, not the numbers quoted beside them: the
    prose sometimes quotes the median of a side's samples rather than the
    ``primary_tok_s`` the label beside it names, so a numeric comparison would
    need each writer's convention first (measured: 21 of 363 bases quote a value
    a naive path read rejects).
    """
    basiscit_counts = basiscit_counts if basiscit_counts is not None else []
    basiscit_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    ledger = os.path.join(repo, 'benchmarks', 'ledger')
    if not (os.path.isdir(gates) and os.path.isdir(ledger)):
        return
    seen = set()
    for name in sorted(os.listdir(gates)):
        artifact = os.path.join(gates, name, 'no_gate.json')
        if not os.path.isfile(artifact):
            continue
        try:
            with open(artifact, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        basis = data.get('b8_basis')
        if not isinstance(basis, str) or not basis:
            continue
        for cited in A113_BASIS.findall(basis):
            basiscit_counts[0] += 1
            if os.path.isfile(os.path.join(ledger, cited + '.json')):
                basiscit_counts[1] += 1
                continue
            basiscit_counts[2] += 1
            key = (name, cited)
            if key in seen:
                continue
            seen.add(key)
            add(rep, 'gates', 'WARN', 'A113-basis-citation',
                f'{name}/no_gate.json cites ledger/{cited}.json as the source of its B8, but that '
                f'row is not in the archive; the artifact states a provenance a reader cannot open',
                artifact)


def check_doc_gate_ids(rep, paths, docgid_counts=None):
    """A114: a document that points at ``gates/<id>/`` must point at a real cycle.

    The analyses and proposals under ``docs/`` send a reader to the gate directory
    that measured a number (``benchmarks/results/gates/142005/``).  A110 resolves
    the ``*.md`` names those documents cite and A111 the names in the decision
    documents, but a path that carries a *cycle id* is a different kind of
    reference: the directory is named by a six-digit run id, not by a file, and
    nothing resolved one.  A cycle id typed one digit off -- or cited after the
    directory was folded into another run -- leaves a reader at a path that was
    never there, with no checker saying so.  This arm resolves every six-digit
    gate id (optionally with the ``-rN`` rerun suffix) the docs cite.
    """
    docgid_counts = docgid_counts if docgid_counts is not None else []
    docgid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    docs = os.path.join(repo, 'docs')
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not (os.path.isdir(docs) and os.path.isdir(gates)):
        return
    for name in sorted(os.listdir(docs)):
        if not name.endswith('.md'):
            continue
        path = os.path.join(docs, name)
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError:
            continue
        for cited in sorted(set(A114_GATE_ID.findall(text))):
            docgid_counts[0] += 1
            if os.path.isdir(os.path.join(gates, cited)):
                docgid_counts[1] += 1
                continue
            docgid_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A114-doc-gate-id',
                f'{name} points a reader at gates/{cited}/, but no such gate directory is in the '
                f'archive; the analysis cites a measurement that cannot be opened', path)


def _a115_input_defaults(flow):
    """Map the ``workflow_dispatch`` input names to their declared defaults."""
    out = {}
    start = flow.find('\n    inputs:')
    if start < 0:
        return out
    block = flow[start + 1:]
    end = block.find('\npermissions:')
    if end > 0:
        block = block[:end]
    name = None
    for line in block.splitlines():
        head = re.match(r'^      ([A-Za-z_][\w-]*):\s*$', line)
        if head:
            name = head.group(1)
            continue
        hit = re.match(r'^        default:\s*"?([^"\n]+?)"?\s*$', line)
        if hit and name:
            out[name] = hit.group(1).strip()
    return out


def _a115_flag(call, flag):
    """Return the raw token ``--flag`` is given in a workflow gate call."""
    hit = re.search(r'--' + re.escape(flag) + r'(?:\s+("[^"]*"|\S+))?', call)
    if not hit:
        return None
    return hit.group(1)


def _a115_resolve(raw, inputs):
    """Resolve a ``${{ inputs.X }}`` token to that input's default."""
    if not raw:
        return None
    token = raw.strip().strip('"')
    if 'inputs.' in token:
        named = re.search(r'inputs\.(\w+)', token)
        if not named:
            return None
        return inputs.get(named.group(1))
    return token


def check_workflow_gate_settings(rep, paths, wfset_counts=None):
    """A115: the gate the CI workflow dispatches must carry the gate's settings.

    ``.github/workflows/perf-gate.yml`` is the only automated path that stamps a
    real gate, and every value it hands ``scripts/run_gate.py`` lives in that
    file: ``--reps 1``, ``--rounds "${{ inputs.rounds }}"`` and
    ``--min-perf-index "${{ inputs.min_perf_index }}"``.  The ``rounds`` input
    defaults to ``"2"`` while ``scripts/run_gate.py`` defaults ``--rounds`` to 4
    and the four-round contract lives in ``docs/RELEASE_STANDARD.md``, so a
    dispatch that leaves the field alone records a gate no release may land on.
    A103/A105/A106/A107 re-read the documents and the tool, but nothing read the
    workflow -- the artifact that actually decides what a dispatched run
    measures.  This arm binds each dispatched value to the tool's own default and
    to the command the release standard prints, and requires each input the
    command interpolates to reach the command line.
    """
    wfset_counts = wfset_counts if wfset_counts is not None else []
    wfset_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    workflow = os.path.join(repo, A115_WF)
    doc = os.path.join(repo, A115_DOC)
    writer = os.path.join(repo, A115_GATE)
    if not (os.path.isfile(workflow) and os.path.isfile(doc) and os.path.isfile(writer)):
        return
    try:
        with open(workflow, encoding='utf-8') as f:
            flow = f.read()
        with open(doc, encoding='utf-8') as f:
            text = f.read()
        with open(writer, encoding='utf-8') as f:
            source = f.read()
    except OSError:
        return
    m = A115_CALL.search(flow)
    wfset_counts[0] += 1
    if not m:
        wfset_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
            f'{A115_WF} no longer dispatches scripts/run_gate.py, so the only automated gate '
            f'path cannot be compared with the gate it is meant to run', workflow)
        return
    call = m.group(1)
    inputs = _a115_input_defaults(flow)
    documented = A115_CALL.search(text)
    doc_call = documented.group(1) if documented else ''

    def gate_default(flag):
        hit = re.search(r'add_argument\("--' + re.escape(flag) + r'",[^)]*?default=([^,)\n]+)',
                        source)
        if not hit:
            return None
        return hit.group(1).strip().strip('"')

    def numeric(a, b):
        try:
            return float(a) == float(b)
        except (TypeError, ValueError):
            return False

    # Each dispatched value must equal the tool's own default.  ``rounds`` is
    # the one the workflow currently undercuts; the rest agree.
    for flag, label, input_name in (('rounds', 'rounds', 'rounds'),
                                    ('reps', 'reps', None),
                                    ('min-perf-index', 'min_perf_index', 'min_perf_index')):
        wfset_counts[0] += 1
        want = gate_default(flag)
        got = _a115_resolve(_a115_flag(call, flag), inputs)
        if want is None or got is None:
            wfset_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
                f'{A115_WF} and {A115_GATE} no longer both state {label}; the gate CI '
                f'dispatches cannot be compared with the gate the tool runs',
                workflow if got is None else writer)
            continue
        wfset_counts[1] += 1
        if numeric(got, want):
            continue
        wfset_counts[2] += 1
        stated = inputs.get(input_name) if input_name else None
        where = f' (its {input_name} input defaults to {stated!r})' if stated is not None else ''
        add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
            f'{A115_WF} dispatches {label}={got}{where}, but {A115_GATE} defaults --{flag} to '
            f'{want}; a dispatch that leaves the field alone records a gate under settings the '
            f'release contract does not land on', workflow)

    # The two inputs must actually reach the command line: an input an operator
    # can raise is worthless if the step hard-codes a literal instead.
    for flag, name in (('rounds', 'rounds'), ('min-perf-index', 'min_perf_index')):
        wfset_counts[0] += 1
        raw = _a115_flag(call, flag) or ''
        if 'inputs.' in raw and name in inputs:
            wfset_counts[1] += 1
            continue
        wfset_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
            f'{A115_WF} no longer interpolates its {name!r} input into --{flag}, so the value '
            f'an operator selects in the Actions page never reaches the gate command', workflow)

    wfset_counts[0] += 1
    if '--accuracy' in call and re.search(r'add_argument\("--accuracy"', source):
        wfset_counts[1] += 1
    else:
        wfset_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
            f'{A115_WF} no longer passes --accuracy, or {A115_GATE} no longer defines it, so a '
            f'dispatched gate would stamp no 12/12 accuracy measurement', workflow)

    # The reference and the model path the workflow measures against must be the
    # ones the release standard documents.
    for flag, label in (('baseline-ref', 'baseline ref'), ('model', 'model path')):
        wfset_counts[0] += 1
        want = _a115_flag(doc_call, flag)
        got = _a115_flag(call, flag)
        if want is None or got is None:
            wfset_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
                f'{A115_WF} and {A115_DOC} no longer both state --{flag}; the gate CI '
                f'dispatches cannot be compared with the command the standard prints',
                workflow if got is None else doc)
            continue
        wfset_counts[1] += 1
        if want.strip('"') == got.strip('"'):
            continue
        wfset_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A115-workflow-gate-setting',
            f'{A115_WF} runs the gate against {label} {got} while {A115_DOC} prints {want}; a '
            f'dispatched run would measure a different {label} than the release standard names',
            workflow)


def _a116_line_count(path, cache):
    if path in cache:
        return cache[path]
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            total = sum(1 for _ in f)
    except OSError:
        total = None
    cache[path] = total
    return total


def _a116_index(repo):
    """Map every file name under the code roots to the paths that carry it."""
    index = {}
    for root in A116_ROOTS:
        base = os.path.join(repo, root)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in sorted(dirnames) if d not in A116_SKIP]
            for name in sorted(filenames):
                index.setdefault(name, []).append(os.path.join(dirpath, name))
    return index


def check_code_line_citations(rep, paths, linec_counts=None):
    """A116: a document that quotes ``file.py:NNN`` must quote a line that exists.

    The analyses and proposals under ``docs/`` justify their claims by pointing at
    the code that implements them -- ``scripts/run_gate.py:243-248`` for the
    consistency rule, ``scripts/check_evidence.py:5998`` for a known disagreement.
    A110 resolves the ``*.md`` names documents cite and A114 the ``gates/<id>``
    directories, but a line number is a third kind of reference: it names a
    position inside a file, and nothing re-read the file to see that the position
    is still there.  Lines move on every refactor, so a citation can point past
    the end of the file it names -- or at a file that has since been renamed --
    while the document still reads as sourced.  This arm resolves each cited path
    (bare names are matched against the files of that name in the tree) and
    requires the cited line -- or the end of the cited range -- to exist.
    """
    linec_counts = linec_counts if linec_counts is not None else []
    linec_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    docs = os.path.join(repo, 'docs')
    if not os.path.isdir(docs):
        return
    files = sorted(glob.glob(os.path.join(docs, '*.md')))
    readme = os.path.join(repo, 'README.md')
    if os.path.isfile(readme):
        files.append(readme)
    index = None
    cache = {}
    for path in files:
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError:
            continue
        for hit in A116_REF.finditer(text):
            linec_counts[0] += 1
            cited, low, high = hit.group(1), int(hit.group(2)), hit.group(3)
            target = os.path.join(repo, cited)
            if os.path.isfile(target):
                targets = [target]
            else:
                if index is None:
                    index = _a116_index(repo)
                targets = index.get(os.path.basename(cited), [])
            if not targets:
                linec_counts[2] += 1
                add(rep, 'docs', 'WARN', 'A116-code-line-citation',
                    f'{os.path.basename(path)} cites {cited}:{low} as the code behind a claim, '
                    f'but no file named {os.path.basename(cited)} is in the tree', path)
                continue
            want = int(high) if high else low
            counts = [(name, _a116_line_count(name, cache)) for name in targets]
            if any(total is not None and total >= want for _, total in counts):
                linec_counts[1] += 1
                continue
            linec_counts[2] += 1
            shown = max((total or 0) for _, total in counts)
            add(rep, 'docs', 'WARN', 'A116-code-line-citation',
                f'{os.path.basename(path)} cites {cited}:{low}{"-" + high if high else ""} as '
                f'the code behind a claim, but the longest {os.path.basename(cited)} in the tree '
                f'has {shown} line(s); the citation points past the end of the file', path)


def _a117_norm(text):
    """Normalise a documented or code-side default to a comparable token."""
    value = str(text).strip().strip('`')
    value = re.sub(r'（[^）]*）$', '', value).strip()
    if value in ('无', 'None', 'none', 'null'):
        return 'none'
    if value.startswith('field(default_factory='):
        return 'none'
    if value in ('True', 'False'):
        return value.lower()
    try:
        return repr(float(value))
    except ValueError:
        return value


def check_documented_defaults(rep, paths, dflt_counts=None):
    """A117: a default a document states must equal the default the code has.

    ``README.md`` publishes the sampling knobs as a table with a ``默认`` column
    -- ``max_tokens`` 64, ``top_k`` -1, ``skip_special_tokens`` True -- and the
    same page states the benchmark harness's ``--reps`` default and its
    ``10 个场景（S0–S9）``.  Those are claims about code, not prose: when a dataclass
    or an ``add_argument`` changes, the table keeps advertising the old value and
    every reader configures the server from a number that is no longer true.  No
    arm compared them.  This arm normalises each documented default and each
    code-side default (``SamplingParams`` fields, the API's ``default_max_tokens``,
    ``--reps``, the ``SCENARIOS`` table) to one token and requires them to agree.
    """
    dflt_counts = dflt_counts if dflt_counts is not None else []
    dflt_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    readme = os.path.join(repo, A117_README)
    sampling = os.path.join(repo, A117_SAMPLING)
    if not (os.path.isfile(readme) and os.path.isfile(sampling)):
        return
    try:
        with open(readme, encoding='utf-8') as f:
            text = f.read()
        with open(sampling, encoding='utf-8') as f:
            params = f.read()
    except OSError:
        return
    code = {}
    for hit in A117_FIELD.finditer(params):
        code[hit.group(1)] = _a117_norm(hit.group(2))
    for hit in A117_ROW.finditer(text):
        name = hit.group(1)
        if name not in code:
            continue
        dflt_counts[0] += 1
        stated = _a117_norm(hit.group(2))
        if stated == code[name]:
            dflt_counts[1] += 1
            continue
        dflt_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A117-documented-default',
            f'{A117_README} documents {name} as {hit.group(2).strip()}, but '
            f'{A117_SAMPLING} defaults it to {code[name]}; a reader configures the server '
            f'from a number the code no longer uses', readme)

    # The API-level default the max_tokens row names in parentheses.
    api = A117_API.search(text)
    if api:
        dflt_counts[0] += 1
        server = os.path.join(repo, A117_SERVER)
        stated = api.group(1)
        want = None
        if os.path.isfile(server):
            try:
                with open(server, encoding='utf-8') as f:
                    want = re.search(r'default_max_tokens: int = (\d+)', f.read())
            except OSError:
                want = None
        if want and want.group(1) == stated:
            dflt_counts[1] += 1
        else:
            dflt_counts[2] += 1
            shown = want.group(1) if want else 'no default_max_tokens'
            add(rep, 'docs', 'WARN', 'A117-documented-default',
                f'{A117_README} says the API default max_tokens is {stated}, but '
                f'{A117_SERVER} declares {shown}; the two server entry points would answer '
                f'with a different cap than the page advertises', readme)

    # ``n`` is API-only, so its default lives in the request schema.
    row_n = re.search(r'(?m)^\|\s*`n`（[^）]*）\s*\|\s*(\d+)\s*\|', text)
    if row_n:
        dflt_counts[0] += 1
        proto = os.path.join(repo, A117_PROTOCOL)
        want = None
        if os.path.isfile(proto):
            try:
                with open(proto, encoding='utf-8') as f:
                    want = A117_N.search(f.read())
            except OSError:
                want = None
        if want and want.group(1) == row_n.group(1):
            dflt_counts[1] += 1
        else:
            dflt_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A117-documented-default',
                f'{A117_README} documents n as {row_n.group(1)}, but {A117_PROTOCOL} '
                f'declares n default {want.group(1) if want else "nothing"}', readme)

    # The benchmark harness's repetition default.
    stated = A117_REPS.search(text)
    bench = os.path.join(repo, A117_BENCH)
    if stated and os.path.isfile(bench):
        dflt_counts[0] += 1
        try:
            with open(bench, encoding='utf-8') as f:
                want = A117_BENCH_REPS.search(f.read())
        except OSError:
            want = None
        if want and want.group(1) == stated.group(1):
            dflt_counts[1] += 1
        else:
            dflt_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A117-documented-default',
                f'{A117_README} documents --reps as defaulting to {stated.group(1)}, but '
                f'{A117_BENCH} defaults it to {want.group(1) if want else "nothing"}; a '
                f'reader sizing a run from the page gets a different repetition count',
                readme)

    # The harness's scenario count and span.
    bench = os.path.join(repo, A117_BENCH)
    if os.path.isfile(bench):
        try:
            with open(bench, encoding='utf-8') as f:
                source = f.read()
        except OSError:
            source = ''
        block = re.search(r'SCENARIOS = \{(.*?)\n\}', source, re.S)
        keys = re.findall(r'"(S\d+)"\s*:', block.group(1)) if block else []
        for hit in A117_SCEN.finditer(text):
            dflt_counts[0] += 1
            stated, top = int(hit.group(1)), hit.group(2)
            if not keys:
                dflt_counts[2] += 1
                add(rep, 'docs', 'WARN', 'A117-documented-default',
                    f'{A117_README} states {stated} scenarios up to S{top}, but '
                    f'{A117_BENCH} no longer states a SCENARIOS table', readme)
                continue
            span = f'S{top}' in keys and 'S0' in keys
            if stated == len(keys) and span:
                dflt_counts[1] += 1
                continue
            dflt_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A117-documented-default',
                f'{A117_README} states {stated} scenarios (S0-S{top}), but {A117_BENCH} '
                f'declares {len(keys)} ({", ".join(keys)}); the harness map advertises a '
                f'scenario set the page does not describe', readme)


def check_readme_references(rep, paths, rref_counts=None):
    """A118: the commands and file paths README publishes must still resolve.

    ``README.md`` is the page a new reader follows: it prints the harness command
    with ``--max-len 4096 --reps 1 --fresh``, the server start line, and a table
    of files.  A100/A101/A102 re-read the commands in ``docs/`` but never the
    README's, so a flag renamed in ``bench_cpu.py`` or a module that moved leaves
    the first command anyone copies failing; the file table can name a path that
    no longer exists.  This arm resolves every script/module the README invokes,
    checks each ``--flag`` against that script's ``add_argument`` calls, and
    requires every file the table names to exist.
    """
    rref_counts = rref_counts if rref_counts is not None else []
    rref_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    readme = os.path.join(repo, A118_README)
    if not os.path.isfile(readme):
        return
    try:
        with open(readme, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    chunks = [body for lang, body in A100_FENCE.findall(text)
              if lang in ('bash', 'sh', 'shell', '')]
    chunks.extend(A101_SPAN.findall(text))
    calls = {}
    for chunk in chunks:
        for hit in A118_CALL.finditer(chunk.replace('\\\n', ' ')):
            module, script, rest = hit.group(1), hit.group(2), hit.group(3)
            key = module or script
            calls.setdefault(key, {'script': script, 'flags': set()})
            calls[key]['flags'].update(A100_FLAG.findall(rest))
    for key in sorted(calls):
        script = calls[key]['script']
        target = script if script else key.replace('.', '/') + '.py'
        rref_counts[0] += 1
        full = os.path.join(repo, target)
        if not os.path.isfile(full):
            rref_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A118-readme-reference',
                f'README.md runs {target} as a documented example, but no such file is in the '
                f'tree; the first command a reader copies fails', readme)
            continue
        rref_counts[1] += 1
        try:
            with open(full, encoding='utf-8') as f:
                source = f.read()
        except OSError:
            continue
        defined = set(A118_ARG.findall(source))
        if not defined:
            continue
        for flag in sorted(calls[key]['flags']):
            if flag in ('--help', '--version'):
                continue
            rref_counts[0] += 1
            if flag in defined:
                rref_counts[1] += 1
                continue
            rref_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A118-readme-reference',
                f'README.md passes {flag} to {target}, which defines no such option; the '
                f'documented example would exit on an unrecognised argument', readme)
    for cited in sorted(set(A118_TABLE.findall(text))):
        rref_counts[0] += 1
        if os.path.exists(os.path.join(repo, cited)):
            rref_counts[1] += 1
            continue
        rref_counts[2] += 1
        add(rep, 'docs', 'WARN', 'A118-readme-reference',
            f'README.md lists {cited} in its file table, but the path is not in the tree; a '
            f'reader following the layout map lands on nothing', readme)


A119_README = 'README.md'
#: The one number README.md states about the suite itself.  README has no
#: access to the suite, so the claim is only ever a copy of what someone typed.
A119_CLAIM = re.compile(r'(\d[\d,]*)\s*个测试')
_a119_collected = {}


def _a119_collected_count(repo):
    """How many tests the suite in *repo* collects, or None if it will not collect."""
    if repo in _a119_collected:
        return _a119_collected[repo]
    count = None
    try:
        done = subprocess.run(
            [sys.executable, '-m', 'pytest', '-q', '--collect-only'],
            cwd=repo, capture_output=True, text=True, timeout=300)
        found = re.search(r'(\d+)\s+tests? collected', done.stdout)
        if found:
            count = int(found.group(1))
    except (OSError, subprocess.SubprocessError):
        count = None
    _a119_collected[repo] = count
    return count


def check_readme_test_count(rep, paths, tcount_counts=None):
    """A119: the test count README advertises must be what the suite collects.

    ``README.md`` tells a reader the harness runs ``N 个测试``, and nothing
    re-reads that number: it is typed by hand and the suite it describes grew
    from 504 to more than two thousand tests, so the page has advertised a
    number the tree has not held for a long time.  The claim can only be
    checked against the suite itself, so this arm collects the tests in this
    repository and requires the advertised count not to exceed it -- an
    understatement is stale prose, an overstatement is a claim about tests
    that do not exist.  READMEs that state no count make no claim; a suite
    that will not collect leaves the claim unread rather than passing it.
    """
    tcount_counts = tcount_counts if tcount_counts is not None else []
    tcount_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    readme = os.path.join(repo, A119_README)
    if not os.path.isfile(readme):
        return
    try:
        with open(readme, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    claims = A119_CLAIM.findall(text)
    if not claims:
        return
    collected = _a119_collected_count(repo)
    for raw in claims:
        try:
            stated = int(raw.replace(',', ''))
        except ValueError:
            continue
        tcount_counts[0] += 1
        if collected is None:
            tcount_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A119-readme-test-count',
                f'README.md advertises {stated} 个测试, but this suite will not collect, '
                f'so the number cannot be read', readme)
            continue
        if stated == collected:
            tcount_counts[1] += 1
            continue
        tcount_counts[2] += 1
        if stated < collected:
            add(rep, 'docs', 'WARN', 'A119-readme-test-count',
                f'README.md advertises {stated} 个测试, but the suite collects {collected}; '
                f'the page has understated the harness for {collected - stated} tests and a '
                f'reader cannot tell whether the number is current', readme)
        else:
            add(rep, 'docs', 'WARN', 'A119-readme-test-count',
                f'README.md advertises {stated} 个测试, but the suite collects {collected}; '
                f'the page claims tests the tree does not hold', readme)


A120_WF = os.path.join('.github', 'workflows', 'ci.yml')
A120_PYPROJECT = 'pyproject.toml'
#: The three headings the CI harness job asserts in the report it renders.
A120_NEEDLES = ('\u7ed3\u8bba\u6458\u8981', '\u786c\u4ef6\u63a2\u9488', '\u74f6\u9888\u5b9a\u4f4d')
A120_CALL = re.compile(r'python3?\s+([\w./-]+\.py)([^\n;&|`]*)')
A120_ARG = re.compile(r'(?<![\w-])(--[\w-]+)')
A120_SCRIPT = re.compile(r'^(mini-vllm|mini_vllm)\s+(\w+)')
A120_ENTRY = re.compile(r'(?m)^([\w-]+)\s*=\s*"([\w.]+):(\w+)"')
A120_ART = re.compile(r'(?m)^\s*for f in (.+?); do')


def check_ci_harness_claims(rep, paths, cih_counts=None):
    """A120: what the CI harness job asserts must be what the tree emits.

    ``.github/workflows/ci.yml`` runs the real entry points -- the installed
    console script, the bench harness, the report renderer -- and asserts
    named files and headings from them.  Nothing re-reads those assertions
    against the tree: rename a CLI flag, drop a subcommand or rename a report
    heading and the workflow turns red on every push while the repository's
    own checkers stay green, because CI is the only reader of the contract.
    This arm resolves each script and flag the workflow invokes against the
    file that defines it, the console-script mapping against pyproject and the
    module it names, and the report headings the workflow greps for against
    the renderer's source.
    """
    cih_counts = cih_counts if cih_counts is not None else []
    cih_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    wf = os.path.join(repo, A120_WF)
    if not os.path.isfile(wf):
        return
    try:
        with open(wf, encoding='utf-8') as f:
            raw = f.read().replace('\\\n', ' ')
    except OSError:
        return

    def add_pair(ok, msg, path=wf):
        cih_counts[0] += 1
        if ok:
            cih_counts[1] += 1
        else:
            cih_counts[2] += 1
            add(rep, 'docs', 'WARN', 'A120-ci-harness-claim', msg, path)

    for script, tail in A120_CALL.findall(raw):
        target = os.path.join(repo, script)
        exists = os.path.isfile(target)
        add_pair(exists, f'.github/workflows/ci.yml runs {script}, but no such file is in '
                        f'the tree; the workflow would fail on its first step')
        if not exists:
            continue
        try:
            with open(target, encoding='utf-8') as f:
                body = f.read()
        except OSError:
            continue
        for flag in sorted(set(A120_ARG.findall(tail))):
            add_pair('"%s"' % flag in body,
                     f'.github/workflows/ci.yml passes {flag} to {script}, which defines '
                     f'no such option; the workflow would exit on an unrecognised argument')

    pj = os.path.join(repo, A120_PYPROJECT)
    entries = {}
    if os.path.isfile(pj):
        with open(pj, encoding='utf-8') as f:
            entries = {name: '%s:%s' % (mod, func)
                       for name, mod, func in A120_ENTRY.findall(f.read())}
    invocations = []
    lines = raw.splitlines()
    for k, line in enumerate(lines):
        hit = A120_SCRIPT.match(line.strip())
        if not hit:
            continue
        chunk, m = line, k
        while chunk.rstrip().endswith('\\') and m + 1 < len(lines):
            m += 1
            chunk = chunk.rstrip()[:-1] + ' ' + lines[m]
        invocations.append((hit.group(1), hit.group(2), chunk))
    for name, sub, chunk in invocations:
        if name in entries:
            module, func = entries[name].split(':', 1)
        else:
            module, func = 'mini_vllm.server.cli', 'main'
        mod_path = os.path.join(repo, module.replace('.', os.sep) + '.py')
        ok = os.path.isfile(mod_path)
        if ok and func:
            with open(mod_path, encoding='utf-8') as f:
                ok = re.search(r'(?m)^def %s[(]' % func, f.read()) is not None
        add_pair(ok, f'.github/workflows/ci.yml invokes `{name} {sub}`, but '
                     f'{A120_PYPROJECT} maps the console script to {module}, which is not '
                     f'a callable in the tree')
        if os.path.isfile(mod_path):
            with open(mod_path, encoding='utf-8') as f:
                cli_src = f.read()
            add_pair(re.search(r'add_parser[(]"%s"' % sub, cli_src) is not None,
                     f'.github/workflows/ci.yml invokes `mini-vllm {sub}`, but {module} '
                     f'defines no such subcommand')
            for flag in sorted(set(A120_ARG.findall(chunk))):
                add_pair('"%s"' % flag in cli_src,
                         f'.github/workflows/ci.yml passes {flag} to `mini-vllm {sub}`, '
                         f'but {module} defines no such option; the smoke step would exit '
                         f'on an unrecognised argument')

    report = os.path.join(repo, 'benchmarks', 'make_report.py')
    if os.path.isfile(report):
        with open(report, encoding='utf-8') as f:
            src = f.read()
        for needle in A120_NEEDLES:
            add_pair(needle in src,
                     f'.github/workflows/ci.yml asserts the rendered report contains '
                     f'{needle!r}, but benchmarks/make_report.py never emits that heading; '
                     f'the workflow would fail its artifact assertion', report)


def check_gate_dir_identity(rep, paths, dirid_counts=None):
    """A99: evidence inside ``gates/<cycle>/`` must name that cycle, not another.

    A10 walks the ledger to the ``gate_artifact`` a row cites and A6 checks that
    the paths a row lists resolve; both go row-to-file.  Nothing went
    file-to-name, so ``cp -r benchmarks/results/gates/185002 186001`` -- the
    obvious way to "reuse" a cycle by hand -- leaves a directory the archive
    counts as evidence whose own JSON still says it is cycle 185002, and every
    reader that lists the directory by name and the record by ``cycle`` keeps
    two different answers.  This arm requires every ``*.json`` inside a gate
    directory that states a ``cycle`` to state the directory's own name.  The
    ``run_id`` a comparison carries is the runner's invocation id, a different
    namespace, so it is not a claim about the directory.  Files that are not
    objects, and objects that state no ``cycle``, are not claims and are not
    counted.
    """
    dirid_counts = dirid_counts if dirid_counts is not None else []
    dirid_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    gates = os.path.join(repo, 'benchmarks', 'results', 'gates')
    if not os.path.isdir(gates):
        return
    for name in sorted(os.listdir(gates)):
        directory = os.path.join(gates, name)
        if not os.path.isdir(directory):
            continue
        dirid_counts[0] += 1
        for entry in sorted(os.listdir(directory)):
            if not entry.endswith('.json'):
                continue
            artifact = os.path.join(directory, entry)
            try:
                with open(artifact, encoding='utf-8') as f:
                    payload = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            # Only ``cycle``: the ``run_id`` a comparison carries is the
            # runner's own invocation id (a timestamp, or an ``aa9_...`` label),
            # not the cycle the directory is named after -- the two are
            # different namespaces and 46 legacy dirs would flag every time.
            for field in ('cycle',):
                if field not in payload:
                    continue
                stated = payload.get(field)
                dirid_counts[1] += 1
                if str(stated) == name:
                    continue
                dirid_counts[2] += 1
                add(rep, name, 'WARN', 'A99-gate-dir-identity-drift',
                    f"benchmarks/results/gates/{name}/{entry} states {field} {stated!r}, but it lives in "
                    f"the directory named {name!r}; a copied gate directory is evidence the archive lists "
                    f"under one cycle while the record inside it names another, and nothing else reads "
                    f"this direction", artifact)



def check_bundle_dashboard(rep, paths, dboard_counts=None):
    """A98: a frozen bundle's dashboard.html must still show that bundle.

    ``versions/vNNN/dashboard.html`` is the third of the three bundle files A13
    records as "never opened" by any arm.  It is an 800 KB self-contained board
    frozen "as of this version": its title names the version, its body names the
    run, and its headline repeats the release's perf_index and the three case
    numbers.  ``version_snapshot.py --refresh-dashboards`` rewrites these files
    from the template alone, so a stale or hand-edited board can show another
    release's numbers while every JSON beside it still agrees -- and nothing
    compares the two.  This arm requires each bundle's board to name its own
    version in ``<title>``, to contain its own ``run_id``, and to state its
    manifest's ``perf_index`` (4dp, or 2dp) and each case's ``candidate`` (2dp,
    the unit the board prints).
    """
    dboard_counts = dboard_counts if dboard_counts is not None else []
    dboard_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None or not os.path.isdir(root):
        return
    repo = os.path.dirname(os.path.dirname(root))
    versions = os.path.join(repo, 'benchmarks', 'results', 'versions')
    if not os.path.isdir(versions):
        return
    for name in sorted(os.listdir(versions)):
        bundle = os.path.join(versions, name)
        html_path = os.path.join(bundle, 'dashboard.html')
        manifest_path = os.path.join(bundle, 'manifest.json')
        if not (os.path.isfile(html_path) and os.path.isfile(manifest_path)):
            continue
        dboard_counts[0] += 1
        try:
            with open(html_path, encoding='utf-8') as f:
                page = f.read()
            with open(manifest_path, encoding='utf-8') as f:
                manifest = json.load(f)
        except (OSError, ValueError, UnicodeDecodeError):
            dboard_counts[2] += 1
            add(rep, name, 'WARN', 'A98-bundle-dashboard-drift',
                f"benchmarks/results/versions/{name}/dashboard.html (or the manifest beside it) cannot be "
                f"read, so the board this release froze cannot be re-read against it", html_path)
            continue
        if not isinstance(manifest, dict):
            continue
        version = str(manifest.get('version') or '')
        run_id = str(manifest.get('run_id') or '')
        claims = []
        title = A98_TITLE.search(page)
        claims.append((f"its <title> names {version!r}",
                       bool(version) and bool(title) and version in title.group(1)))
        claims.append((f"the board names run {run_id!r}", bool(run_id) and run_id in page))
        perf_index = manifest.get('perf_index')
        if isinstance(perf_index, (int, float)):
            claims.append((f"the board states perf_index {perf_index:.4f}",
                           (f"{perf_index:.4f}" in page) or (f"{perf_index:.2f}" in page)))
        for case, block in sorted((manifest.get('cases') or {}).items()):
            candidate = block.get('candidate') if isinstance(block, dict) else None
            if not isinstance(candidate, (int, float)):
                continue
            claims.append((f"the board states {case} candidate {candidate:.2f}",
                           f"{candidate:.2f}" in page))
        for what, ok in claims:
            dboard_counts[1] += 1
            if ok:
                continue
            dboard_counts[2] += 1
            add(rep, name, 'WARN', 'A98-bundle-dashboard-drift',
                f"benchmarks/results/versions/{name}/dashboard.html does not show that {what}; the board "
                f"is the release's human face and --refresh-dashboards rewrites it from the template "
                f"alone, so it can display another release while its manifest still agrees", html_path)


A98_TITLE = re.compile(r'<title>(.*?)</title>', re.S)



def check_bundle_trend(rep, paths, trendp_counts=None):
    """A97: a frozen bundle's trend.json must still be the archive's own curve.

    ``versions/vNNN/trend.json`` is the human-readable face of where a release
    sat on the global curve: ``points[]`` is the archive as it stood when the
    bundle was frozen, and ``this_version_perf_index`` is the bundle's own
    number.  A13 lists trend.json among the three files "the arms above never
    open", so nothing compared it with the ledger: a trend edited by hand, or
    one written from a different row ordering, still renders a plausible curve
    and no check notices.  This arm re-derives the expected prefix from
    ``benchmarks/ledger/*.json`` in the dashboard's own sort order
    (``created_at`` then ``run_id``), requires ``points`` to be exactly the rows
    up to and including the bundle's own run, each point's ``n`` to be its
    1-based position and its ``created_at``/``decision``/``perf_index`` to
    repeat the row, and requires ``this_version_perf_index`` to equal the
    manifest's own ``perf_index``.
    """
    trendp_counts = trendp_counts if trendp_counts is not None else []
    trendp_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None or not os.path.isdir(root):
        return
    repo = os.path.dirname(os.path.dirname(root))
    versions = os.path.join(repo, 'benchmarks', 'results', 'versions')
    if not os.path.isdir(versions):
        return
    rows = []
    for name in sorted(os.listdir(root)):
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(root, name), encoding='utf-8') as f:
                row = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(row, dict):
            continue
        row = dict(row)
        row.setdefault('run_id', name[:-5])
        rows.append(row)
    rows.sort(key=lambda e: (e.get('created_at') or '', e.get('run_id') or ''))
    order = [str(r.get('run_id')) for r in rows]
    for name in sorted(os.listdir(versions)):
        bundle = os.path.join(versions, name)
        trend_path = os.path.join(bundle, 'trend.json')
        manifest_path = os.path.join(bundle, 'manifest.json')
        if not (os.path.isfile(trend_path) and os.path.isfile(manifest_path)):
            continue
        trendp_counts[0] += 1
        try:
            with open(trend_path, encoding='utf-8') as f:
                trend = json.load(f)
            with open(manifest_path, encoding='utf-8') as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            trendp_counts[2] += 1
            add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                f"benchmarks/results/versions/{name}/trend.json (or the manifest beside it) is not "
                f"readable JSON, so the curve this release published cannot be re-derived", trend_path)
            continue
        if not isinstance(trend, dict) or not isinstance(manifest, dict):
            trendp_counts[2] += 1
            add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                f"benchmarks/results/versions/{name}/trend.json or manifest.json is not an object",
                trend_path)
            continue
        run_id = str(manifest.get('run_id') or '')
        trendp_counts[1] += 1
        if run_id not in order:
            trendp_counts[2] += 1
            add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                f"benchmarks/results/versions/{name}/manifest.json names run {run_id!r}, which no "
                f"benchmarks/ledger row holds; the bundle's curve cites a run the archive lost", trend_path)
            continue
        cut = order.index(run_id) + 1
        points = trend.get('points')
        points = points if isinstance(points, list) else None
        trendp_counts[1] += 1
        if points is None:
            trendp_counts[2] += 1
            add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                f"benchmarks/results/versions/{name}/trend.json carries no points[] list, so the curve "
                f"this release published states nothing to re-derive", trend_path)
            continue
        if len(points) != cut:
            trendp_counts[2] += 1
            add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                f"benchmarks/results/versions/{name}/trend.json plots {len(points)} point(s), but the "
                f"archive holds {cut} row(s) up to and including run {run_id}; a curve that is neither "
                f"the archive's prefix nor an honest snapshot reads as history it never had", trend_path)
        for position, point in enumerate(points, start=1):
            trendp_counts[1] += 1
            if not isinstance(point, dict):
                trendp_counts[2] += 1
                add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                    f"benchmarks/results/versions/{name}/trend.json point #{position} is a "
                    f"{type(point).__name__}, not a curve point", trend_path)
                break
            row = rows[position - 1] if position <= len(rows) else None
            if row is None:
                trendp_counts[2] += 1
                add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                    f"benchmarks/results/versions/{name}/trend.json plots point #{position}, past the "
                    f"end of the archive it claims to summarise", trend_path)
                break
            drift = []
            if point.get('n') != position:
                drift.append('n %r != %d' % (point.get('n'), position))
            if str(point.get('run_id')) != str(row.get('run_id')):
                drift.append('run_id %r != %r' % (point.get('run_id'), row.get('run_id')))
            for field in A97_FIELDS:
                if not _a97_same(point.get(field), row.get(field)):
                    drift.append('%s %r != %r' % (field, point.get(field), row.get(field)))
            if drift:
                trendp_counts[2] += 1
                add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                    f"benchmarks/results/versions/{name}/trend.json point #{position} disagrees with "
                    f"benchmarks/ledger/{row.get('run_id')}.json: " + '; '.join(drift) +
                    '; the frozen curve and the archive it plots have parted', trend_path)
                break
        trendp_counts[1] += 1
        if not _a97_same(trend.get('this_version_perf_index'), manifest.get('perf_index')):
            trendp_counts[2] += 1
            add(rep, name, 'WARN', 'A97-bundle-trend-drift',
                f"benchmarks/results/versions/{name}/trend.json calls its own cycle "
                f"{trend.get('this_version_perf_index')!r}, but manifest.json froze "
                f"{manifest.get('perf_index')!r}", trend_path)



def check_registry_contract(rep, paths, regcon_counts=None):
    """A96: the gate registry's self-description must still be its writer's.

    ``benchmarks/results/gate_registry.json`` states three things about itself:
    the ``schema_version`` it was written at, the ``source`` it was derived from
    and the ``rule`` it was judged by.  Nothing re-read them: ``gate_registry.py
    --check`` rebuilds the body and compares tallies, but the header it compares
    against is the header it just wrote, so a stale or hand-edited header (a
    bumped ``schema_version``, a ``source`` pointing at a directory the archive
    no longer uses, a ``rule`` naming a function that has since been renamed)
    survives every check.  This arm reads the literals out of the writer's own
    source and requires the committed registry to repeat them, and requires the
    claimed rule to name a module-level binding that ``scripts/<module>.py``
    actually defines.
    """
    regcon_counts = regcon_counts if regcon_counts is not None else []
    regcon_counts[:] = [0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(root))
    writer = os.path.join(repo, A96_WRITER)
    if not os.path.isfile(writer):
        return
    registry = os.path.join(repo, 'benchmarks', 'results', 'gate_registry.json')
    if not os.path.isfile(registry):
        return
    try:
        with open(registry, encoding='utf-8') as f:
            reg = json.load(f)
    except (OSError, ValueError):
        regcon_counts[2] += 1
        add(rep, '-', 'WARN', 'A96-registry-contract-drift',
            'benchmarks/results/gate_registry.json is not readable JSON, so the contract it states '
            'about its own schema, source and rule cannot be re-read', registry)
        return
    if not isinstance(reg, dict):
        regcon_counts[2] += 1
        add(rep, '-', 'WARN', 'A96-registry-contract-drift',
            'benchmarks/results/gate_registry.json holds a %s, not the registry object it claims to be'
            % (type(reg).__name__,), registry)
        return
    try:
        with open(writer, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return
    expected = {
        'schema_version': _a96_schema_version(text),
        'source': _a96_literal(text, 'source'),
        'rule': _a96_literal(text, 'rule'),
    }
    regcon_counts[0] = 1
    for key in ('schema_version', 'source', 'rule'):
        want = expected[key]
        if want is None:
            continue
        regcon_counts[1] += 1
        got = reg.get(key)
        if got != want:
            regcon_counts[2] += 1
            add(rep, '-', 'WARN', 'A96-registry-contract-drift',
                'benchmarks/results/gate_registry.json states %s %r, but its writer emits %r; the '
                'header is compared only against the header the writer just wrote, so it can disagree '
                'with the code that produced it and no check notices' % (key, got, want), registry)
    rule = reg.get('rule')
    if isinstance(rule, str) and rule.count('.') >= 1:
        module, attr = rule.rsplit('.', 1)
        module_path = os.path.join(repo, 'scripts', module.rsplit('.', 1)[-1] + '.py')
        if os.path.isfile(module_path):
            regcon_counts[1] += 1
            defined = _a96_defines(module_path, attr)
            if defined is False:
                regcon_counts[2] += 1
                add(rep, '-', 'WARN', 'A96-registry-contract-drift',
                    'benchmarks/results/gate_registry.json says every row was judged by %r, but '
                    'scripts/%s.py defines no module-level %r; the rule the registry names has been '
                    'renamed or removed and the registry still cites it'
                    % (rule, module.rsplit('.', 1)[-1], attr), registry)



def check_registry_digest(rep, paths, regdigest_counts=None):
    """A44: the committed gate registry must pin the archive it is committed with.

    ``gate_registry.json`` is a derived artifact: publish step 2 rebuilds it from
    the ledger and writes ``ledger_digest`` -- a SHA-256 over (filename, bytes) of
    every ledger row -- as the registry's own statement of which archive it
    summarises.  That statement is exactly the one a reader needs, and nothing
    re-read it: ``gate_registry.py --check`` re-derives it with the writer's own
    code, so a registry left behind by a ledger that gained a row keeps its old
    digest and every published table stays one row short, silently.  This arm
    recomputes the pin over the ledger as committed and requires the registry to
    carry it, so a stale registry fails the release gate instead of ageing into
    the archive.  A registry that is absent or unparseable is counted unreadable
    rather than accused.

    ``regdigest_counts`` is [registries, values compared, matched, unreadable].
    """
    regdigest_counts = regdigest_counts if regdigest_counts is not None else []
    regdigest_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    path = os.path.join(os.path.dirname(root), "results", "gate_registry.json")
    try:
        with open(path, encoding="utf-8") as f:
            claimed = str((json.load(f) or {}).get("ledger_digest") or "")
    except (OSError, ValueError, AttributeError):
        regdigest_counts[3] += 1
        return
    try:
        names = sorted(n for n in os.listdir(root) if n.endswith(".json"))
    except OSError:
        regdigest_counts[3] += 1
        return
    sha = hashlib.sha256()
    for name in names:
        try:
            with open(os.path.join(root, name), "rb") as f:
                body = f.read()
        except OSError:
            regdigest_counts[3] += 1
            return
        sha.update(name.encode("utf-8"))
        sha.update(b"\0")
        sha.update(body)
        sha.update(b"\0")
    want = "sha256:" + sha.hexdigest()
    regdigest_counts[0] = 1
    regdigest_counts[1] = 1
    if claimed == want:
        regdigest_counts[2] = 1
        return
    add(rep, "gate_registry", "ERROR", "A44-registry-digest-drift",
        f"benchmarks/results/gate_registry.json pins the archive at "
        f"{claimed or '(no digest)'}, but the ledger as committed hashes to {want} "
        f"over {len(names)} row(s); the registry is one rebuild behind the rows it "
        f"summarises and every table derived from it is a row short")


def check_registry_projection(rep, paths, regproj_counts=None):
    """A45: every row of the committed gate registry must be a ledger row.

    A44 pins the registry's digest to the ledger *bytes*, which says only that
    the registry was built from this archive.  It says nothing about the
    projection itself: the registry's table states, per cycle, the run id, the
    decision and the timestamp of the row it summarises, and those three are what
    every reader takes from it.  A registry whose entries were edited, reordered
    or truncated keeps its digest valid, so the published table could disagree
    with the archive it claims to project and check_evidence would still pass.
    This arm re-derives the projection from the rows: the entry set must be the
    row set, and each entry's run_id, decision and created_at must be its row's.

    ``regproj_counts`` is [registries, values compared, matched, unreadable].
    """
    regproj_counts = regproj_counts if regproj_counts is not None else []
    regproj_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    path = os.path.join(os.path.dirname(root), "results", "gate_registry.json")
    try:
        with open(path, encoding="utf-8") as f:
            entries = (json.load(f) or {}).get("entries")
    except (OSError, ValueError, AttributeError):
        regproj_counts[3] += 1
        return
    if not isinstance(entries, list):
        regproj_counts[3] += 1
        return
    rows = {str(e["run_id"]): e for e in _version_rows(root)}
    regproj_counts[0] = 1
    out = []
    seen = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            regproj_counts[1] += 3
            out.append(f"entry {n} is not an object")
            continue
        run_id = str(entry.get("run_id") or "")
        seen.append(run_id)
        row = rows.get(run_id)
        for label, seen_val, key in (("run id", run_id, None),
                                     ("decision", entry.get("decision"), "decision"),
                                     ("created at", entry.get("created_at"), "created_at")):
            regproj_counts[1] += 1
            want = run_id if key is None else str(row.get(key) or "") if row else None
            if row is not None and seen_val == want:
                regproj_counts[2] += 1
            else:
                out.append(f"registry entry {n} {label} is {seen_val!r}, "
                           f"{'the ledger has no run ' + run_id if row is None else 'the row says ' + repr(want)}")
    missing = [r for r in rows if r not in seen]
    dupes = sorted({r for r in seen if seen.count(r) > 1})
    regproj_counts[1] += 2
    if not missing:
        regproj_counts[2] += 1
    else:
        out.append(f"{len(missing)} ledger row(s) are missing from the registry: "
                   f"{', '.join(sorted(missing)[:5])}")
    if not dupes:
        regproj_counts[2] += 1
    else:
        out.append(f"the registry lists {', '.join(dupes[:5])} more than once")
    if not out:
        return
    add(rep, "gate_registry", "ERROR", "A45-registry-projection-drift",
        f"benchmarks/results/gate_registry.json no longer projects the ledger: "
        f"{'; '.join(out[:5])}")


A47_TALLIES = (
    ("measured_entries", "entries whose metrics say measured"),
    ("measured_entries_that_move", "measured entries whose recorded and structural G4 differ"),
    ("moves", "entries whose recorded and structural G4 differ"),
    ("true_to_false", "entries recorded true whose structural G4 is false"),
)


def check_registry_evidence(rep, paths, regev_counts=None):
    """A49: the registry names the artifact it read for a row; it must be there.

    Every entry carries ``evidence`` -- the file inside ``gates/<run_id>/`` whose
    G4 columns the registry claims to have re-derived -- and the ``invariant``
    block states the boundary before which an exemption is allowed.  Both are
    claims about the archive the registry sits in, and neither was re-read: the
    evidence string is a bare filename that only makes sense against the gate
    directory, and the exemption list is applied without ever being compared to
    the boundary the same block states.  An entry could point at an artifact
    that no longer exists (the claim becomes unfalsifiable, which is how a
    registry stops being evidence), and an exemption could silently cover a row
    recorded long after the rule was tightened.  A44/A45/A46/A47 pin the bytes,
    the rows, the tallies and the G4 numbers; this pins what the rows point at.

    ``regev_counts`` is [registries, values compared, matched, unreadable].
    """
    regev_counts = regev_counts if regev_counts is not None else []
    regev_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    gates = os.path.join(repo, "benchmarks", "results", "gates")
    path = os.path.join(os.path.dirname(root), "results", "gate_registry.json")
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f) or {}
    except (OSError, ValueError, AttributeError):
        regev_counts[3] += 1
        return
    entries = payload.get("entries")
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        regev_counts[3] += 1
        return
    regev_counts[0] = 1
    rows = {str(e.get("run_id")): e for e in entries}
    out = []
    for entry in entries:
        run_id = str(entry.get("run_id"))
        evidence = entry.get("evidence")
        if evidence in (None, "", "—", "-"):
            continue
        for part in str(evidence).split("+"):
            part = part.strip()
            if not part:
                continue
            regev_counts[1] += 1
            if os.path.exists(os.path.join(gates, run_id, part)):
                regev_counts[2] += 1
            else:
                out.append(f"{run_id} names evidence {part!r} that is not in "
                           f"gates/{run_id}/")
    inv = payload.get("invariant")
    inv = inv if isinstance(inv, dict) else {}
    boundary = str(inv.get("boundary_run_id") or "")
    regev_counts[1] += 1
    if boundary and boundary in rows:
        regev_counts[2] += 1
    else:
        out.append(f"invariant boundary {boundary or '(blank)'} is not a row of this "
                   f"registry")
    boundary_at = str(rows.get(boundary, {}).get("created_at") or "")
    exempt = inv.get("exempt_run_ids")
    exempt = [str(x) for x in exempt] if isinstance(exempt, list) else []
    for run_id in exempt:
        regev_counts[1] += 1
        row = rows.get(run_id)
        if row is None:
            out.append(f"invariant exempts {run_id}, which is not a row")
            continue
        recorded_at = str(row.get("created_at") or "")
        if not boundary_at or not recorded_at:
            out.append(f"invariant exempts {run_id} but its created_at or the "
                       f"boundary's is missing, so the exemption cannot be dated")
        elif recorded_at <= boundary_at:
            regev_counts[2] += 1
        else:
            out.append(f"invariant exempts {run_id} ({recorded_at}), which is recorded "
                       f"after the boundary {boundary} ({boundary_at})")
    if not out:
        return
    add(rep, "gate_registry", "ERROR", "A49-registry-evidence-unbound",
        f"benchmarks/results/gate_registry.json points at evidence the archive does "
        f"not hold: {'; '.join(out[:5])}")


def check_registry_g4_tallies(rep, paths, regg4_counts=None):
    """A47: the registry's G4 headline numbers must count its own rows.

    A46 binds the tallies that follow from (decision, status).  Four headline
    numbers in the same ``summary`` follow from the two G4 columns instead --
    how many rows are measured, how many of those change verdict, how many rows
    change at all, and how many move true -> false -- and the ``invariant``
    block publishes a list of rows it says break its rule, together with the
    exemption list that excuses them.  All of those are arithmetic over the
    entries, and the entries carry the columns, but nothing re-derives either:
    ``--check`` compares the file to a rebuild with the writer's own code.  A
    registry that listed every row correctly could still print a violation list
    or a headline count that its own body does not support.  This arm recounts
    each number, and each listed violation, from the entries in the same file
    -- using the file's own exemption list, not a fresh one.

    ``regg4_counts`` is [registries, values compared, matched, unreadable].
    """
    regg4_counts = regg4_counts if regg4_counts is not None else []
    regg4_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    path = os.path.join(os.path.dirname(root), "results", "gate_registry.json")
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f) or {}
    except (OSError, ValueError, AttributeError):
        regg4_counts[3] += 1
        return
    entries = payload.get("entries")
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        regg4_counts[3] += 1
        return
    regg4_counts[0] = 1
    summary = payload.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    out = []
    measured = [e for e in entries if e.get("metrics") == "measured"]
    moves = [e for e in entries if e.get("recorded_g4") != e.get("structural_g4")]
    want = {
        "measured_entries": len(measured),
        "measured_entries_that_move": sum(
            1 for e in measured if e.get("recorded_g4") != e.get("structural_g4")),
        "moves": len(moves),
        "true_to_false": sum(1 for e in moves if e.get("recorded_g4") is True
                             and e.get("structural_g4") is False),
    }
    for label, phrase in A47_TALLIES:
        regg4_counts[1] += 1
        if summary.get(label) == want[label]:
            regg4_counts[2] += 1
        else:
            out.append(f"summary[{label!r}] prints {summary.get(label)!r}, the entries "
                       f"count {want[label]} ({phrase})")
    inv = payload.get("invariant")
    inv = inv if isinstance(inv, dict) else {}
    exempt = inv.get("exempt_run_ids")
    exempt = {str(x) for x in exempt} if isinstance(exempt, list) else set()
    rows = {}
    for entry in entries:
        rows.setdefault(str(entry.get("run_id")), []).append(entry)
    expected = [run_id for run_id, row in rows.items()
                if run_id not in exempt and row[0].get("recorded_g4") is True
                and row[0].get("metrics") != "measured"]
    listed = inv.get("violations")
    listed = [str(x) for x in listed] if isinstance(listed, list) else []
    for run_id in listed:
        for label, ok in (
            ("is a row of this registry", run_id in rows),
            ("is recorded true", run_id in rows and rows[run_id][0].get("recorded_g4") is True),
            ("has empty metrics", run_id in rows and rows[run_id][0].get("metrics") != "measured"),
        ):
            regg4_counts[1] += 1
            if ok:
                regg4_counts[2] += 1
            else:
                out.append(f"invariant lists {run_id}, which {label} is not")
    for label, bad in (
        ("an entry that breaks the invariant is missing from the list",
         [r for r in expected if r not in listed]),
        ("the list names a row the entries do not mark as a violation",
         [r for r in listed if r not in expected]),
    ):
        regg4_counts[1] += 1
        if not bad:
            regg4_counts[2] += 1
        else:
            out.append(f"{label}: {', '.join(sorted(set(bad))[:4])}")
    regg4_counts[1] += 1
    if len(exempt) == len(inv.get("exempt_run_ids") or []):
        regg4_counts[2] += 1
    else:
        out.append("invariant.exempt_run_ids lists the same run id twice")
    for run_id in sorted(exempt):
        regg4_counts[1] += 1
        if run_id in rows:
            regg4_counts[2] += 1
        else:
            out.append(f"invariant exempts {run_id}, which is not a row of this registry")
    if not out:
        return
    add(rep, "gate_registry", "ERROR", "A47-registry-g4-tally-drift",
        f"benchmarks/results/gate_registry.json states G4 numbers its own rows do not "
        f"support: {'; '.join(out[:5])}")


A46_SUMMARY = (
    ("entries", None),
    ("gates_assessed_clean", ("measured_clean",)),
    ("measured_entries", ("measured_clean", "measured_unstable")),
    ("measured_unstable", ("measured_unstable",)),
    ("not_assessed", ("not_assessed",)),
    ("recorded_true_unmeasured", ("recorded_true_unmeasured",)),
)


def check_registry_tallies(rep, paths, regtally_counts=None):
    """A46: the registry's tallies must be a count of its own rows.

    The registry's tables are the release's own summary of itself: ``by_decision``
    counts its entries by (decision, status), ``by_status`` collapses the same
    counts by status, and ``summary`` restates six of them as headline numbers.
    Neither table is re-derived from the entries beneath it, and nothing else
    re-reads them either -- A45 binds each entry to its ledger row and stops
    there.  So a registry could list the right rows and still print tallies that
    count a different table: the one number a reader quotes without opening the
    rows.  This arm recomputes every tally from the entries in the same file and
    requires the printed numbers to agree, so a summary that drifted from its own
    body fails the gate instead of being quoted.

    ``regtally_counts`` is [registries, values compared, matched, unreadable].
    """
    regtally_counts = regtally_counts if regtally_counts is not None else []
    regtally_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    path = os.path.join(os.path.dirname(root), "results", "gate_registry.json")
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f) or {}
    except (OSError, ValueError, AttributeError):
        regtally_counts[3] += 1
        return
    entries = payload.get("entries")
    if not isinstance(entries, list):
        regtally_counts[3] += 1
        return
    regtally_counts[0] = 1
    out = []
    counts = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        key = (str(entry.get("decision") or ""), str(entry.get("status") or ""))
        counts[key] = counts.get(key, 0) + 1
    by_decision = payload.get("by_decision")
    by_decision = by_decision if isinstance(by_decision, dict) else {}
    for decision, row in sorted(by_decision.items()):
        if not isinstance(row, dict):
            regtally_counts[1] += 1
            out.append(f"by_decision[{decision!r}] is not an object")
            continue
        for status, claimed in sorted(row.items()):
            regtally_counts[1] += 1
            want = counts.get((str(decision), str(status)), 0)
            if claimed == want:
                regtally_counts[2] += 1
            else:
                out.append(f"by_decision[{decision!r}][{status!r}] prints {claimed!r}, "
                           f"the entries count {want}")
    by_status = payload.get("by_status")
    by_status = by_status if isinstance(by_status, dict) else {}
    for status, claimed in sorted(by_status.items()):
        regtally_counts[1] += 1
        want = sum(row.get(status, 0) for row in by_decision.values()
                   if isinstance(row, dict))
        if claimed == want:
            regtally_counts[2] += 1
        else:
            out.append(f"by_status[{status!r}] prints {claimed!r}, the per-decision "
                       f"column sums to {want}")
    summary = payload.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    for label, statuses in A46_SUMMARY:
        regtally_counts[1] += 1
        if label not in summary:
            out.append(f"summary prints no {label!r}")
            continue
        want = len(entries) if statuses is None else sum(
            by_status.get(s, 0) for s in statuses)
        if summary[label] == want:
            regtally_counts[2] += 1
        else:
            out.append(f"summary[{label!r}] prints {summary[label]!r}, its own tables "
                       f"give {want}")
    if not out:
        return
    add(rep, "gate_registry", "ERROR", "A46-registry-tally-drift",
        f"benchmarks/results/gate_registry.json tallies what its own rows do not say: "
        f"{'; '.join(out[:5])}")


def check_version_metrics_identity(rep, paths, csvid_counts=None):
    """A43: a bundle's metrics.csv must label, unit and direct each case as itself.

    A13's payload arm binds ``baseline``, ``candidate`` and ``ratio_vs_baseline``
    against the manifest, so the numbers in ``versions/vNNN/metrics.csv`` are
    cross-checked -- but the three columns that say what those numbers *mean* are
    read by nothing: ``label``, ``unit`` and ``note``.  A latency case printed
    with ``unit=ms`` and ``note=higher_is_better`` would tell a reader to read a
    TTFT ratio the wrong way round, and a tok/s column relabelled ``ms`` would
    put a milliseconds value under a throughput header.  The file is frozen with
    every accepted version, so the mistake would ship.

    A43 binds each row's ``case`` to its canonical identity: ``decode_b1`` is
    ``B1 decode`` in ``tok/s``, ``decode_b8`` is ``B8 decode`` in ``tok/s``, both
    ``higher_is_better``; ``prefill_512`` is ``prefill 512 TTFT`` in ``ms`` and
    ``lower_is_better``, because the ratio in that column is printed
    baseline/candidate.  A row for a case the arm does not know, a missing column,
    or a file that cannot be parsed counts unreadable rather than passing; a case
    whose rows are duplicated (the writer emits two ``decode_b8`` lines when the
    pooled and single-request measurements both exist) is judged on every row it
    prints.

    ``csvid_counts`` is [bundles, values compared, matched, unreadable].
    """
    csvid_counts = csvid_counts if csvid_counts is not None else []
    csvid_counts[:] = [0, 0, 0, 0]
    vroot = versions_root(paths)
    if vroot is None or not os.path.isdir(vroot):
        return
    out = []
    try:
        versions = sorted(os.listdir(vroot))
    except OSError:
        return
    for version in versions:
        vdir = os.path.join(vroot, version)
        fp = os.path.join(vdir, "metrics.csv")
        if not os.path.isdir(vdir) or not os.path.exists(fp):
            continue
        try:
            with open(fp, encoding="utf-8", newline="") as f:
                rows = [dict(r) for r in csv.DictReader(f)]
        except (OSError, ValueError, csv.Error):
            csvid_counts[3] += 1
            continue
        rows = [r for r in rows if isinstance(r, dict) and r.get("case")]
        if not rows:
            csvid_counts[3] += 1
            continue
        unknown = [r.get("case") for r in rows if r.get("case") not in A43_CASES]
        if unknown or any(col not in rows[0] for col in ("label", "unit", "note")):
            csvid_counts[3] += 1
            continue
        csvid_counts[0] += 1
        for row in rows:
            label, unit, note = A43_CASES[row["case"]]
            for col, want in (("label", label), ("unit", unit), ("note", note)):
                seen = str(row.get(col) or "")
                csvid_counts[1] += 1
                if seen == want:
                    csvid_counts[2] += 1
                else:
                    out.append(f"{version}: {row['case']}.{col} is {seen!r}, the case "
                               f"is {want!r}")
    if not out:
        return
    add(rep, "dashboard", "ERROR", "A43-metrics-identity-drift",
        "a frozen metrics.csv does not say what its numbers are: "
        + "; ".join(out[:5]), vroot, "")


def _a23_fmt(value, digits=3):
    """make_trend.fmt: em dash for a missing number, else fixed digits."""
    if value is None:
        return "\u2014"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def _a23_metric(entry, case, side, key, alt=None):
    metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
    block = metrics.get(case) if isinstance(metrics.get(case), dict) else {}
    arm = block.get(side) if isinstance(block.get(side), dict) else {}
    value = _a22_num(arm.get(key))
    if value is None and alt is not None:
        value = _a22_num(arm.get(alt))
    return value


def check_trend_report(rep, paths, trend_counts=None):
    """A23: ``PERF_TREND.md`` is a projection of the ledger, row for row.

    ``make_trend.py`` is the single writer and ``prelease_publish`` refreshes it
    on every publish, but no arm ever read it back: the file is the one place a
    reader can see the whole history at once, and every cell in it is a
    formatted projection of a ledger row.  A stale or edited report would look
    exactly like a correct one, including its summary block.

    A23 selects the ``| # | run_id | ...`` table by its header, requires one row
    per ledger entry in the writer's order (created_at, run_id), and compares
    each row's number, run_id, timestamp, decision, ``perf_index`` (3dp), the
    B1/B8 ``base->cand`` pairs (2dp), the prefill pair (0dp) and the accuracy
    text.  The summary block gets three independent witnesses: ``accepted /
    total`` against the bundle count and the ledger row count, the cumulative
    chain against the newest bundle's ``cumulative``, and the latest B1/B8/
    prefill against the last row that measured them.  A decision cell may carry
    the writer's ``(canonical ...)`` suffix, so it is matched by its prefix.
    Codes: ``A23-trend-report-drift`` and ``A23-trend-report-unreadable``.

    ``trend_counts`` is [reports, values compared, matched, unreadable].
    """
    trend_counts = trend_counts if trend_counts is not None else []
    trend_counts[:] = [0, 0, 0, 0]
    root = ledger_root(paths)
    if root is None:
        return
    repo = os.path.dirname(os.path.dirname(os.path.abspath(root)))
    tpath = os.path.join(repo, "benchmarks", "results", "PERF_TREND.md")
    if not os.path.exists(tpath):
        return
    entries = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    for fname in names:
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, fname), encoding="utf-8") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(entry, dict):
            entry.setdefault("run_id", fname[:-5])
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("created_at") or ""), str(e.get("run_id") or "")))
    try:
        with open(tpath, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        trend_counts[3] += 1
        return
    rows = []
    header_seen = False
    for line in text.splitlines():
        if line.startswith("| # | run_id |"):
            header_seen = True
            continue
        if header_seen and line.startswith("| ---"):
            continue
        if header_seen and line.startswith("|"):
            rows.append([c.strip() for c in line.split("|")])
        elif header_seen and rows:
            break
    if not header_seen or len(rows) != len(entries):
        trend_counts[3] += 1
        return
    trend_counts[0] = 1
    out = []

    def compare(where, got, want):
        trend_counts[1] += 1
        if got == want:
            trend_counts[2] += 1
        else:
            out.append(f"{where}: report prints {got!r}, ledger implies {want!r}")

    for index, (cells, entry) in enumerate(zip(rows, entries), start=1):
        if len(cells) < 11:
            trend_counts[3] += 1
            continue
        rid = str(entry.get("run_id") or "")
        compare(f"row {index} number", cells[1], str(index))
        compare(f"{rid} run_id", cells[2].strip("`"), rid)
        compare(f"{rid} created_at", cells[3], str(entry.get("created_at") or "")[:19])
        want_decision = str(entry.get("decision"))
        trend_counts[1] += 1
        if cells[4] == want_decision or cells[4].startswith(want_decision + "\uff08"):
            trend_counts[2] += 1
        else:
            out.append(f"{rid} decision: report prints {cells[4]!r}, ledger implies {want_decision!r}")
        compare(f"{rid} perf_index", cells[5], _a23_fmt(_a22_num(entry.get("perf_index"))))
        acc = entry.get("accuracy") if isinstance(entry.get("accuracy"), dict) else {}
        want_acc = f"{acc.get('exact')}/{acc.get('total')}"
        compare(f"{rid} accuracy", cells[9], want_acc)
        for column, case, digits, key, alt in (
                (6, "decode_b1", 2, "decode_tok_s", "out_tok_s"),
                (7, "decode_b8", 2, "decode_tok_s", "out_tok_s"),
                (8, "prefill_512", 0, "ttft_p50_ms", None)):
            base = _a23_metric(entry, case, "baseline", key, alt)
            cand = _a23_metric(entry, case, "candidate", key, alt)
            want = f"{_a23_fmt(base, digits)} \u2192 {_a23_fmt(cand, digits)}"
            compare(f"{rid} {case}", cells[column], want)

    summary = {}
    for line in text.splitlines():
        if "accepted / \u603b\u8f6e\u6b21" in line:
            found = re.search(r"\*\*(\d+) / (\d+)\*\*", line)
            if found:
                summary["pair"] = (found.group(1), found.group(2))
        elif "\u7d2f\u8ba1 accepted" in line:
            found = re.search(r"\*\*([-0-9.]+)\u00d7\*\*", line)
            if found:
                summary["cumulative"] = found.group(1)
        elif "\u6700\u65b0 B1" in line:
            found = re.search(r"B1\uff1a\*\*([-0-9.]+) tok/s\*\*.*?B8\uff1a\*\*([-0-9.]+) "
                              r"tok/s\*\*.*?TTFT\uff1a\*\*([-0-9.]+) ms\*\*", line)
            if found:
                summary["latest"] = found.groups()
    vroot = os.path.join(repo, "benchmarks", "results", "versions")
    try:
        bundles = sorted(n for n in os.listdir(vroot)
                         if os.path.exists(os.path.join(vroot, n, "manifest.json")))
    except OSError:
        bundles = []
    if summary.get("pair"):
        compare("summary accepted", summary["pair"][0], str(len(bundles)))
        compare("summary cycles", summary["pair"][1], str(len(entries)))
    newest = {}
    if bundles:
        try:
            with open(os.path.join(vroot, bundles[-1], "manifest.json"), encoding="utf-8") as f:
                newest = json.load(f)
        except (OSError, ValueError):
            newest = {}
        newest = newest if isinstance(newest, dict) else {}
    if summary.get("cumulative") and newest:
        compare("summary cumulative", summary["cumulative"],
                _a23_fmt(_a22_num(newest.get("cumulative"))))
    if summary.get("latest") and bundles:
        # "latest" is the newest *accepted* cycle, so its witness is the frozen
        # bundle that cycle produced -- not the newest ledger row, which may be
        # a later failed round that measured different numbers.
        cases = newest.get("cases") if isinstance(newest, dict) else {}
        cases = cases if isinstance(cases, dict) else {}
        for name, label, digits in (("decode_b1", "B1", 2),
                                    ("decode_b8", "B8", 2),
                                    ("prefill_512", "prefill", 0)):
            cand = (cases.get(name) or {}).get("candidate") if isinstance(
                cases.get(name), dict) else None
            compare(f"summary latest {label}", summary["latest"][
                ("B1", "B8", "prefill").index(label)],
                _a23_fmt(_a22_num(cand), digits))
    if not out:
        return
    add(rep, "trend", "ERROR", "A23-trend-report-drift",
        "benchmarks/results/PERF_TREND.md disagrees with the ledger it projects: "
        + "; ".join(out[:5]), tpath, "")

def _a13_looks_sha(text):
    return bool(re.fullmatch(r"[0-9a-f]{7,40}", (text or "").strip()))


def pid_is_ours(payload):
    """Whether ``payload``'s ``pid`` is even admissible evidence on this host (A2).

    Three states, and only the first licenses a death claim: same host (a
    ``kill`` on that number asks about the process that wrote the marker),
    legacy with no ``host`` (assume ours, or a real leftover becomes
    unjudgeable), or another host (the number may be a completely unrelated
    local process -- a reused pid would then read as LIVE and pin a stale marker
    for the whole ttl, or a dead foreign pid would read as OURS and delete a
    live gate's declaration).  Never manufactures a staleness claim, only
    suppresses one, so it stays one-way safe.
    """
    if not isinstance(payload, dict):
        return False
    host = payload.get("host")
    return host is None or host == HOST


def pid_alive(pid):
    """True/False for a recorded pid, ``None`` when the payload carries none.

    ONE-WAY evidence only: ``False`` is proof the gate is gone, ``True`` is not
    proof it is alive.  A pid can be reused (another process now owns it), the
    marker can have been written on a different host or inside a different pid
    namespace (an unrelated local process answers ``kill(pid, 0)``), and
    ``PermissionError`` only says "someone else's process".  So this can only
    ever ADD staleness; the age bound has to carry the positive side.
    """
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


def in_flight_start(payload):
    """The gate's start time from the marker's own bytes, ``None`` if unusable.

    ``created_at`` is authoritative because the bytes survive a copy: a marker
    that was committed, cloned or ``git checkout``-ed gets a FRESH ``st_mtime``
    and would otherwise look like a live gate forever -- exactly the permanent
    fail-open A15 exists to remove.  mtime stays the fallback for a payload a
    crash truncated.  A payload may carry the stamp as the ISO string
    ``run_gate.py`` writes (``%Y-%m-%dT%H:%M:%S%z``, also parsing Python's
    ``fromisoformat`` spellings with and without the offset colon) or as an
    epoch number; anything else returns ``None`` rather than raising, because a
    scan must never die on a malformed artifact it is supposed to classify.
    """
    raw = payload.get("created_at")
    if num(raw):
        return float(raw)
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    try:
        return datetime.datetime.fromisoformat(text).timestamp()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return time.mktime(time.strptime(text, fmt))
        except ValueError:
            continue
    return None


def in_flight_state(dp):
    """Whether ``dp``'s A15 marker is a live declaration or a leftover (D2).

    Returns ``(state, why)`` with state ``"absent"``, ``"live"`` or ``"stale"``.
    The bounds come from the marker ``run_gate.py`` writes (``created_at`` for
    the start time, ``ttl_s`` for the age this marker declares) with the file's
    own mtime as the fallback start, and a recorded pid may only ever prove
    death, never life.  ``why`` is the operator-facing detail.
    """
    path = os.path.join(dp, IN_FLIGHT)
    try:
        st = os.stat(path)
    except OSError:
        return "absent", ""
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        payload = {}          # truncated by a crash: the age bound still holds
    if not isinstance(payload, dict):
        payload = {}
    declared = payload.get("ttl_s")
    bound = IN_FLIGHT_TTL_S
    if num(declared) and declared > 0:
        bound = min(declared, IN_FLIGHT_MAX_TTL_S)
    # The START TIME must come from the marker's own bytes when it carries one:
    # ``st_mtime`` is reset by ``git checkout``/``clone`` and a committed marker
    # would then look fresh forever, i.e. the permanent fail-open D2 exists to
    # remove.  mtime stays as the fallback for a truncated payload.
    start = in_flight_start(payload)
    source = "created_at" if start is not None else "mtime"
    if start is None:
        start = st.st_mtime
    age = time.time() - start
    who = (f"pid {payload.get('pid')!r}, run_id {payload.get('run_id')!r}, "
           f"age {age:.0f}s from {source}, bound {bound:.0f}s")
    if pid_is_ours(payload) and pid_alive(payload.get("pid")) is False:
        return "stale", f"the process that declared it is gone ({who})"
    if age < -60:
        return "stale", f"its start time is {-age:.0f}s in the future ({who})"
    if age > bound:
        return "stale", f"it is older than the age bound ({who})"
    return "live", who


def recorded_cycles(paths):
    """Cycles a ledger row already claims (run_id, or the dir its gate_artifact names).

    A15 uses this single fact to tell "in flight" from "already evidence": the
    marker is honoured only for a cycle no row mentions.
    """
    root = ledger_root(paths)
    seen = set()
    if not root or not os.path.isdir(root):
        return seen
    for name in sorted(os.listdir(root)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(root, name), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict):
            continue
        if d.get("run_id"):
            seen.add(str(d["run_id"]))
        m = re.search(r"/gates/([^/]+)/", str(d.get("gate_artifact") or "").replace("\\", "/"))
        if m:
            seen.add(m.group(1))
    return seen


def find_gates():
    env = os.environ.get("MINI_VLLM_GATES")
    if env:
        return env
    for b in (os.getcwd(), HERE, os.path.dirname(HERE), os.path.dirname(os.path.dirname(HERE))):
        if os.path.isdir(os.path.join(b, "benchmarks/results/gates")):
            return os.path.join(b, "benchmarks/results/gates")
    return None
def load_baseline(path):
    if not path or not os.path.exists(path): return set(), "none"
    with open(path, encoding="utf-8") as f: b = json.load(f)
    # A finding has a cycle, except the whole-archive ones, which are reported
    # once at cycle "-" (A9-nothing-scanned, A11-envelope-malformed/-missing).
    # Those keys cannot be baselined: the freeze guard above compares the cycle
    # part lexically against an ISO ``frozen_at``, and "-" sorts below every
    # date, so a "-:<check>" entry never trips Z1 and, once accepted, silences
    # that check for good -- the one class of finding that must stay loud,
    # because "the calibration is damaged" has no expiry. Filtering here makes
    # the guarantee structural instead of relying on nobody ever editing the
    # baseline; it is a no-op against the shipped empty baseline.
    return {k for k in b.get("known", []) if k.split(":", 1)[0] != "-"}, str(b.get("frozen_at", ""))
def run(paths=None, since=None, baseline=BASELINE, require_scan=False,
        ledger_counts=None, bind_counts=None, bundle_counts=None,
        identity_counts=None, accuracy_counts=None, approval_counts=None,
        gate_counts=None, landed_counts=None, contract_counts=None,
        kpi_counts=None, projection_counts=None, trend_counts=None,
        versions_counts=None, live_counts=None, index_counts=None,
        board_counts=None, heat_counts=None,
        table_counts=None, range_counts=None,
        cv_counts=None, cell_counts=None, chain_counts=None,
        summary_counts=None, timeline_counts=None,
        endpoint_counts=None, dot_counts=None, livechain_counts=None,
        vtrend_counts=None, vreadme_counts=None, vdash_counts=None,
        rowclaim_counts=None, csvid_counts=None, regdigest_counts=None,
        regproj_counts=None, regtally_counts=None, regg4_counts=None,
        tsarith_counts=None, regev_counts=None, cfexist_counts=None,
        laperf_counts=None, ladec_counts=None, sudecl_counts=None,
        doccite_counts=None, brcount_counts=None, landc_counts=None,
        newt_counts=None, newtn_counts=None, suitec_counts=None, accb_counts=None,
        perfb_counts=None, accc_counts=None, stdc_counts=None, stdt_counts=None,
        gatr_counts=None, dispr_counts=None, accr_counts=None,
        accg_counts=None, surv_counts=None, cmd_counts=None,
        gcond_counts=None, sample_counts=None, script_counts=None,
        prov_counts=None, argv_counts=None, matrix_counts=None,
        ttft_counts=None, tput_counts=None, scount_counts=None,
        rounds_counts=None, rcomp_counts=None, gdesign_counts=None,
        aacal_counts=None, pfappend_counts=None, ratio_counts=None,
        restab_counts=None,
        vidx_counts=None,
        resrep_counts=None,
        reghead_counts=None,
        bmdoc_counts=None,
        dashtal_counts=None,
        verprov_counts=None,
        catfresh_counts=None,
        ledid_counts=None,
        regcon_counts=None,
        trendp_counts=None,
        dboard_counts=None,
        dirid_counts=None,
        rbook_counts=None,
        pcmd_counts=None,
        dcmd_counts=None,
        relth_counts=None,
        lclaim_counts=None,
        relpar_counts=None,
        prq_counts=None,
        rbval_counts=None,
        prdb_counts=None,
        roster_counts=None,
        docref_counts=None,
        dref_counts=None,
        ballot_counts=None,
        basiscit_counts=None,
        docgid_counts=None,
        wfset_counts=None,
        linec_counts=None,
        dflt_counts=None,
        rref_counts=None, tcount_counts=None, cih_counts=None, b8prov_counts=None,
        rawpy_counts=None, suitenote_counts=None,
        sibdec_counts=None, bratio_counts=None,
        cumchain_counts=None, ntchg_counts=None,
        primstat_counts=None,
        ttftmed_counts=None,
        dualtp_counts=None,
        tokagree_counts=None,
        frnum_counts=None,
        pairing_counts=None,
        cellratio_counts=None, gatecfg_counts=None, fmis_counts=None,
        accprov_counts=None, embacc_counts=None, acccov_counts=None,
        perfcov_counts=None, goldptr_counts=None, rowcov_counts=None,
        csvcov_counts=None, mancov_counts=None, rawcov_counts=None,
        rawshape_counts=None, accexact_counts=None, cmpshape_counts=None,
        cmpside_counts=None,
        decgate_counts=None,
        cmprnd_counts=None,
        cmpinv_counts=None,
        loadw_counts=None,
        cmpcov_counts=None,
        cmpsamp_counts=None,
        dirtyv_counts=None,
        cmpord_counts=None,
        decrate_counts=None,
        cmpmod_counts=None,
        durc_counts=None,
        clock_counts=None,
        cmpid_counts=None,
        basid_counts=None,
        dirtyp_counts=None,
        metid_counts=None,
        cfgid_counts=None,
        rndid_counts=None,
        provid_counts=None,
        gatedup_counts=None,
        ngrow_counts=None,
        accsum_counts=None,
        artcyc_counts=None,
        tsaver_counts=None,
        propwork_counts=None,
        basesha_counts=None,
        propcyc_counts=None,
        proptest_counts=None,
        acccase_counts=None,
        accquote_counts=None,
        idxman_counts=None,
        vcsv_counts=None,
        tpchain_counts=None,
        docdec_counts=None,
        doclink_counts=None,
        rawsum_counts=None,
        stepdec_counts=None,
        itlclose_counts=None,
        tlreq_counts=None,
        tracename_counts=None,
        tracecontract_counts=None,
        tracereps_counts=None,
        trendsum_counts=None,
        tracefrac_counts=None,
        envelope_counts=None,
        envgeo_counts=None,
        testdoc_counts=None):
    """Scan the gate dirs; ``ledger_counts`` (optional list) receives A10's
    (rows, declared, resolved) so main() can report that the index was actually
    read without widening the return tuple every caller unpacks."""
    ledger_counts = ledger_counts if ledger_counts is not None else []
    ledger_counts[:] = [0, 0, 0]
    bind_counts = bind_counts if bind_counts is not None else []
    bind_counts[:] = [0, 0, 0]
    bundle_counts = bundle_counts if bundle_counts is not None else []
    bundle_counts[:] = [0, 0, 0, 0]
    identity_counts = identity_counts if identity_counts is not None else []
    identity_counts[:] = [0, 0]
    accuracy_counts = accuracy_counts if accuracy_counts is not None else []
    accuracy_counts[:] = [0, 0, 0, 0]
    approval_counts = approval_counts if approval_counts is not None else []
    approval_counts[:] = [0, 0, 0, 0]
    gate_counts = gate_counts if gate_counts is not None else []
    gate_counts[:] = [0, 0, 0, 0]
    landed_counts = landed_counts if landed_counts is not None else []
    landed_counts[:] = [0, 0, 0, 0]
    contract_counts = contract_counts if contract_counts is not None else []
    contract_counts[:] = [0, 0, 0, 0]
    kpi_counts = kpi_counts if kpi_counts is not None else []
    kpi_counts[:] = [0, 0, 0, 0]
    projection_counts = projection_counts if projection_counts is not None else []
    projection_counts[:] = [0, 0, 0, 0]
    trend_counts = trend_counts if trend_counts is not None else []
    trend_counts[:] = [0, 0, 0, 0]
    versions_counts = versions_counts if versions_counts is not None else []
    versions_counts[:] = [0, 0, 0, 0]
    live_counts = live_counts if live_counts is not None else []
    live_counts[:] = [0, 0, 0, 0]
    index_counts = index_counts if index_counts is not None else []
    index_counts[:] = [0, 0, 0, 0]
    board_counts = board_counts if board_counts is not None else []
    board_counts[:] = [0, 0, 0, 0]
    heat_counts = heat_counts if heat_counts is not None else []
    heat_counts[:] = [0, 0, 0, 0, 0]
    table_counts = table_counts if table_counts is not None else []
    table_counts[:] = [0, 0, 0, 0, 0]
    range_counts = range_counts if range_counts is not None else []
    range_counts[:] = [0, 0, 0, 0, 0]
    cv_counts = cv_counts if cv_counts is not None else []
    cv_counts[:] = [0, 0, 0, 0, 0]
    cell_counts = cell_counts if cell_counts is not None else []
    cell_counts[:] = [0, 0, 0, 0, 0]
    chain_counts = chain_counts if chain_counts is not None else []
    chain_counts[:] = [0, 0, 0, 0, 0]
    summary_counts = summary_counts if summary_counts is not None else []
    summary_counts[:] = [0, 0, 0, 0]
    timeline_counts = timeline_counts if timeline_counts is not None else []
    timeline_counts[:] = [0, 0, 0, 0, 0]
    endpoint_counts = endpoint_counts if endpoint_counts is not None else []
    endpoint_counts[:] = [0, 0, 0, 0]
    dot_counts = dot_counts if dot_counts is not None else []
    dot_counts[:] = [0, 0, 0, 0, 0]
    livechain_counts = livechain_counts if livechain_counts is not None else []
    livechain_counts[:] = [0, 0, 0, 0]
    vreadme_counts = vreadme_counts if vreadme_counts is not None else []
    vreadme_counts[:] = [0, 0, 0, 0]
    vtrend_counts = vtrend_counts if vtrend_counts is not None else []
    vtrend_counts[:] = [0, 0, 0, 0]
    vdash_counts = vdash_counts if vdash_counts is not None else []
    vdash_counts[:] = [0, 0, 0, 0]
    rowclaim_counts = rowclaim_counts if rowclaim_counts is not None else []
    rowclaim_counts[:] = [0, 0, 0, 0]
    csvid_counts = csvid_counts if csvid_counts is not None else []
    csvid_counts[:] = [0, 0, 0, 0]
    regdigest_counts = regdigest_counts if regdigest_counts is not None else []
    regdigest_counts[:] = [0, 0, 0, 0]
    regproj_counts = regproj_counts if regproj_counts is not None else []
    regproj_counts[:] = [0, 0, 0, 0]
    regtally_counts = regtally_counts if regtally_counts is not None else []
    regtally_counts[:] = [0, 0, 0, 0]
    regg4_counts = regg4_counts if regg4_counts is not None else []
    regg4_counts[:] = [0, 0, 0, 0]
    tsarith_counts = tsarith_counts if tsarith_counts is not None else []
    tsarith_counts[:] = [0, 0, 0, 0]
    regev_counts = regev_counts if regev_counts is not None else []
    regev_counts[:] = [0, 0, 0, 0]
    cfexist_counts = cfexist_counts if cfexist_counts is not None else []
    cfexist_counts[:] = [0, 0, 0, 0]
    laperf_counts = laperf_counts if laperf_counts is not None else []
    laperf_counts[:] = [0, 0, 0, 0]
    ladec_counts = ladec_counts if ladec_counts is not None else []
    ladec_counts[:] = [0, 0, 0, 0]
    sudecl_counts = sudecl_counts if sudecl_counts is not None else []
    sudecl_counts[:] = [0, 0, 0, 0]
    doccite_counts = doccite_counts if doccite_counts is not None else []
    doccite_counts[:] = [0, 0, 0, 0]
    brcount_counts = brcount_counts if brcount_counts is not None else []
    brcount_counts[:] = [0, 0, 0, 0]
    landc_counts = landc_counts if landc_counts is not None else []
    landc_counts[:] = [0, 0, 0, 0]
    newt_counts = newt_counts if newt_counts is not None else []
    newt_counts[:] = [0, 0, 0, 0]
    newtn_counts = newtn_counts if newtn_counts is not None else []
    newtn_counts[:] = [0, 0, 0, 0]
    suitec_counts = suitec_counts if suitec_counts is not None else []
    suitec_counts[:] = [0, 0, 0]
    accb_counts = accb_counts if accb_counts is not None else []
    accb_counts[:] = [0, 0, 0]
    perfb_counts = perfb_counts if perfb_counts is not None else []
    perfb_counts[:] = [0, 0, 0]
    stdt_counts = stdt_counts if stdt_counts is not None else []
    stdt_counts[:] = [0, 0, 0]
    stdc_counts = stdc_counts if stdc_counts is not None else []
    stdc_counts[:] = [0, 0, 0]
    accc_counts = accc_counts if accc_counts is not None else []
    accc_counts[:] = [0, 0, 0]
    gatr_counts = gatr_counts if gatr_counts is not None else []
    gatr_counts[:] = [0, 0, 0]
    dispr_counts = dispr_counts if dispr_counts is not None else []
    dispr_counts[:] = [0, 0, 0]
    accr_counts = accr_counts if accr_counts is not None else []
    accr_counts[:] = [0, 0, 0]
    accg_counts = accg_counts if accg_counts is not None else []
    accg_counts[:] = [0, 0, 0]
    surv_counts = surv_counts if surv_counts is not None else []
    surv_counts[:] = [0, 0, 0]
    cmd_counts = cmd_counts if cmd_counts is not None else []
    cmd_counts[:] = [0, 0, 0]
    gcond_counts = gcond_counts if gcond_counts is not None else []
    gcond_counts[:] = [0, 0, 0]
    sample_counts = sample_counts if sample_counts is not None else []
    sample_counts[:] = [0, 0, 0]
    script_counts = script_counts if script_counts is not None else []
    script_counts[:] = [0, 0, 0]
    prov_counts = prov_counts if prov_counts is not None else []
    prov_counts[:] = [0, 0, 0]
    argv_counts = argv_counts if argv_counts is not None else []
    argv_counts[:] = [0, 0, 0]
    matrix_counts = matrix_counts if matrix_counts is not None else []
    matrix_counts[:] = [0, 0, 0]
    ttft_counts = ttft_counts if ttft_counts is not None else []
    ttft_counts[:] = [0, 0, 0]
    tput_counts = tput_counts if tput_counts is not None else []
    tput_counts[:] = [0, 0, 0]
    scount_counts = scount_counts if scount_counts is not None else []
    scount_counts[:] = [0, 0, 0]
    rounds_counts = rounds_counts if rounds_counts is not None else []
    rounds_counts[:] = [0, 0, 0]
    rcomp_counts = rcomp_counts if rcomp_counts is not None else []
    rcomp_counts[:] = [0, 0, 0]
    gdesign_counts = gdesign_counts if gdesign_counts is not None else []
    gdesign_counts[:] = [0, 0, 0]
    aacal_counts = aacal_counts if aacal_counts is not None else []
    aacal_counts[:] = [0, 0, 0]
    pfappend_counts = pfappend_counts if pfappend_counts is not None else []
    pfappend_counts[:] = [0, 0, 0]
    ratio_counts = ratio_counts if ratio_counts is not None else []
    ratio_counts[:] = [0, 0, 0]
    restab_counts = restab_counts if restab_counts is not None else []
    restab_counts[:] = [0, 0, 0]
    vidx_counts = vidx_counts if vidx_counts is not None else []
    vidx_counts[:] = [0, 0, 0]
    resrep_counts = resrep_counts if resrep_counts is not None else []
    resrep_counts[:] = [0, 0, 0]
    reghead_counts = reghead_counts if reghead_counts is not None else []
    reghead_counts[:] = [0, 0, 0]
    bmdoc_counts = bmdoc_counts if bmdoc_counts is not None else []
    bmdoc_counts[:] = [0, 0, 0]
    dashtal_counts = dashtal_counts if dashtal_counts is not None else []
    dashtal_counts[:] = [0, 0, 0]
    verprov_counts = verprov_counts if verprov_counts is not None else []
    verprov_counts[:] = [0, 0, 0]
    catfresh_counts = catfresh_counts if catfresh_counts is not None else []
    catfresh_counts[:] = [0, 0, 0]
    ledid_counts = ledid_counts if ledid_counts is not None else []
    ledid_counts[:] = [0, 0, 0]
    regcon_counts = regcon_counts if regcon_counts is not None else []
    regcon_counts[:] = [0, 0, 0]
    trendp_counts = trendp_counts if trendp_counts is not None else []
    trendp_counts[:] = [0, 0, 0]
    dboard_counts = dboard_counts if dboard_counts is not None else []
    dboard_counts[:] = [0, 0, 0]
    dirid_counts = dirid_counts if dirid_counts is not None else []
    dirid_counts[:] = [0, 0, 0]
    rbook_counts = rbook_counts if rbook_counts is not None else []
    rbook_counts[:] = [0, 0, 0]
    pcmd_counts = pcmd_counts if pcmd_counts is not None else []
    pcmd_counts[:] = [0, 0, 0]
    dcmd_counts = dcmd_counts if dcmd_counts is not None else []
    dcmd_counts[:] = [0, 0, 0]
    relth_counts = relth_counts if relth_counts is not None else []
    relth_counts[:] = [0, 0, 0]
    lclaim_counts = lclaim_counts if lclaim_counts is not None else []
    lclaim_counts[:] = [0, 0, 0]
    relpar_counts = relpar_counts if relpar_counts is not None else []
    relpar_counts[:] = [0, 0, 0]
    prq_counts = prq_counts if prq_counts is not None else []
    prq_counts[:] = [0, 0, 0]
    rbval_counts = rbval_counts if rbval_counts is not None else []
    rbval_counts[:] = [0, 0, 0]
    prdb_counts = prdb_counts if prdb_counts is not None else []
    prdb_counts[:] = [0, 0, 0]
    roster_counts = roster_counts if roster_counts is not None else []
    roster_counts[:] = [0, 0, 0]
    docref_counts = docref_counts if docref_counts is not None else []
    docref_counts[:] = [0, 0, 0]
    dref_counts = dref_counts if dref_counts is not None else []
    dref_counts[:] = [0, 0, 0]
    known, frozen = load_baseline(baseline)
    paths, rep, dirs = paths or [find_gates()], [], []
    for p in paths:
        if not p:
            raise SystemExit("error: no gate dir found; pass PATH or set MINI_VLLM_GATES")
        # A path that does not exist used to append nothing at all: `dirs` stayed
        # empty, no A/B/C/D/E check could fire, and main() still printed
        # "scanned 0 evidence dir(s) ... RESULT: PASS" and exited 0. That is the
        # one state in which this validator certifies nothing at all, and it is
        # reached by a typo (`gates/DOES-NOT-EXIST`) or by a stale
        # MINI_VLLM_GATES, i.e. exactly when the release check must speak. A
        # skipped pre-schema dir is different and stays green: it EXISTS and was
        # examined (its name is simply older than the schema generation).
        if not (os.path.isfile(p) or os.path.isdir(p)):
            add(rep, os.path.basename(os.path.normpath(p)) or "-", "ERROR",
                "A8-path-missing",
                f"{p!r} does not exist, so no evidence dir was examined; a gate "
                f"that checked nothing must not report PASS", p, "")
            continue
        if os.path.isfile(p):
            dirs.append(os.path.dirname(os.path.abspath(p)))
        elif os.path.isdir(p):
            if any(os.path.exists(os.path.join(p, n)) for n in ("no_gate.json", "gate.json", IN_FLIGHT)):
                dirs.append(p)
            elif is_modern(os.path.basename(p.rstrip("/"))):
                dirs.append(p)
            else:
                dirs += [os.path.join(p, x) for x in sorted(os.listdir(p))
                         if os.path.isdir(os.path.join(p, x))]
    # The ledger is scanned whatever the PATH arguments were: it is the index of
    # the whole archive, and an explicit PATH is exactly how the release check is
    # pinned to one cycle while the rest of the archive is gone.
    ledger_counts[:] = check_ledger(rep, paths)
    # A11 re-reads the same accepted rows to replay their perf_index and to bound
    # their dispersion, for the same reason: the rows multiply the release chain
    # wherever the archive lives, so the PATH argument must not narrow them away.
    check_ledger_replay(rep, paths)
    # A12 re-reads the same rows once more, against the artifact each one cites.
    check_ledger_bind(rep, paths, bind_counts)
    # A13 re-reads those rows once more, against the frozen bundle each one was
    # published into. It opens only versions/vNNN/{manifest.json,ledger.jsonl,
    # metrics.csv}, so it is additive to the three checks above rather than a
    # restatement of them.
    check_ledger_bundles(rep, paths, bundle_counts)
    # A14 finally relates the two halves every row above already carries: the
    # run_id it stamps and the artifact it cites. They are written by the same
    # function (record_ledger.py:322, :341) and were never compared, so a row
    # could cite another cycle's measurement and pass every arm here.
    check_ledger_identity(rep, paths, identity_counts)
    # A16 opens the one document every accepted row's witness already carries
    # and no arm above reads: the accuracy certificate in the cited gate dir.
    check_ledger_accuracy(rep, paths, accuracy_counts)
    # A17 binds each row's cited approval to the decision file that granted it:
    # the only comparison used to live in the publish tool's summary, where it
    # reported the archive instead of judging it.
    check_ledger_approval(rep, paths, approval_counts)
    # A18 reads the other document in that same directory: the TL's
    # decision record against the gate artifact it approved.
    check_gate_approval(rep, paths, gate_counts)
    # A19 reads the same pair one field further out: the work the
    # decision says landed, against the cycle's changed_files.
    check_landed_files(rep, paths, landed_counts)
    # A20 binds the bundle's typed contract to the environment the
    # accepted row actually recorded.
    check_bundle_contract(rep, paths, contract_counts)
    # A21 reads the six numbers a reader meets first, which A13's
    # per-release card and badge do not cover.
    check_dashboard_kpi(rep, paths, kpi_counts)
    # A22 re-derives the machine-readable board from the ledger rows it
    # projects, including the three summary numbers other tools read.
    check_dashboard_projection(rep, paths, projection_counts)
    # A23 re-derives PERF_TREND.md, the one page that shows the whole history.
    check_trend_report(rep, paths, trend_counts)
    # A24 re-derives the board's frozen-version inventory from the bundles.
    check_dashboard_versions(rep, paths, versions_counts)
    # A25 re-derives the static live page's inlined cycle bundle.
    check_live_cycles_data(rep, paths, live_counts)
    # A26 re-derives the listing the live page fetches before it reads a row.
    check_ledger_index(rep, paths, index_counts)
    # A27 re-derives the front board's headline strip, which A21 never read.
    check_index_board(rep, paths, board_counts)
    # A28 re-derives the cycle axis (header ordinals, ids, stamps) below it.
    check_index_heat(rep, paths, heat_counts)
    # A29 re-derives the per-cycle table every reader scrolls to.
    check_index_table(rep, paths, table_counts)
    # A30 re-derives the measured cells beside A29's identity columns.
    check_index_table_ranges(rep, paths, range_counts)
    # A31 closes the two cells A30 left: the cross-case max CV and the reason.
    check_index_table_cv_reason(rep, paths, cv_counts)
    # A32 re-derives the heat body's ratio and tip values under A28's axis.
    check_index_heat_cells(rep, paths, cell_counts)
    # A33 re-derives the board's cumulative chain from the rows that build it.
    check_dashboard_chain(rep, paths, chain_counts)
    # A34 re-derives which row the summary speaks about, and its deltas.
    check_dashboard_summary(rep, paths, summary_counts)
    # A35 binds the timeline strip between the table and the heat axis.
    check_index_timeline(rep, paths, timeline_counts)
    # A36 binds the endpoint sentence above the trend table to its measurement.
    check_endpoint_claim(rep, endpoint_counts)
    # A37 binds the heat table's decision row to the decisions it colours.
    check_index_heat_decisions(rep, paths, dot_counts)
    # A38 binds the live bundle's chain, decisions and stamps to the board.
    check_live_cycles_chain(rep, paths, livechain_counts)
    # A39 binds each frozen version's trend.json to the archive prefix it froze.
    check_version_trend(rep, paths, vtrend_counts)
    # A40 binds each bundle's README numbers to the manifest beside it.
    check_version_readme(rep, paths, vreadme_counts)
    # A41 binds each bundle's frozen board to the rows it claims to summarise.
    check_version_dashboard(rep, paths, vdash_counts)
    # A48 binds a record's own suite numbers to each other.
    check_test_suite_arithmetic(rep, paths, tsarith_counts)
    # A50 binds a record's changed_files to paths that still exist.
    check_artifact_changed_files(rep, paths, cfexist_counts)
    # A51 binds a ledger row's headline number to the artifact it cites.
    check_ledger_artifact_perf_index(rep, paths, laperf_counts)
    # A52 binds a ledger row's verdict to the artifact it cites.
    check_ledger_artifact_decision(rep, paths, ladec_counts)
    # A53 binds an artifact's suite citation to the files it says it changed.
    check_suite_artifact_declared(rep, paths, sudecl_counts)
    # A54 binds a document's line-number citations to the code they point at.
    check_doc_line_citations(rep, paths, doccite_counts)
    # A55 binds a row's branch name to a ref that still exists.
    check_ledger_branch_exists(rep, paths, brcount_counts)
    # A56 binds a decision's landed commit to a SHA a reader can resolve.
    check_decision_landed_commit(rep, paths, landc_counts)
    # A57 binds a suite artifact's new-test list to files that exist.
    check_pytest_new_tests(rep, paths, newt_counts)
    # A58 binds that list's node id to a def the file still has.
    check_new_test_names(rep, paths, newtn_counts)
    # A59 binds a gate's stated suite count to the artifact beside it.
    check_suite_count_matches_artifact(rep, paths, suitec_counts)
    # A60 binds a row's accuracy claim to the artifact that recorded it.
    check_accuracy_claim_backed(rep, paths, accb_counts)
    # A61 binds a row's measured index to the comparison behind it.
    check_perf_claim_backed(rep, paths, perfb_counts)
    # A62 binds a row's accuracy claim to the record's own fields.
    check_accuracy_claim_content(rep, paths, accc_counts)
    # A64 binds the documented thresholds to run_gate.py's own numbers.
    check_standard_thresholds(rep, paths, stdt_counts)
    # A63 binds the release standard's frozen benchmark to what gates ran.
    check_standard_contract(rep, paths, stdc_counts)
    # A65 binds each gate's stated index to the ratios that produced it.
    check_gate_arithmetic(rep, paths, gatr_counts)
    # A66 binds each gate's sample count and CV to the samples it kept.
    check_sample_dispersion(rep, paths, dispr_counts)
    # A67 binds an accuracy verdict's summary to its own case rows.
    check_accuracy_rows(rep, paths, accr_counts)
    # A68 binds an accuracy verdict's expectations to the committed golden.
    check_accuracy_ground_truth(rep, paths, accg_counts)
    # A69 binds each gate's kept samples to the raw run archived beside it.
    check_surviving_samples(rep, paths, surv_counts)
    # A70 binds the recorded command line to the config that describes the run.
    check_gate_command(rep, paths, cmd_counts)
    # A71 binds each row's recorded acceptance function to the one run_gate.py states.
    check_gate_conditions(rep, paths, gcond_counts)
    # A72 binds the standard's sampling line to the runners and the golden.
    check_sampling_contract(rep, paths, sample_counts)
    # A73 resolves the gate-script digest each row records against the history.
    check_gate_script_identity(rep, paths, script_counts)
    # A74 binds an accuracy block's own digests to the candidate it certifies.
    check_accuracy_provenance(rep, paths, prov_counts)
    # A75 binds the recorded command line to the ref, model and repo it names.
    check_gate_invocation(rep, paths, argv_counts)
    # A76 binds each row's stored samples to the design it records.
    check_sample_matrix(rep, paths, matrix_counts)
    # A77 recomputes the TTFT percentile each row publishes from its own samples.
    check_ttft_percentile(rep, paths, ttft_counts)
    check_throughput_median(rep, paths, tput_counts)
    check_sample_count(rep, paths, scount_counts)
    check_round_inventory(rep, paths, rounds_counts)
    check_round_completeness(rep, paths, rcomp_counts)
    check_golden_design(rep, paths, gdesign_counts)
    check_aa_calibration(rep, paths, aacal_counts)
    check_post_freeze_append(rep, paths, pfappend_counts)
    check_ratio_arithmetic(rep, paths, ratio_counts)
    check_registry_table(rep, paths, restab_counts)
    # A87 binds the versions catalogue to the bundles it lists.
    check_versions_index(rep, paths, vidx_counts)
    # A88 binds the published report to what its own writer renders.
    check_results_report(rep, paths, resrep_counts)
    # A89 binds the G4 page header counts to the JSON tallies.
    check_registry_headline(rep, paths, reghead_counts)
    check_benchmark_doc(rep, paths, bmdoc_counts)
    check_dashboard_tallies(rep, paths, dashtal_counts)
    check_version_provenance(rep, paths, verprov_counts)
    check_catalogue_freshness(rep, paths, catfresh_counts)
    check_ledger_identities(rep, paths, ledid_counts)
    check_registry_contract(rep, paths, regcon_counts)
    check_bundle_trend(rep, paths, trendp_counts)
    check_bundle_dashboard(rep, paths, dboard_counts)
    check_gate_dir_identity(rep, paths, dirid_counts)
    check_runbook_commands(rep, paths, rbook_counts)
    check_prompt_commands(rep, paths, pcmd_counts)
    check_docs_commands(rep, paths, dcmd_counts)
    check_release_thresholds(rep, paths, relth_counts)
    check_ledger_archive_claims(rep, paths, lclaim_counts)
    check_release_parameters(rep, paths, relpar_counts)
    check_prompt_requirements(rep, paths, prq_counts)
    check_runbook_gate_values(rep, paths, rbval_counts)
    check_proposal_decision_binding(rep, paths, prdb_counts)
    check_specialist_roster(rep, paths, roster_counts)
    check_document_references(rep, paths, docref_counts)
    check_decision_references(rep, paths, dref_counts)
    check_ballot_evidence(rep, paths, ballot_counts)
    check_basis_citations(rep, paths, basiscit_counts)
    check_doc_gate_ids(rep, paths, docgid_counts)
    check_workflow_gate_settings(rep, paths, wfset_counts)
    check_code_line_citations(rep, paths, linec_counts)
    check_documented_defaults(rep, paths, dflt_counts)
    check_readme_references(rep, paths, rref_counts)
    check_readme_test_count(rep, paths, tcount_counts)
    check_ci_harness_claims(rep, paths, cih_counts)
    check_b8_provenance(rep, paths, b8prov_counts)
    check_pytest_raw_consistency(rep, paths, rawpy_counts)
    check_suite_note_arithmetic(rep, paths, suitenote_counts)
    check_sibling_decision_agreement(rep, paths, sibdec_counts)
    check_bundle_ratio_arithmetic(rep, paths, bratio_counts)
    check_new_tests_changed(rep, paths, ntchg_counts)
    check_primary_statistic(rep, paths, primstat_counts)
    check_ttft_p50_median(rep, paths, ttftmed_counts)
    check_decode_dual_throughput(rep, paths, dualtp_counts)
    check_token_agreement(rep, paths, tokagree_counts)
    check_failure_reason_numbers(rep, paths, frnum_counts)
    check_sample_pairing(rep, paths, pairing_counts)
    check_cell_ratio(rep, paths, cellratio_counts)
    check_gate_config_frozen(rep, paths, gatecfg_counts)
    check_first_mismatch(rep, paths, fmis_counts)
    check_accuracy_branch(rep, paths, accprov_counts)
    check_embedded_accuracy(rep, paths, embacc_counts)
    check_accuracy_case_coverage(rep, paths, acccov_counts)
    check_perf_case_coverage(rep, paths, perfcov_counts)
    check_gate_golden_pointer(rep, paths, goldptr_counts)
    check_row_case_coverage(rep, paths, rowcov_counts)
    check_version_case_coverage(rep, paths, csvcov_counts)
    check_bundle_case_coverage(rep, paths, mancov_counts)
    check_raw_case_coverage(rep, paths, rawcov_counts)
    check_raw_sample_shape(rep, paths, rawshape_counts)
    check_accuracy_case_exact(rep, paths, accexact_counts)
    check_comparison_metric_shape(rep, paths, cmpshape_counts)
    check_comparison_side_shape(rep, paths, cmpside_counts)
    check_row_decision_gate(rep, paths, decgate_counts)
    check_comparison_round_cases(rep, paths, cmprnd_counts)
    check_comparison_round_inventory(rep, paths, cmpinv_counts)
    check_load_witness_shape(rep, paths, loadw_counts)
    check_comparison_case_coverage(rep, paths, cmpcov_counts)
    check_comparison_sample_pairing(rep, paths, cmpsamp_counts)
    check_dirty_candidate_verdict(rep, paths, dirtyv_counts)
    check_comparison_round_order(rep, paths, cmpord_counts)
    check_decode_overall_rate(rep, paths, decrate_counts)
    check_comparison_model(rep, paths, cmpmod_counts)
    check_gate_duration_containment(rep, paths, durc_counts)
    check_gate_clock_order(rep, paths, clock_counts)
    check_candidate_identity(rep, paths, cmpid_counts)
    check_baseline_identity(rep, paths, basid_counts)
    check_dirty_flag_pairing(rep, paths, dirtyp_counts)
    check_metrics_identity(rep, paths, metid_counts)
    check_config_identity(rep, paths, cfgid_counts)
    check_rounds_identity(rep, paths, rndid_counts)
    check_provenance_identity(rep, paths, provid_counts)
    check_gate_dir_copy_pairing(rep, paths, gatedup_counts)
    check_no_gate_row_pairing(rep, paths, ngrow_counts)
    check_accuracy_summary_pairing(rep, paths, accsum_counts)
    check_artifact_cycle_identity(rep, paths, artcyc_counts)
    check_test_suite_artifact_pointer(rep, paths, tsaver_counts)
    check_proposal_landed_work(rep, paths, propwork_counts)
    check_base_sha_resolvable(rep, paths, basesha_counts)
    check_proposal_cycle_identity(rep, paths, propcyc_counts)
    check_proposal_tests_added(rep, paths, proptest_counts)
    check_accuracy_case_ledger(rep, paths, acccase_counts)
    check_quoted_accuracy_golden(rep, paths, accquote_counts)
    check_index_manifest_quote(rep, paths, idxman_counts)
    check_version_metrics_csv(rep, paths, vcsv_counts)
    check_trend_point_chain(rep, paths, tpchain_counts)
    # A183 re-reads every long decimal a doc page prints against the archive.
    check_doc_quoted_decimals(rep, paths, docdec_counts)
    # A184 resolves every relative link a doc page prints.
    check_doc_links(rep, paths, doclink_counts)
    # A185 re-derives a trace file's summary from its own records.
    check_raw_trace_summary(rep, paths, rawsum_counts)
    # A186 re-adds a trace's per-step phases and fits the timeline inside the run.
    check_step_decomposition(rep, paths, stepdec_counts)
    # A187 closes each request's token intervals against its own latencies.
    check_request_itl_closure(rep, paths, itlclose_counts)
    # A188 ties a trace's step timeline to the requests it reports.
    check_timeline_request_closure(rep, paths, tlreq_counts)
    # A189 reads a trace file's name against the summary inside it.
    check_trace_filename(rep, paths, tracename_counts)
    # A190 holds each trace's environment to the release contract.
    check_trace_contract(rep, paths, tracecontract_counts)
    # A191 counts a trace cell's runs against the reps its summaries declare.
    check_trace_repetitions(rep, paths, tracereps_counts)
    # A192 re-derives the trend page's headline from the table it prints.
    check_trend_summary(rep, paths, trendsum_counts)
    # A194 requires a trace's utilisation figures to be fractions of the machine.
    check_trace_fraction_range(rep, paths, tracefrac_counts)
    # A195 holds the three machine snapshots to one machine.
    check_machine_envelope(rep, paths, envelope_counts)
    # A196 makes env.json's own CPU and KV geometry close.
    check_env_geometry(rep, paths, envgeo_counts)
    # A197 holds each test file's docstring to an arm the checker still emits.
    check_test_docstring_arm(rep, paths, testdoc_counts)
    check_cumulative_chain(rep, paths, cumchain_counts)
    # A42 binds a cycle's own artifact to the row count the archive held then.
    check_artifact_row_claim(rep, paths, rowclaim_counts)
    # A43 binds each frozen metrics.csv row to the case it names.
    check_version_metrics_identity(rep, paths, csvid_counts)
    # A44 binds the committed gate registry to the archive it pins.
    check_registry_digest(rep, paths, regdigest_counts)
    # A45 binds the registry's own rows to the rows it projects.
    check_registry_projection(rep, paths, regproj_counts)
    # A46 binds the registry's tallies to a count of its own rows.
    check_registry_tallies(rep, paths, regtally_counts)
    # A47 binds the registry's G4 headlines and violation list to its own rows.
    check_registry_g4_tallies(rep, paths, regg4_counts)
    # A49 binds the evidence each registry row names, and its exemptions' dates.
    check_registry_evidence(rep, paths, regev_counts)
    scanned = skipped = 0
    # A15: only a LIVE marker can excuse a dir, and only a live marker needs the
    # ledger index, so the index is read on the same condition that honours one.
    states = {dp: in_flight_state(dp) for dp in set(dirs)
              if os.path.exists(os.path.join(dp, IN_FLIGHT))}
    recorded = (recorded_cycles(paths)
                if any(state == "live" for state, _ in states.values())
                else set())
    for dp in sorted(set(dirs)):
        cyc = os.path.basename(dp.rstrip("/"))
        marker = os.path.join(dp, IN_FLIGHT)
        state, why = states.get(dp, ("absent", ""))
        if state == "stale":
            # Not excused and not fatal: the dir is judged exactly as if the
            # marker were absent, and the leftover is named so an operator can
            # delete it.  Neither a permanent skip (fail-open) nor a permanent
            # A15-inflight-recorded (a manual rm nobody documents) is honest
            # once the gate that wrote it is provably gone.
            add(rep, cyc, "WARN", "A15-inflight-stale",
                f"{IN_FLIGHT} is a leftover rather than a live gate: {why}. The "
                f"dir is judged instead of skipped; delete the marker to silence "
                f"this", marker, ":1")
        elif state == "live":
            if cyc in recorded:
                add(rep, cyc, "ERROR", "A15-inflight-recorded",
                    f"{IN_FLIGHT} is present on a cycle a ledger row already claims, so "
                    f"the marker is stale: the dir is evidence now, and a marker left on "
                    f"it would silently excuse the next scan. Delete it in the same commit "
                    f"that records the row.", marker, ":1")
                scanned += bool(check_dir(dp, cyc, rep))
            else:
                add(rep, cyc, "WARN", "A15-inflight-skip",
                    f"{IN_FLIGHT} declares this dir in flight and no ledger row claims "
                    f"cycle {cyc}, so its half-written record is skipped rather than judged "
                    f"(A8/A9 stay for a scan that examined nothing); it is treated as live "
                    f"because {why}", marker, ":1")
            continue
        if since and cyc < since:
            skipped += 1
            continue
        scanned += bool(check_dir(dp, cyc, rep))
    # The whole-archive invocation (no PATH, so find_gates() supplies the root)
    # exists to check the release archive. If that root yields no evidence dir it
    # is a configuration error, not a clean archive: the same fail-open as a
    # missing PATH, reached through a root that exists but holds nothing this
    # validator understands. An explicitly named dir keeps the pinned behaviour
    # (a pre-schema dir by name is skipped, not refused).
    if require_scan and not dirs and all(os.path.exists(x) for x in paths):
        add(rep, "-", "ERROR", "A9-nothing-scanned",
            f"the gate root {paths[0]!r} yielded no evidence dir; a whole-archive "
            f"scan that examines nothing must not report PASS", str(paths[0]), "")
    for k in known:
        if frozen and k.split(":", 1)[0] > frozen:
            add(rep, k.split(":", 1)[0], "ERROR", "Z1-baseline-freeze",
                f"entry {k!r} postdates frozen_at={frozen}", baseline, ":1")
    hard = [f for f in rep if f["level"] == "ERROR"]
    bad = [f for f in hard if f"{f['cycle']}:{f['check']}" not in known]
    return rep, scanned, skipped, known, frozen, bad
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", help="gate dirs (default: all under benchmarks/results/gates)")
    ap.add_argument("--since", metavar="CYCLE", help="only check cycles >= CYCLE")
    ap.add_argument("--baseline", default=BASELINE)
    a = ap.parse_args(argv)
    ledger_counts, bind_counts, bundle_counts, identity_counts, accuracy_counts = [], [], [], [], []
    approval_counts = []
    gate_counts = []
    landed_counts = []
    contract_counts = []
    kpi_counts = []
    projection_counts = []
    tpchain_counts = []
    docdec_counts = []
    doclink_counts = []
    rawsum_counts = []
    stepdec_counts = []
    itlclose_counts = []
    tlreq_counts = []
    tracename_counts = []
    tracecontract_counts = []
    tracereps_counts = []
    trendsum_counts = []
    versions_counts = []
    live_counts = []
    index_counts = []
    board_counts = []
    heat_counts = []
    table_counts = []
    range_counts = []
    cv_counts = []
    cell_counts = []
    chain_counts = []
    summary_counts = []
    timeline_counts = []
    endpoint_counts = []
    dot_counts = []
    livechain_counts = []
    vtrend_counts = []
    vreadme_counts = []
    vdash_counts = []
    tracefrac_counts = []
    envelope_counts = []
    envgeo_counts = []
    testdoc_counts = []
    rowclaim_counts = []
    csvid_counts = []
    regdigest_counts = []
    regproj_counts = []
    regtally_counts = []
    regg4_counts = []
    tsarith_counts = []
    cfexist_counts = []
    laperf_counts = []
    ladec_counts = []
    sudecl_counts = []
    doccite_counts = []
    brcount_counts = []
    landc_counts = []
    newt_counts = []
    newtn_counts = []
    suitec_counts = []
    accb_counts = []
    perfb_counts = []
    accc_counts = []
    stdt_counts = []
    stdc_counts = []
    gatr_counts = []
    dispr_counts = []
    accr_counts = []
    accg_counts = []
    surv_counts = []
    cmd_counts = []
    gcond_counts = []
    sample_counts = []
    script_counts = []
    prov_counts = []
    argv_counts = []
    matrix_counts = []
    ttft_counts = []
    tput_counts = []
    scount_counts = []
    rounds_counts = []
    rcomp_counts = []
    gdesign_counts = []
    aacal_counts = []
    pfappend_counts = []
    ratio_counts = []
    restab_counts = []
    vidx_counts = []
    resrep_counts = []
    reghead_counts = []
    bmdoc_counts = []
    dashtal_counts = []
    verprov_counts = []
    catfresh_counts = []
    ledid_counts = []
    regcon_counts = []
    trendp_counts = []
    dboard_counts = []
    dirid_counts = []
    rbook_counts = []
    pcmd_counts = []
    dcmd_counts = []
    relth_counts = []
    lclaim_counts = []
    relpar_counts = []
    prq_counts = []
    rbval_counts = []
    prdb_counts = []
    roster_counts = []
    docref_counts = []
    dref_counts = []
    ballot_counts = []
    basiscit_counts = []
    docgid_counts = []
    wfset_counts = []
    linec_counts = []
    dflt_counts = []
    rref_counts = []
    tcount_counts = []
    cih_counts = []
    b8prov_counts = []
    rawpy_counts = []
    suitenote_counts = []
    sibdec_counts = []
    bratio_counts = []
    cumchain_counts = []
    ntchg_counts = []
    primstat_counts = []
    ttftmed_counts = []
    dualtp_counts = []
    tokagree_counts = []
    frnum_counts = []
    pairing_counts = []
    cellratio_counts = []
    gatecfg_counts = []
    fmis_counts = []
    accprov_counts = []
    embacc_counts = []
    acccov_counts = []
    perfcov_counts = []
    goldptr_counts = []
    rowcov_counts = []
    csvcov_counts = []
    mancov_counts = []
    rawcov_counts = []
    rawshape_counts = []
    accexact_counts = []
    cmpshape_counts = []
    cmpside_counts = []
    decgate_counts = []
    cmprnd_counts = []
    cmpinv_counts = []
    loadw_counts = []
    cmpcov_counts = []
    cmpsamp_counts = []
    dirtyv_counts = []
    cmpord_counts = []
    decrate_counts = []
    cmpmod_counts = []
    durc_counts = []
    clock_counts = []
    cmpid_counts = []
    basid_counts = []
    dirtyp_counts = []
    metid_counts = []
    cfgid_counts = []
    rndid_counts = []
    provid_counts = []
    gatedup_counts = []
    ngrow_counts = []
    accsum_counts = []
    artcyc_counts = []
    tsaver_counts = []
    propwork_counts = []
    basesha_counts = []
    propcyc_counts = []
    proptest_counts = []
    acccase_counts = []
    accquote_counts = []
    idxman_counts = []
    vcsv_counts = []
    trend_counts = []
    regev_counts = []
    rep, scanned, skipped, known, frozen, bad = run(
        a.paths or None, a.since, a.baseline, require_scan=not a.paths,
        ledger_counts=ledger_counts, bind_counts=bind_counts,
        bundle_counts=bundle_counts, identity_counts=identity_counts,
        accuracy_counts=accuracy_counts, approval_counts=approval_counts,
        gate_counts=gate_counts, landed_counts=landed_counts,
        contract_counts=contract_counts, kpi_counts=kpi_counts,
        projection_counts=projection_counts, trend_counts=trend_counts,
        versions_counts=versions_counts, live_counts=live_counts,
        index_counts=index_counts, board_counts=board_counts,
        heat_counts=heat_counts, table_counts=table_counts,
        range_counts=range_counts, cv_counts=cv_counts,
        cell_counts=cell_counts, chain_counts=chain_counts,
        summary_counts=summary_counts, timeline_counts=timeline_counts,
        endpoint_counts=endpoint_counts, dot_counts=dot_counts,
        livechain_counts=livechain_counts, vtrend_counts=vtrend_counts,
        vreadme_counts=vreadme_counts, vdash_counts=vdash_counts,
        rowclaim_counts=rowclaim_counts, csvid_counts=csvid_counts,
        regdigest_counts=regdigest_counts, regproj_counts=regproj_counts,
        regtally_counts=regtally_counts, regg4_counts=regg4_counts,
        tsarith_counts=tsarith_counts, regev_counts=regev_counts,
        cfexist_counts=cfexist_counts, laperf_counts=laperf_counts,
        ladec_counts=ladec_counts, sudecl_counts=sudecl_counts,
        doccite_counts=doccite_counts, brcount_counts=brcount_counts,
        landc_counts=landc_counts, newt_counts=newt_counts,
        newtn_counts=newtn_counts, suitec_counts=suitec_counts,
        accb_counts=accb_counts, perfb_counts=perfb_counts,
        accc_counts=accc_counts, stdc_counts=stdc_counts, stdt_counts=stdt_counts,
        gatr_counts=gatr_counts, dispr_counts=dispr_counts,
        accr_counts=accr_counts, accg_counts=accg_counts,
        surv_counts=surv_counts, cmd_counts=cmd_counts,
        gcond_counts=gcond_counts, sample_counts=sample_counts,
        script_counts=script_counts, prov_counts=prov_counts,
        argv_counts=argv_counts,
        matrix_counts=matrix_counts,
        ttft_counts=ttft_counts, tput_counts=tput_counts,
        scount_counts=scount_counts, rounds_counts=rounds_counts,
        rcomp_counts=rcomp_counts, gdesign_counts=gdesign_counts,
        aacal_counts=aacal_counts, pfappend_counts=pfappend_counts,
        ratio_counts=ratio_counts, restab_counts=restab_counts,
        vidx_counts=vidx_counts, resrep_counts=resrep_counts,
        reghead_counts=reghead_counts,
        bmdoc_counts=bmdoc_counts,
        dashtal_counts=dashtal_counts,
        verprov_counts=verprov_counts,
        catfresh_counts=catfresh_counts,
        ledid_counts=ledid_counts,
        regcon_counts=regcon_counts,
        trendp_counts=trendp_counts,
        dboard_counts=dboard_counts,
        dirid_counts=dirid_counts,
        rbook_counts=rbook_counts,
        pcmd_counts=pcmd_counts,
        dcmd_counts=dcmd_counts,
        relth_counts=relth_counts,
        lclaim_counts=lclaim_counts,
        relpar_counts=relpar_counts,
        prq_counts=prq_counts,
        rbval_counts=rbval_counts,
        prdb_counts=prdb_counts,
        roster_counts=roster_counts,
        docref_counts=docref_counts,
        dref_counts=dref_counts,
        ballot_counts=ballot_counts,
        basiscit_counts=basiscit_counts,
        docgid_counts=docgid_counts,
        wfset_counts=wfset_counts,
        linec_counts=linec_counts,
        dflt_counts=dflt_counts,
        rref_counts=rref_counts,
        tcount_counts=tcount_counts,
        cih_counts=cih_counts,
        b8prov_counts=b8prov_counts,
        rawpy_counts=rawpy_counts,
        suitenote_counts=suitenote_counts,
        sibdec_counts=sibdec_counts,
        bratio_counts=bratio_counts,
        cumchain_counts=cumchain_counts,
        ntchg_counts=ntchg_counts,
        primstat_counts=primstat_counts,
        ttftmed_counts=ttftmed_counts,
        dualtp_counts=dualtp_counts,
        tokagree_counts=tokagree_counts,
        frnum_counts=frnum_counts,
        pairing_counts=pairing_counts,
        cellratio_counts=cellratio_counts, gatecfg_counts=gatecfg_counts,
        fmis_counts=fmis_counts, accprov_counts=accprov_counts,
        embacc_counts=embacc_counts,
        acccov_counts=acccov_counts,
        perfcov_counts=perfcov_counts,
        goldptr_counts=goldptr_counts,
        rowcov_counts=rowcov_counts,
        csvcov_counts=csvcov_counts,
        mancov_counts=mancov_counts,
        rawcov_counts=rawcov_counts,
        rawshape_counts=rawshape_counts,
        accexact_counts=accexact_counts,
        cmpshape_counts=cmpshape_counts,
        cmpside_counts=cmpside_counts,
        decgate_counts=decgate_counts,
        cmprnd_counts=cmprnd_counts,
        cmpinv_counts=cmpinv_counts,
        loadw_counts=loadw_counts,
        cmpcov_counts=cmpcov_counts,
        cmpsamp_counts=cmpsamp_counts,
        dirtyv_counts=dirtyv_counts,
        cmpord_counts=cmpord_counts,
        decrate_counts=decrate_counts,
        cmpmod_counts=cmpmod_counts,
        durc_counts=durc_counts,
        clock_counts=clock_counts,
        cmpid_counts=cmpid_counts,
        basid_counts=basid_counts,
        dirtyp_counts=dirtyp_counts,
        metid_counts=metid_counts,
        cfgid_counts=cfgid_counts,
        rndid_counts=rndid_counts,
        provid_counts=provid_counts,
        gatedup_counts=gatedup_counts,
        ngrow_counts=ngrow_counts,
        accsum_counts=accsum_counts,
        artcyc_counts=artcyc_counts, tsaver_counts=tsaver_counts,
        propwork_counts=propwork_counts, basesha_counts=basesha_counts,
        propcyc_counts=propcyc_counts, proptest_counts=proptest_counts,
        acccase_counts=acccase_counts, accquote_counts=accquote_counts,
        idxman_counts=idxman_counts, vcsv_counts=vcsv_counts,
        tpchain_counts=tpchain_counts,
        docdec_counts=docdec_counts,
        doclink_counts=doclink_counts,
        rawsum_counts=rawsum_counts,
        stepdec_counts=stepdec_counts,
        itlclose_counts=itlclose_counts,
        tlreq_counts=tlreq_counts,
        tracename_counts=tracename_counts,
        tracecontract_counts=tracecontract_counts,
        tracereps_counts=tracereps_counts,
        trendsum_counts=trendsum_counts,
        tracefrac_counts=tracefrac_counts,
        envelope_counts=envelope_counts,
        envgeo_counts=envgeo_counts,
        testdoc_counts=testdoc_counts)
    print(f"scanned {scanned} evidence dir(s); skipped {skipped} pre-{a.since} dir(s); "
          f"baseline frozen_at={frozen}")
    print(f"ledger: {ledger_counts[0]} row(s) read, {ledger_counts[1]} "
          f"gate_artifact(s) declared, {ledger_counts[2]} inside the archive")
    print(f"bind: {bind_counts[0]} accepted row(s) re-read against their cited "
          f"artifact, {bind_counts[1]} disagreement(s), "
          f"{bind_counts[2]} unreadable")
    print(f"bundle: {bundle_counts[0]} accepted row(s) re-read against their frozen "
          f"bundle, {bundle_counts[1]} disagreement(s), "
          f"{bundle_counts[2]} unreadable, {bundle_counts[3]} missing")
    print(f"identity: {identity_counts[0]} cited row(s) checked against their "
          f"own cycle, {identity_counts[1]} mismatch(es)")
    print(f"accuracy: {accuracy_counts[0]} accepted row(s) considered, "
          f"{accuracy_counts[1]} certificate(s) re-read, "
          f"{accuracy_counts[2]} skipped as uncited legacy, "
          f"{accuracy_counts[3]} not admitted as exact")
    print(f"approval: {approval_counts[0]} row(s) considered, "
          f"{approval_counts[1]} bindable to a decision file, "
          f"{approval_counts[2]} matched, {approval_counts[3]} unbound")
    print(f"gate-approval: {gate_counts[0]} decision dir(s) considered, "
          f"{gate_counts[1]} bindable to an artifact, {gate_counts[2]} matched, "
          f"{gate_counts[3]} legacy schema skipped")
    print(f"landed-files: {landed_counts[0]} decision dir(s) considered, "
          f"{landed_counts[1]} claim landed file(s), {landed_counts[2]} all listed "
          f"in changed_files, {landed_counts[3]} legacy skipped")
    print(f"kpi: {kpi_counts[0]} board(s) considered, {kpi_counts[1]} headline "
          f"value(s) compared, {kpi_counts[2]} matched, {kpi_counts[3]} unreadable")
    print(f"dashboard-projection: {projection_counts[0]} board(s) considered, "
          f"{projection_counts[1]} value(s) re-derived from the ledger, "
          f"{projection_counts[2]} matched, {projection_counts[3]} unreadable")
    print(f"trend-report: {trend_counts[0]} report(s) considered, "
          f"{trend_counts[1]} value(s) re-derived from the ledger, "
          f"{trend_counts[2]} matched, {trend_counts[3]} unreadable")
    print(f"dashboard-versions: {versions_counts[0]} board(s) considered, "
          f"{versions_counts[1]} value(s) re-derived from the bundles, "
          f"{versions_counts[2]} matched, {versions_counts[3]} unreadable")
    print(f"live-cycles-data: {live_counts[0]} bundle(s) considered, "
          f"{live_counts[1]} value(s) re-derived from the ledger, "
          f"{live_counts[2]} matched, {live_counts[3]} unreadable")
    print(f"ledger-index: {index_counts[0]} index(es) considered, "
          f"{index_counts[1]} value(s) re-derived from the ledger, "
          f"{index_counts[2]} matched, {index_counts[3]} unreadable")
    print(f"index-board: {board_counts[0]} board(s) considered, "
          f"{board_counts[1]} headline value(s) re-derived (the publish-commit "
          f"cell is not bound), {board_counts[2]} matched, "
          f"{board_counts[3]} unreadable")
    print(f"index-heat: {heat_counts[0]} table(s) considered, {heat_counts[1]} "
          f"column(s) re-derived from the ledger ({heat_counts[2]} ordinal/id/stamp "
          f"triples), {heat_counts[3]} matched, {heat_counts[4]} unreadable")
    print(f"index-table: {table_counts[0]} table(s) considered, {table_counts[1]} "
          f"row(s), {table_counts[2]} value(s) re-derived from the ledger, "
          f"{table_counts[3]} matched, {table_counts[4]} unreadable")
    print(f"index-ranges: {range_counts[0]} table(s) considered, {range_counts[1]} "
          f"row(s), {range_counts[2]} measured cell(s) re-derived (max CV and "
          f"reason stay unbound), {range_counts[3]} matched, "
          f"{range_counts[4]} unreadable")
    print(f"index-cv-reason: {cv_counts[0]} table(s) considered, {cv_counts[1]} "
          f"row(s), {cv_counts[2]} cell(s) re-derived (max CV + both reason "
          f"renderings), {cv_counts[3]} matched, {cv_counts[4]} unreadable")
    print(f"index-heat-cells: {cell_counts[0]} table(s) considered, "
          f"{cell_counts[1]} cell(s), {cell_counts[2]} value(s) re-derived from "
          f"the ledger, {cell_counts[3]} matched, {cell_counts[4]} unreadable")
    print(f"dashboard-chain: {chain_counts[0]} board(s) considered, "
          f"{chain_counts[1]} row(s), {chain_counts[2]} value(s) re-derived from "
          f"the board's own rows, {chain_counts[3]} matched, "
          f"{chain_counts[4]} unreadable")
    print(f"dashboard-summary: {summary_counts[0]} board(s) considered, "
          f"{summary_counts[1]} value(s) re-derived from the board's own rows, "
          f"{summary_counts[2]} matched, {summary_counts[3]} unreadable")
    print(f"index-timeline: {timeline_counts[0]} strip(s) considered, "
          f"{timeline_counts[1]} chip(s), {timeline_counts[2]} value(s) re-derived "
          f"from the ledger, {timeline_counts[3]} matched, "
          f"{timeline_counts[4]} unreadable")
    print(f"trend-endpoint: {endpoint_counts[0]} document(s) read, "
          f"{endpoint_counts[1]} value(s) compared with the cited gate, "
          f"{endpoint_counts[2]} matched, {endpoint_counts[3]} unreadable")
    print(f"index-heat-decisions: {dot_counts[0]} page(s), {dot_counts[1]} dot(s), "
          f"{dot_counts[2]} value(s) compared (label + chip colour), "
          f"{dot_counts[3]} matched, {dot_counts[4]} unreadable")
    print(f"live-chain: {livechain_counts[0]} bundle(s), "
          f"{livechain_counts[1]} value(s) compared with the board, "
          f"{livechain_counts[2]} matched, {livechain_counts[3]} unreadable")
    print(f"version-readme: {vreadme_counts[0]} bundle(s), "
          f"{vreadme_counts[1]} value(s) compared with the ledger row, "
          f"{vreadme_counts[2]} matched, {vreadme_counts[3]} unreadable")
    print(f"metrics-identity: {csvid_counts[0]} bundle(s), "
          f"{csvid_counts[1]} value(s) compared with the case each row names, "
          f"{csvid_counts[2]} matched, {csvid_counts[3]} unreadable")
    print(f"artifact-row-claim: {rowclaim_counts[0]} artifact(s) state the row "
          f"count, {rowclaim_counts[1]} compared with the archive order, "
          f"{rowclaim_counts[2]} matched, {rowclaim_counts[3]} unresolved")
    print(f"version-dashboard: {vdash_counts[0]} bundle(s), "
          f"{vdash_counts[1]} value(s) compared with the archive rows, "
          f"{vdash_counts[2]} matched, {vdash_counts[3]} unreadable")
    print(f"registry-evidence: {regev_counts[0]} registr(y/ies), "
          f"{regev_counts[1]} evidence value(s) compared with the archive they point "
          f"at, {regev_counts[2]} matched, {regev_counts[3]} unreadable")
    print(f"suite-arithmetic: {tsarith_counts[0]} artifact(s) state suite numbers, "
          f"{tsarith_counts[1]} value(s) compared with the record's own counts, "
          f"{tsarith_counts[2]} matched, {tsarith_counts[3]} unreadable")
    print(f"changed-files: {cfexist_counts[0]} artifact(s) list changed file(s), "
          f"{cfexist_counts[1]} path(s) resolved against the tree, "
          f"{cfexist_counts[2]} present, {cfexist_counts[3]} unreadable")
    print(f"ledger-perf-index: {laperf_counts[0]} row(s) resolved to an artifact, "
          f"{laperf_counts[1]} headline value(s) compared with it, "
          f"{laperf_counts[2]} matched, {laperf_counts[3]} unreadable")
    print(f"ledger-decision: {ladec_counts[0]} row(s) resolved to an artifact, "
          f"{ladec_counts[1]} verdict(s) compared with it, "
          f"{ladec_counts[2]} matched, {ladec_counts[3]} unreadable")
    print(f"suite-artifact-declared: {sudecl_counts[0]} artifact(s) name a suite "
          f"artifact, {sudecl_counts[1]} citation(s) resolved against changed_files, "
          f"{sudecl_counts[2]} declared, {sudecl_counts[3]} unreadable")
    print(f"doc-citations: {doccite_counts[0]} document(s) cite code by line, "
          f"{doccite_counts[1]} citation(s) resolved against the tree, "
          f"{doccite_counts[2]} inside the file, {doccite_counts[3]} unresolved")
    print(f"ledger-branch: {brcount_counts[0]} row(s) state a branch, "
          f"{brcount_counts[1]} cycle branch(es) cited, {brcount_counts[2]} exist "
          f"as local refs, {brcount_counts[3]} missing")
    print(f"decision-landed: {landc_counts[0]} decision file(s) carry an approved "
          f"block, {landc_counts[1]} state a landed commit, {landc_counts[2]} spell "
          f"a full SHA, {landc_counts[3]} unresolvable")
    print(f"new-tests: {newt_counts[0]} suite artifact(s) name new tests, "
          f"{newt_counts[1]} entries, {newt_counts[2]} resolve to a file in the "
          f"tree, {newt_counts[3]} missing")
    print(f"new-test-names: {newtn_counts[0]} node id(s) name a file and a "
          f"test, {newtn_counts[1]} file(s) present, {newtn_counts[2]} still "
          f"define the test, {newtn_counts[3]} do not")
    print(f"suite-count: {suitec_counts[0]} gate dir(s) state both counts, "
          f"{suitec_counts[1]} agree, {suitec_counts[2]} disagree")
    print(f"accuracy-backing: {accb_counts[0]} row(s) claim an accuracy "
          f"result, {accb_counts[1]} backed by gates/<id>/accuracy.json, "
          f"{accb_counts[2]} unbacked")
    print(f"perf-backing: {perfb_counts[0]} row(s) state a measured index, "
          f"{perfb_counts[1]} backed by gates/<id>/comparison.json, "
          f"{perfb_counts[2]} unbacked")
    print(f"accuracy-content: {accc_counts[0]} row(s) compared with their "
          f"accuracy.json, {accc_counts[1]} field(s) asserted, "
          f"{accc_counts[2]} contradicted")
    print(f"standard-thresholds: {stdt_counts[0]} documented threshold(s) "
          f"compared with scripts/run_gate.py, {stdt_counts[1]} agree, "
          f"{stdt_counts[2]} drift")
    print(f"surviving-samples: {surv_counts[0]} comparison(s) with a raw.json, "
          f"{surv_counts[1]} kept value(s) traced into it, {surv_counts[2]} not found")
    print(f"gate-conditions: {gcond_counts[0]} row(s) with a recorded config, "
          f"{gcond_counts[1]} value(s) compared with scripts/run_gate.py, "
          f"{gcond_counts[2]} drift")
    print(f"gate-script-identity: {script_counts[0]} row(s) with a gate-script "
          f"digest, {script_counts[1]} resolved to a committed revision, "
          f"{script_counts[2]} unresolved")
    print(f"accuracy-provenance: {prov_counts[0]} row(s) with an accuracy digest, "
          f"{prov_counts[1]} identities compared, {prov_counts[2]} disagreement(s)")
    print(f"gate-invocation: {argv_counts[0]} row(s) with a command line, "
          f"{argv_counts[1]} identities compared, {argv_counts[2]} drift")
    print(f"sample-matrix: {matrix_counts[0]} row(s) examined, "
          f"{matrix_counts[1]} identities compared, {matrix_counts[2]} drift")
    print(f"ttft-percentile: {ttft_counts[0]} row(s) with a TTFT vector, "
          f"{ttft_counts[1]} identities compared, {ttft_counts[2]} drift")
    print(f"throughput-median: {tput_counts[0]} row(s) with a throughput vector, "
          f"{tput_counts[1]} identities compared, {tput_counts[2]} drift")
    print(f"sample-count: {scount_counts[0]} row(s) with a sample vector, "
          f"{scount_counts[1]} count(s) compared, {scount_counts[2]} drift")
    print(f"round-inventory: {rounds_counts[0]} row(s) with stored rounds, "
          f"{rounds_counts[1]} identit(ies) compared with config.rounds, "
          f"{rounds_counts[2]} drift")
    print(f"round-completeness: {rcomp_counts[0]} row(s) with stored rounds, "
          f"{rcomp_counts[1]} identit(ies) compared with the declared cases, "
          f"{rcomp_counts[2]} drift")
    print(f"golden-design: {gdesign_counts[0]} golden file(s) read, "
          f"{gdesign_counts[1]} design identit(ies) recounted, "
          f"{gdesign_counts[2]} drift")
    print(f"aa-calibration: {aacal_counts[0]} calibration file(s) read, "
          f"{aacal_counts[1]} identit(ies) replayed, {aacal_counts[2]} drift")
    print(f"post-freeze-append: {pfappend_counts[0]} calibration file(s) read, "
          f"{pfappend_counts[1]} identit(ies) replayed, {pfappend_counts[2]} drift")
    print(f"ratio-arithmetic: {ratio_counts[0]} row(s) with a ratio, "
          f"{ratio_counts[1]} quotient(s) replayed, {ratio_counts[2]} drift")
    print(f"registry-table: {restab_counts[0]} table row(s) read, "
          f"{restab_counts[1]} cell(s) compared, {restab_counts[2]} drift")
    print(f"versions-index: {vidx_counts[0]} bundle(s) read, "
          f"{vidx_counts[1]} identit(ies) replayed from the manifests, "
          f"{vidx_counts[2]} drift")
    print(f"results-report: {resrep_counts[0]} line(s) read, "
          f"{resrep_counts[1]} line(s) compared with the writer's render, "
          f"{resrep_counts[2]} drift")
    print(f"registry-headline: {reghead_counts[0]} line(s) read, "
          f"{reghead_counts[1]} count claim(s) compared with gate_registry.json, "
          f"{reghead_counts[2]} drift")
    print(f"benchmark-doc: {bmdoc_counts[0]} line(s) read, "
          f"{bmdoc_counts[1]} harness claim(s) compared with bench_cpu.py/make_report.py, "
          f"{bmdoc_counts[2]} drift")
    print(f"dashboard-tallies: {dashtal_counts[0]} ledger row(s) read, "
          f"{dashtal_counts[1]} total(s) compared with dashboard.json, "
          f"{dashtal_counts[2]} drift")
    print(f"version-provenance: {verprov_counts[0]} catalogued version(s) read, "
          f"{verprov_counts[1]} field(s) joined with the ledger row, "
          f"{verprov_counts[2]} drift")
    print(f"catalogue-clock: {catfresh_counts[0]} dated version(s) read, "
          f"updated_at compared with the newest entry, "
          f"{catfresh_counts[2]} drift")
    print(f"ledger-identities: {ledid_counts[0]} ledger file(s) read, "
          f"{ledid_counts[1]} identity check(s) against their own names, "
          f"{ledid_counts[2]} drift")
    print(f"registry-contract: {regcon_counts[0]} registry read, "
          f"{regcon_counts[1]} self-description field(s) compared with "
          f"scripts/gate_registry.py, {regcon_counts[2]} drift")
    print(f"bundle-trend: {trendp_counts[0]} bundle(s) read, "
          f"{trendp_counts[1]} curve claim(s) re-derived from the ledger, "
          f"{trendp_counts[2]} drift")
    print(f"bundle-dashboard: {dboard_counts[0]} board(s) read, "
          f"{dboard_counts[1]} claim(s) compared with the manifest beside them, "
          f"{dboard_counts[2]} drift")
    print(f"gate-dir-identity: {dirid_counts[0]} gate dir(s) read, "
          f"{dirid_counts[1]} in-directory cycle claim(s) checked against the dir name, "
          f"{dirid_counts[2]} drift")
    print(f"runbook-commands: {rbook_counts[0]} documented script(s) read, "
          f"{rbook_counts[1]} documented flag(s) checked against their argparse, "
          f"{rbook_counts[2]} drift")
    print(f"prompt-commands: {pcmd_counts[0]} documented script(s) read, "
          f"{pcmd_counts[1]} documented flag(s) checked against their argparse, "
          f"{pcmd_counts[2]} drift")
    print(f"docs-commands: {dcmd_counts[0]} documented script(s) read, "
          f"{dcmd_counts[1]} documented flag(s) checked against their argparse, "
          f"{dcmd_counts[2]} drift")
    print(f"release-thresholds: {relth_counts[0]} threshold(s) stated, "
          f"{relth_counts[1]} compared with the gate code, "
          f"{relth_counts[2]} drift")
    print(f"ledger-archive-claims: {lclaim_counts[0]} archive-count claim(s) read, "
          f"{lclaim_counts[1]} matching the row's own position, "
          f"{lclaim_counts[2]} drift")
    print(f"release-parameters: {relpar_counts[0]} documented setting(s) read, "
          f"{relpar_counts[1]} stated value(s) compared with the gate defaults, "
          f"{relpar_counts[2]} drift")
    print(f"prompt-requirements: {prq_counts[0]} requirement(s) read, "
          f"{prq_counts[1]} stated value(s) compared with the gate and golden, "
          f"{prq_counts[2]} drift")
    print(f"runbook-gate-values: {rbval_counts[0]} requirement(s) read, "
          f"{rbval_counts[1]} stated value(s) compared with the gate defaults, "
          f"{rbval_counts[2]} drift")
    print(f"proposal-decision-binding: {prdb_counts[0]} claim(s) read, "
          f"{prdb_counts[1]} matching the artifact's own filing record and its ledger row, "
          f"{prdb_counts[2]} drift")
    print(f"specialist-roster: {roster_counts[0]} claim(s) read, "
          f"{roster_counts[1]} matching the numbered roster in docs/TEAM_PROTOCOL.md, "
          f"{roster_counts[2]} drift")
    print(f"document-references: {docref_counts[0]} name(s) read in the four cycle documents, "
          f"{docref_counts[1]} resolving to a file in the tree, {docref_counts[2]} drift")
    print(f"decision-references: {dref_counts[0]} claim(s) read in the ballot and decision packet, "
          f"{dref_counts[1]} resolving to a file or a citing document, {dref_counts[2]} drift")
    print(f"ballot-evidence: {ballot_counts[0]} priced cell(s) read in docs/BALLOT_GATE.md, "
          f"{ballot_counts[1]} matching benchmarks/results/gates/143007/ballot_cost.json, "
          f"{ballot_counts[2]} drift")
    print(f"basis-citations: {basiscit_counts[0]} row id(s) named in a gate artifact's b8_basis, "
          f"{basiscit_counts[1]} resolving to a ledger row in the archive, {basiscit_counts[2]} missing")
    print(f"doc-gate-ids: {docgid_counts[0]} gate id(s) cited by a document under docs/, "
          f"{docgid_counts[1]} resolving to a gate directory, {docgid_counts[2]} missing")
    print(f"workflow-gate-settings: {wfset_counts[0]} setting(s) read, "
          f"{wfset_counts[1]} matching the gate tool and the release standard, "
          f"{wfset_counts[2]} drift")
    print(f"code-line-citations: {linec_counts[0]} file:line citation(s) in docs/, "
          f"{linec_counts[1]} resolving to an existing line, {linec_counts[2]} past the end")
    print(f"documented-defaults: {dflt_counts[0]} default(s) stated by README.md, "
          f"{dflt_counts[1]} matching the code, {dflt_counts[2]} drift")
    print(f"readme-references: {rref_counts[0]} command/file reference(s) in README.md, "
          f"{rref_counts[1]} resolving, {rref_counts[2]} missing")
    print(f"readme-test-count: {tcount_counts[0]} test-count claim(s) in README.md, "
          f"{tcount_counts[1]} matching the collected count, {tcount_counts[2]} off")
    print(f"ci-harness-claims: {cih_counts[0]} claim(s) in .github/workflows/ci.yml, "
          f"{cih_counts[1]} holding, {cih_counts[2]} drifted")
    print(f"b8-provenance: {b8prov_counts[0]} self-identified B8 source(s), "
          f"{b8prov_counts[1]} matching the frozen candidate, {b8prov_counts[2]} drifted")
    print(f"pytest-raw: {rawpy_counts[0]} tally claim(s) in shipped pytest.json files, "
          f"{rawpy_counts[1]} agreeing with the summary line, {rawpy_counts[2]} contradicting it")
    print(f"suite-note: {suitenote_counts[0]} arithmetic claim(s) in test_suite notes, "
          f"{suitenote_counts[1]} holding, {suitenote_counts[2]} contradicted by the row")
    print(f"sibling-decision: {sibdec_counts[0]} field(s) recorded by both copies, "
          f"{sibdec_counts[1]} agreeing, {sibdec_counts[2]} disagreeing")
    print(f"bundle-ratio: {bratio_counts[0]} ratio(s) stored beside their pair, "
          f"{bratio_counts[1]} re-derived, {bratio_counts[2]} not the ratio of the pair")
    print(f"cumulative-chain: {cumchain_counts[0]} bundle(s) carry a product, "
          f"{cumchain_counts[1]} re-multiplied, {cumchain_counts[2]} not the "
          f"product of the chain")
    print(f"new-tests-changed: {ntchg_counts[0]} new_test path(s), "
          f"{ntchg_counts[1]} listed by the row that added them, "
          f"{ntchg_counts[2]} not")
    print(f"primary-statistic: {primstat_counts[0]} case arm(s) carry a scalar beside "
          f"their sample, {primstat_counts[1]} are its median, {primstat_counts[2]} are not")
    print(f"ttft-p50: {ttftmed_counts[0]} case arm(s) carry a latency beside their sample, "
          f"{ttftmed_counts[1]} are its median, {ttftmed_counts[2]} are not")
    print(f"decode-dual: {dualtp_counts[0]} decode case arm(s) publish a speed twice, "
          f"{dualtp_counts[1]} agree, {dualtp_counts[2]} do not")
    print(f"token-agreement: {tokagree_counts[0]} accuracy file(s) state a ratio, "
          f"{tokagree_counts[1]} follow from their ids, {tokagree_counts[2]} do not")
    print(f"failure-reason-numbers: {frnum_counts[0]} gate reason line(s) quote a pair, "
          f"{frnum_counts[1]} numbers compared, {frnum_counts[2]} contradicted")
    print(f"sample-pairing: {pairing_counts[0]} cell(s) keep both vectors, "
          f"{pairing_counts[1]} pairing(s) compared, {pairing_counts[2]} contradicted")
    print(f"cell-ratio: {cellratio_counts[0]} case cell(s) store a ratio, "
          f"{cellratio_counts[1]} re-divided, {cellratio_counts[2]} contradicted")
    print(f"gate-config-frozen: {gatecfg_counts[0]} gate artifact(s) record a "
          f"config, {gatecfg_counts[1]} value(s) compared with run_gate.py, "
          f"{gatecfg_counts[2]} drifted")
    print(f"first-mismatch: {fmis_counts[0]} accuracy case(s) name a first "
          f"mismatch, {fmis_counts[1]} recomputed from the tokens, "
          f"{fmis_counts[2]} contradicted")
    print(f"accuracy-branch: {accprov_counts[0]} accuracy artifact(s) paired with "
          f"their row, {accprov_counts[1]} branch(es) compared, "
          f"{accprov_counts[2]} contradicted")
    print(f"embedded-accuracy: {embacc_counts[0]} gate artifact(s) embed a report, "
          f"{embacc_counts[1]} value(s) compared with the sibling accuracy.json, "
          f"{embacc_counts[2]} contradicted")
    print(f"accuracy-case-coverage: {acccov_counts[0]} accuracy report(s) read, "
          f"{acccov_counts[1]} compared with the golden's case list, "
          f"{acccov_counts[2]} drifted")
    print(f"perf-case-coverage: {perfcov_counts[0]} comparison(s) read, "
          f"{perfcov_counts[1]} case list(s) compared with the frozen three, "
          f"{perfcov_counts[2]} drifted")
    print(f"gate-golden-pointer: {goldptr_counts[0]} comparison(s) read, "
          f"{goldptr_counts[1]} recorded golden pointer(s) compared with the frozen "
          f"file, {goldptr_counts[2]} drifted")
    print(f"row-case-coverage: {rowcov_counts[0]} row(s) with a metrics block, "
          f"{rowcov_counts[1]} case list(s) compared with the frozen three, "
          f"{rowcov_counts[2]} drifted")
    print(f"version-case-coverage: {csvcov_counts[0]} version bundle(s) read, "
          f"{csvcov_counts[1]} metrics.csv case set(s) compared with the frozen three, "
          f"{csvcov_counts[2]} drifted")
    print(f"bundle-case-coverage: {mancov_counts[0]} manifest(s) read, "
          f"{mancov_counts[1]} case set(s) compared, {mancov_counts[2]} drifted")
    print(f"raw-case-coverage: {rawcov_counts[0]} raw side(s) read, "
          f"{rawcov_counts[1]} case list(s) compared with the frozen three, "
          f"{rawcov_counts[2]} drifted")
    print(f"raw-sample-shape: {rawshape_counts[0]} sample(s) read, "
          f"{rawshape_counts[1]} compared with their case's measurement shape, "
          f"{rawshape_counts[2]} drifted")
    print(f"accuracy-case-exact: {accexact_counts[0]} case entry(s) with both id "
          f"lists, {accexact_counts[1]} flag(s) compared with the ids, "
          f"{accexact_counts[2]} drifted")
    print(f"comparison-metric-shape: {cmpshape_counts[0]} pooled case block(s) "
          f"read, {cmpshape_counts[1]} compared with its case's ratio shape, "
          f"{cmpshape_counts[2]} drifted")
    print(f"comparison-side-shape: {cmpside_counts[0]} pooled side(s) read, "
          f"{cmpside_counts[1]} compared with the nine measurements, "
          f"{cmpside_counts[2]} drifted")
    print(f"row-decision-gate: {decgate_counts[0]} row(s) read, "
          f"{decgate_counts[1]} G3 bit(s) compared with the row's own decision, "
          f"{decgate_counts[2]} drifted")
    print(f"comparison-round-cases: {cmprnd_counts[0]} comparison(s) read, "
          f"{cmprnd_counts[1]} round entr(ies) compared with the three cases their "
          f"index divides, {cmprnd_counts[2]} drifted")
    print(f"comparison-round-inventory: {cmpinv_counts[0]} comparison(s) read, "
          f"{cmpinv_counts[1]} identit(ies) compared with the sequence the run "
          f"performed, {cmpinv_counts[2]} drifted")
    print(f"load-witness-shape: {loadw_counts[0]} comparison(s) read, "
          f"{loadw_counts[1]} machine-load witnes(es) compared with the "
          f"os.getloadavg() triple, {loadw_counts[2]} drifted")
    print(f"comparison-case-coverage: {cmpcov_counts[0]} comparison(s) with a "
          f"metrics block, {cmpcov_counts[1]} case set(s) compared with the three "
          f"the index divides, {cmpcov_counts[2]} drifted")
    print(f"comparison-sample-pairing: {cmpsamp_counts[0]} case block(s) read, "
          f"{cmpsamp_counts[1]} identit(ies) compared with the repetition budget "
          f"stated, {cmpsamp_counts[2]} drifted")
    print(f"dirty-candidate-verdict: {dirtyv_counts[0]} comparison(s) with a "
          f"dirty flag, {dirtyv_counts[1]} flag(s) compared with the verdict the "
          f"release chain reads, {dirtyv_counts[2]} drifted")
    print(f"comparison-round-order: {cmpord_counts[0]} comparison(s) with a "
          f"measurement order, {cmpord_counts[1]} claim(s) re-read, "
          f"{cmpord_counts[2]} not what the record asserts")
    print(f"decode-overall-rate: {decrate_counts[0]} comparison(s) with a "
          f"decode cell, {decrate_counts[1]} arm(s) publishing both rates, "
          f"{decrate_counts[2]} with the overall rate above the phase")
    print(f"comparison-model: {cmpmod_counts[0]} comparison(s) name a model, "
          f"{cmpmod_counts[1]} claim(s) compared with the golden's, "
          f"{cmpmod_counts[2]} on other weights")
    print(f"gate-duration: {durc_counts[0]} comparison(s) read, "
          f"{durc_counts[1]} record both clocks, "
          f"{durc_counts[2]} with the accuracy pass longer than the gate")
    print(f"gate-clock-order: {clock_counts[0]} comparison(s) read, "
          f"{clock_counts[1]} clock claim(s) compared, "
          f"{clock_counts[2]} with the certification out of order")
    print(f"candidate-identity: {cmpid_counts[0]} comparison(s) with a ledger row, "
          f"{cmpid_counts[1]} candidate field(s) compared, "
          f"{cmpid_counts[2]} disagreeing with the row")
    print(f"baseline-identity: {basid_counts[0]} comparison(s) with a ledger row, "
          f"{basid_counts[1]} baseline field(s) compared, "
          f"{basid_counts[2]} disagreeing with the row")
    print(f"dirty-flag-pairing: {dirtyp_counts[0]} comparison(s) with a ledger row, "
          f"{dirtyp_counts[1]} dirty flag(s) compared, "
          f"{dirtyp_counts[2]} disagreeing with the row")
    print(f"row-metrics-identity: {metid_counts[0]} comparison(s) with a ledger row, "
          f"{metid_counts[1]} measured scalar(s) compared, "
          f"{metid_counts[2]} disagreeing with the row")
    print(f"config-identity: {cfgid_counts[0]} comparison(s) with a ledger row, "
          f"{cfgid_counts[1]} config value(s) compared, "
          f"{cfgid_counts[2]} disagreeing with the row")
    print(f"rounds-identity: {rndid_counts[0]} comparison(s) with a ledger row, "
          f"{rndid_counts[1]} pass(es) compared, "
          f"{rndid_counts[2]} disagreeing with the row")
    print(f"provenance-identity: {provid_counts[0]} comparison(s) with a ledger row, "
          f"{provid_counts[1]} provenance value(s) compared, "
          f"{provid_counts[2]} disagreeing with the row")
    print(f"gate-dir-copy-pairing: {gatedup_counts[0]} gate dir(s) with both files, "
          f"{gatedup_counts[1]} decision claim(s) recorded twice, "
          f"{gatedup_counts[2]} with the two copies disagreeing")
    print(f"no-gate-row-pairing: {ngrow_counts[0]} row(s) whose only artifact is a "
          f"no_gate.json, {ngrow_counts[1]} claim(s) compared with it, "
          f"{ngrow_counts[2]} disagreeing with the row")
    print(f"accuracy-summary-pairing: {accsum_counts[0]} record(s) beside a "
          f"certificate, {accsum_counts[1]} accuracy claim(s) compared, "
          f"{accsum_counts[2]} disagreeing with the certificate")
    print(f"artifact-cycle-identity: {artcyc_counts[0]} gate dir(s) read, "
          f"{artcyc_counts[1]} self-identified cycle(s) compared with the directory, "
          f"{artcyc_counts[2]} naming another cycle")
    print(f"test-suite-artifact-pointer: {tsaver_counts[0]} record(s) naming a suite "
          f"artifact, {tsaver_counts[1]} pointer(s) resolved, "
          f"{tsaver_counts[2]} not naming the file beside the record")
    print(f"proposal-landed-work: {propwork_counts[0]} proposal(s) claiming landed "
          f"work, {propwork_counts[1]} commit(s) the history resolves, "
          f"{propwork_counts[2]} naming a different patch")
    print(f"base-sha-resolvable: {basesha_counts[0]} record(s) stating a base_sha, "
          f"{basesha_counts[1]} commit(s) the history resolves, "
          f"{basesha_counts[2]} naming no object")
    print(f"proposal-cycle-identity: {propcyc_counts[0]} proposal dir(s) read, "
          f"{propcyc_counts[1]} filing(s) naming a cycle, "
          f"{propcyc_counts[2]} filed under another number")
    print(f"proposal-tests-added: {proptest_counts[0]} proposal(s) stating a test "
          f"count beside a measured suite, {proptest_counts[1]} claim(s) compared, "
          f"{proptest_counts[2]} disagreeing with the suite's growth")
    print(f"accuracy-case-ledger: {acccase_counts[0]} certificate(s) stating totals "
          f"beside a case list, {acccase_counts[1]} claim(s) re-counted, "
          f"{acccase_counts[2]} whose totals and cases disagree")
    print(f"quoted-accuracy-golden: {accquote_counts[0]} accuracy block(s) quoted outside "
          f"the certificate, {accquote_counts[1]} claim(s) re-derived, "
          f"{accquote_counts[2]} the golden does not support")
    print(f"index-manifest-quote: {idxman_counts[0]} index row(s) matched to a snapshot, "
          f"{idxman_counts[1]} field(s) compared, {idxman_counts[2]} disagreeing")
    print(f"version-metrics-csv: {vcsv_counts[0]} snapshot(s) with a table, "
          f"{vcsv_counts[1]} cell(s) compared, {vcsv_counts[2]} the manifest does not produce")
    print(f"trend-point-chain: {tpchain_counts[0]} curve(s) read, "
          f"{tpchain_counts[1]} point claim(s) recomputed, "
          f"{tpchain_counts[2]} the curve's own points do not produce")
    print(f"doc-quoted-decimal: {docdec_counts[0]} page(s) read, "
          f"{docdec_counts[1]} decimal claim(s), "
          f"{docdec_counts[2]} the archive does not carry")
    print(f"doc-link: {doclink_counts[0]} page(s) read, "
          f"{doclink_counts[1]} relative link(s), "
          f"{doclink_counts[2]} that do not resolve")
    print(f"raw-trace-summary: {rawsum_counts[0]} trace(s) read, "
          f"{rawsum_counts[1]} claim(s) recomputed, "
          f"{rawsum_counts[2]} the trace's own records do not produce")
    print(f"step-decomposition: {stepdec_counts[0]} trace(s) read, "
          f"{stepdec_counts[1]} claim(s) recomputed, "
          f"{stepdec_counts[2]} the trace's own fields do not add up to")
    print(f"request-itl-closure: {itlclose_counts[0]} request(s) read, "
          f"{itlclose_counts[1]} claim(s) recomputed, "
          f"{itlclose_counts[2]} the request's own latencies do not account for")
    print(f"timeline-request-closure: {tlreq_counts[0]} trace(s) read, "
          f"{tlreq_counts[1]} claim(s) recomputed, "
          f"{tlreq_counts[2]} the timeline and the requests disagree on")
    print(f"trace-filename: {tracename_counts[0]} trace(s) read, "
          f"{tracename_counts[1]} field(s) compared, "
          f"{tracename_counts[2]} the name and the summary disagree on")
    print(f"trace-contract: {tracecontract_counts[0]} trace(s) read, "
          f"{tracecontract_counts[1]} field(s) compared, "
          f"{tracecontract_counts[2]} the contract and the trace disagree on")
    print(f"trace-repetitions: {tracereps_counts[0]} trace(s) read, "
          f"{tracereps_counts[1]} cell(s) compared, "
          f"{tracereps_counts[2]} whose declared reps is not its run count")
    print(f"trend-summary: {trendsum_counts[0]} page(s) read, "
          f"{trendsum_counts[1]} claim(s) recomputed, "
          f"{trendsum_counts[2]} the headline and the table disagree on")
    print(f"test-docstring-arm: {testdoc_counts[0]} file(s) read, "
          f"{testdoc_counts[1]} arm id(s) resolved, "
          f"{testdoc_counts[2]} unresolved")
    print(f"env-geometry: {envgeo_counts[0]} document(s) read, "
          f"{envgeo_counts[1]} value(s) recomputed, "
          f"{envgeo_counts[2]} incoherent")
    print(f"machine-envelope: {envelope_counts[0]} block(s) read, "
          f"{envelope_counts[1]} claim(s) compared, "
          f"{envelope_counts[2]} the three snapshots disagree on")
    print(f"trace-fraction: {tracefrac_counts[0]} trace(s) read, "
          f"{tracefrac_counts[1]} field(s) compared, "
          f"{tracefrac_counts[2]} outside the unit interval")
    print(f"sampling-contract: {sample_counts[0]} runner(s) read, "
          f"{sample_counts[1]} sampling value(s) compared with "
          f"docs/RELEASE_STANDARD.md and benchmarks/golden/golden.json, "
          f"{sample_counts[2]} drift")
    print(f"gate-command: {cmd_counts[0]} row(s) with a recorded command line, "
          f"{cmd_counts[1]} identit(ies) compared with the config beside it, "
          f"{cmd_counts[2]} drift")
    print(f"accuracy-ground-truth: {accg_counts[0]} accuracy file(s) read, "
          f"{accg_counts[1]} claim(s) compared with benchmarks/golden/golden.json, "
          f"{accg_counts[2]} contradicted")
    print(f"accuracy-rows: {accr_counts[0]} accuracy file(s) read, "
          f"{accr_counts[1]} case row(s) recounted against their own token ids, "
          f"{accr_counts[2]} contradicted claim(s)")
    print(f"sample-dispersion: {dispr_counts[0]} comparison(s) read, "
          f"{dispr_counts[1]} sample/CV claim(s) re-derived from the vector beside "
          f"them, {dispr_counts[2]} contradicted")
    print(f"gate-arithmetic: {gatr_counts[0]} comparison(s) read, "
          f"{gatr_counts[1]} index(es) re-derived from their own ratios, "
          f"{gatr_counts[2]} contradicted")
    print(f"standard-contract: {stdc_counts[0]} comparison(s) and "
          f"{stdc_counts[1]} bundle(s) compared with docs/RELEASE_STANDARD.md "
          f"4.1, {stdc_counts[2]} drift(s)")
    print(f"registry-g4: {regg4_counts[0]} registr(y/ies), "
          f"{regg4_counts[1]} G4 value(s) compared with the rows they count, "
          f"{regg4_counts[2]} matched, {regg4_counts[3]} unreadable")
    print(f"registry-tallies: {regtally_counts[0]} registr(y/ies), "
          f"{regtally_counts[1]} tally value(s) compared with the entries beneath "
          f"them, {regtally_counts[2]} matched, {regtally_counts[3]} unreadable")
    print(f"registry-projection: {regproj_counts[0]} registr(y/ies), "
          f"{regproj_counts[1]} value(s) compared with the rows they project, "
          f"{regproj_counts[2]} matched, {regproj_counts[3]} unreadable")
    print(f"registry-digest: {regdigest_counts[0]} registr(y/ies), "
          f"{regdigest_counts[1]} value(s) compared with the ledger bytes, "
          f"{regdigest_counts[2]} matched, {regdigest_counts[3]} unreadable")
    print(f"version-trend: {vtrend_counts[0]} bundle(s), "
          f"{vtrend_counts[1]} value(s) compared with the frozen prefix, "
          f"{vtrend_counts[2]} matched, {vtrend_counts[3]} unreadable")
    print(f"contract: {contract_counts[0]} bundle(s) considered, "
          f"{contract_counts[1]} bindable to their row, {contract_counts[2]} matched, "
          f"{contract_counts[3]} legacy skipped (dtype is not recorded, so it is "
          f"not bound)")
    hard = [f for f in rep if f["level"] == "ERROR"]
    print(f"ERRORS: {len(hard)} ({len(hard) - len(bad)} baselined, {len(bad)} new); "
          f"WARNINGS: {len(rep) - len(hard)}")
    for f in sorted(rep, key=lambda x: (x["cycle"], x["check"])):
        mark = "KNOWN" if f["level"] == "ERROR" and f"{f['cycle']}:{f['check']}" in known else f["level"]
        print(f"  {f['cycle']:8s} {mark:5s} {f['check']:22s} {f['path']}{f['line']}: {f['msg']}")
    print("\nRESULT: " + (f"FAIL ({len(bad)} new error(s))" if bad else "PASS"))
    return 1 if bad else 0
if __name__ == "__main__":
    sys.exit(main())
