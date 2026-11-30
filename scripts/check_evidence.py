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
green claim whose own failed/errors count is non-zero; G prose ratios
(advisory). Usage: python scripts/check_evidence.py [--since CYCLE] [PATH ...]
Scans every gate dir by default; exit 1 on unbaselined errors, else 0.
A8 refuses a named path that does not exist and A9 a whole-archive root that
yields no evidence dir: a scan that examined nothing cannot report PASS.
"""
import argparse, json, math, os, re, sys
GEN2, BAR = "180002", 1.03
REQUIRED = ("cycle", "kind", "reason", "decision", "perf_index", "changed_files",
            "timed_path_untouched", "test_suite")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# A citation under these prefixes names a file this validator itself reads, so
# it is a claim about evidence rather than ordinary code history.
ARTIFACT_ROOTS = ("benchmarks/results/gates/", "benchmarks/ledger/")
BASELINE = os.path.join(HERE, "evidence_baseline.json")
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
    return set(b.get("known", [])), str(b.get("frozen_at", ""))
def run(paths=None, since=None, baseline=BASELINE, require_scan=False):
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
            if any(os.path.exists(os.path.join(p, n)) for n in ("no_gate.json", "gate.json")):
                dirs.append(p)
            elif is_modern(os.path.basename(p.rstrip("/"))):
                dirs.append(p)
            else:
                dirs += [os.path.join(p, x) for x in sorted(os.listdir(p))
                         if os.path.isdir(os.path.join(p, x))]
    scanned = skipped = 0
    for dp in sorted(set(dirs)):
        cyc = os.path.basename(dp.rstrip("/"))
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
    rep, scanned, skipped, known, frozen, bad = run(
        a.paths or None, a.since, a.baseline, require_scan=not a.paths)
    print(f"scanned {scanned} evidence dir(s); skipped {skipped} pre-{a.since} dir(s); "
          f"baseline frozen_at={frozen}")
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
