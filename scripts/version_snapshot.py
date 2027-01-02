"""Freeze one immutable performance bundle per accepted version.

Every merge into ``prerelease`` gets a directory under
``benchmarks/results/versions/vNNN/`` holding the evidence that justified it.
The bundle is written once and then left alone: the ledger is append-only, and
so are version snapshots.  Re-running the tool is a no-op unless a newer
accepted cycle exists (idempotent by ``run_id``).

Layout::

    versions/
      index.json                 # ordered catalogue, read by the dashboard
      v001/
        manifest.json            # the contract: metrics, gate, provenance
        ledger.jsonl             # the raw ledger entry, byte-for-byte
        metrics.csv              # case,baseline,candidate,ratio  (spreadsheet fuel)
        trend.json               # this cycle's point on the global curve
        dashboard.html           # self-contained board as-of this version
        README.md                # human summary, safe to paste into a PR

Usage::

    python scripts/version_snapshot.py --backfill   # create every missing snapshot
    python scripts/version_snapshot.py --latest     # only the newest accepted cycle
    python scripts/version_snapshot.py --latest --dry-run
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import (  # noqa: E402
    CASES,
    CHAIN_NOTE,
    GATE,
    LEDGER,
    VERSIONS,
    build_model,
    load_cycles,
    render_html,
)

INDEX = "index.json"
# ``manifest["reason"]`` is capped for display.  The cap used to be a bare
# ``[:600]`` with no marker, so a long reason was frozen as a partial sentence
# that nothing on disk distinguished from a complete one.
REASON_LIMIT = 600
BUNDLE_FILES = (
    "manifest.json",
    "ledger.jsonl",
    "metrics.csv",
    "trend.json",
    "dashboard.html",
    "README.md",
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _num(value) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None  # drop NaN


def _write_text_atomic(path: Path, text: str) -> None:
    """Publish ``text`` at ``path``: the old bytes or the new ones, never a prefix.

    ``path.write_text`` opens the file with ``"w"``, which truncates it *before*
    the first new byte lands.  That is fine for a file this tool renders from
    scratch, but ``--refresh-dashboards`` rewrites ``versions/vNNN/dashboard.html``
    -- a frozen bundle's own board, whose sibling README says ``内容不可回改`` and
    which is tracked by git, so ``git add -A`` would commit a torn page.  An
    interruption between ``open`` and the final flush (ENOSPC, SIGKILL/OOM, power
    loss) leaves a 0..N byte prefix of the new page, and nothing repairs it:
    ``prelease_publish`` runs ``--latest`` without ``--refresh-dashboards``, and
    the only reader that compares a board with its manifest (``check_evidence``
    A98) grades the drift a warning, so the archive still prints ``PASS``.

    The bytes are therefore staged in a temporary file in the *same* directory
    (same filesystem, so the publish is one atomic step), flushed and fsynced,
    and only then moved onto the final name with ``os.replace`` -- the same shape
    as ``record_ledger._write_entry``, ``prelease_publish._write_text_atomic`` and
    the ``versions/vNNN`` bundle publish itself.  Nothing about the success path
    changes: the bytes written are exactly ``text``, the destination keeps its
    mode, and a failure still raises rather than leaving a half-written board.
    """
    # ``mkstemp`` files are 0600; a frozen board is world-readable today, so keep
    # the destination's mode (or the 0644 a plain ``write_text`` would produce).
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    staged = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp", delete=False
    )
    try:
        with staged as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(staged.name, mode)
        os.replace(staged.name, path)
    except BaseException:
        try:
            os.unlink(staged.name)
        except OSError:
            pass
        raise


def _case_rows(cycle: dict) -> list[dict]:
    rows = []
    for case, (label, kind) in CASES.items():
        record = cycle["cases"][case]
        rows.append(
            {
                "case": case,
                "label": label,
                "kind": kind,
                "baseline": _num(record.get("baseline")),
                "candidate": _num(record.get("candidate")),
                "ratio": _num(record.get("ratio")),
            }
        )
    return rows


def _load_index(versions_dir: Path) -> dict:
    path = versions_dir / INDEX
    if path.exists():
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            data = {}
        if isinstance(data, dict):
            data.setdefault("schema_version", 1)
            data.setdefault("versions", [])
            return data
    return {"schema_version": 1, "versions": []}


class BundleError(RuntimeError):
    """A ``versions/vNNN`` bundle is missing or cannot be trusted."""


#: Only ``vNNN`` directories are version bundles.  A directory that does not
#: follow the naming scheme is not a slot the allocator can hand out, so it is
#: not a candidate for reuse either.
_VERSION_DIR_RE = re.compile(r"^v\d{3,}$")


def _bundle_dirs(versions_dir: Path) -> list[Path]:
    """Every version directory that could be a slot, sorted by name."""
    if not versions_dir.is_dir():
        return []
    return sorted(p for p in versions_dir.iterdir() if p.is_dir() and _VERSION_DIR_RE.match(p.name))


def _existing(versions_dir: Path) -> dict[str, dict]:
    """run_id -> manifest already on disk.

    Refuses (``BundleError``) instead of skipping: ``vNNN`` is immutable, so a
    manifest that cannot be read is not a free slot.  Skipping it used to make
    the allocator hand its number to the next accepted cycle, whose
    ``build_bundle`` then overwrote that directory's evidence and whose
    ``update_index`` dropped the original version -- silently, with exit 0.
    """
    found: dict[str, dict] = {}
    claimed: dict[str, Path] = {}
    owners: dict[str, Path] = {}
    for directory in _bundle_dirs(versions_dir):
        path = directory / "manifest.json"
        if not path.is_file():
            raise BundleError(
                f"{path}: no manifest.json; {directory} holds a bundle whose contract is "
                "missing (an interrupted snapshot?), refusing to reuse or overwrite an "
                "immutable version directory"
            )
        try:
            manifest = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise BundleError(f"{path}: manifest unreadable: {exc}") from exc
        if not isinstance(manifest, dict) or not manifest.get("version") or not manifest.get("run_id"):
            raise BundleError(
                f"{path}: manifest has no version/run_id; the bundle cannot be identified, "
                "refusing to guess which slot it occupies"
            )
        version = str(manifest["version"])
        run_id = str(manifest["run_id"])
        if version in claimed:
            raise BundleError(
                f"{path}: duplicate version {version!r}, already claimed by "
                f"{claimed[version] / 'manifest.json'}; two directories claim the same "
                "version, refusing to rebuild the catalogue on an ambiguous archive"
            )
        if run_id in owners:
            raise BundleError(
                f"{path}: duplicate run {run_id!r}, already frozen by "
                f"{owners[run_id] / 'manifest.json'}; one cycle cannot own two versions"
            )
        if version != directory.name:
            raise BundleError(
                f"{path}: manifest declares version {version!r} but the directory is "
                f"{directory.name!r}; refusing a bundle that lies about its slot"
            )
        # build_bundle writes ledger.jsonl and manifest.json, then the other four
        # files, so an interrupted snapshot (or a deleted/corrupted artifact) can
        # leave a manifest that parses and names a run while the bundle it
        # describes is not all there.  Accepting it made `--backfill` report
        # "N 个快照已是最新" and catalogue the next accepted cycle beside a
        # version whose manifest["files"] claims a file the directory does not
        # hold -- exit 0, so prelease_publish committed the gap.  A vNNN is
        # evidence: a partial one is a refusal, not a complete snapshot.
        missing = [name for name in BUNDLE_FILES if not (directory / name).is_file()]
        if missing:
            raise BundleError(
                f"{path}: bundle is incomplete, missing {missing}; the manifest "
                f"declares {manifest.get('files') or list(BUNDLE_FILES)} but the "
                "directory does not hold them all, refusing to catalogue or "
                "overwrite a partial immutable version directory"
            )
        claimed[version] = directory
        owners[run_id] = directory
        manifest["_dir"] = directory.name
        found[run_id] = manifest
    return found


def _ledger_path(run_id: str, ledger_dir: Path = LEDGER) -> Path | None:
    """The ledger file this cycle came from, or ``None`` if it is not there.

    ``snapshot(ledger_dir=...)`` can point at any directory, so the lookup must
    glob that directory rather than the module default: otherwise the bundle
    freezes evidence from the wrong tree (or fabricates it) while the manifest
    still claims the run it was told to snapshot.  The binding is by exact stem
    ``<run_id>.json``, because a substring glob silently picks whichever file
    sorts first when one run id is a prefix of another.
    """
    # A run id is user input (``record_ledger.py --run-id``) and
    # ``ledger_integrity`` only requires a non-empty string, so the join below
    # must not follow it out of the ledger directory: an absolute id rebases the
    # path outright and ``..`` walks up one level, and ``snapshot()`` would then
    # freeze that unrelated file into the immutable bundle as the cycle's "raw
    # ledger entry, byte-for-byte".  Only a plain filename stem is a row id.
    if not isinstance(run_id, str) or run_id in ("", ".", "..") or Path(run_id).name != run_id:
        return None
    exact = ledger_dir / f"{run_id}.json"
    if exact.is_file():
        return exact
    return None


def _ledger_entry(run_id: str, ledger_dir: Path = LEDGER) -> str:
    path = _ledger_path(run_id, ledger_dir)
    if path is None:
        return ""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:  # a --ledger-dir outside this checkout
        return str(path)


def _baseline_ref(cycle: dict) -> str:
    """The ``--baseline-ref`` the row's own gate argv recorded, else ``prerelease``.

    ``manifest["baseline_ref"]`` used to be the string literal "prerelease".  That
    is right whenever the gate ran against prerelease -- which every archived
    cycle does -- but it is a claim the writer cannot check, so a gate measured
    against another ref would freeze a manifest naming the wrong comparison.  The
    row's ``provenance.argv`` is the record: two of the eleven accepted rows carry
    the flag (the others predate provenance or omitted it, and
    ``run_gate.py --baseline-ref`` defaults to prerelease), so the literal stays
    as the fallback rather than becoming a refusal.
    """
    provenance = cycle.get("provenance") if isinstance(cycle.get("provenance"), dict) else {}
    argv = provenance.get("argv")
    if not isinstance(argv, list):
        return "prerelease"
    for index, item in enumerate(argv):
        text = str(item)
        if text == "--baseline-ref" and index + 1 < len(argv):
            return str(argv[index + 1])
        if text.startswith("--baseline-ref="):
            return text.split("=", 1)[1]
    return "prerelease"


def _gate_bar(cycle: dict) -> float:
    """The perf bar the row itself recorded, or the module constant if it did not.

    ``manifest["gate"]`` used to be ``GATE`` -- the threshold compiled into this
    writer at freeze time.  That is a claim about *this* checkout, not about the
    cycle: if the bar moves, a bundle frozen under a stricter threshold would
    still say it cleared the looser one.  Four of the eleven accepted rows carry
    ``config.min_perf_index``; the seven legacy rows predate ``config`` and the
    constant is then the only value available, which is why it stays the
    fallback rather than becoming a refusal.
    """
    config = cycle.get("config") if isinstance(cycle.get("config"), dict) else {}
    recorded = _num(config.get("min_perf_index"))
    return GATE if recorded is None else recorded


def _model_arg(cycle: dict):
    """The ``--model`` the row's own gate argv recorded, or ``None``."""
    provenance = cycle.get("provenance") if isinstance(cycle.get("provenance"), dict) else {}
    argv = provenance.get("argv")
    if not isinstance(argv, list):
        return None
    for index, item in enumerate(argv):
        text = str(item)
        if text == "--model" and index + 1 < len(argv):
            return str(argv[index + 1])
        if text.startswith("--model="):
            return text.split("=", 1)[1]
    return None


def _contract(cycle: dict) -> dict:
    """What the bundle claims it measured, taken from the row where the row says.

    ``manifest["contract"]`` was a literal: model ``Qwen3-0.6B``, fp32, cpu, 8
    threads.  It is the release's statement of the conditions every ratio in the
    bundle was produced under, and nothing on disk disputed it -- not the row,
    not a checker.  The row records two of the four: ``provenance.argv`` names
    the ``--model`` the gate was pointed at, and ``config.threads`` the thread
    count.  Both are copied when present, so a run against another checkpoint or
    another thread count freezes what it ran, not what this writer was compiled
    with.  A ``threads`` that is present but not a positive integer is *refused*
    rather than rewritten to the literal: ``_num()``'s tolerance would otherwise
    freeze a count the row never stated.  ``dtype`` and ``device`` are recorded
    nowhere in the archive and stay
    constants; the seven legacy bundles (v001-v007) predate ``provenance`` and
    ``config`` entirely, so the literal remains the fallback rather than a
    refusal.
    """
    contract = {"model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu", "threads": 8}
    model = _model_arg(cycle)
    if model:
        name = os.path.basename(model.rstrip("/")) or os.path.basename(model)
        if name:
            contract["model"] = name
    config = cycle.get("config") if isinstance(cycle.get("config"), dict) else {}
    if "threads" in config:
        # A *stated* thread count is judged raw, never laundered.  ``_num()`` plus
        # ``int()`` used to map "abc"/""/null to 8, "8"/8.0 to 8 and true to 1
        # before the positive-integer check in ``_freeze_preconditions`` could see
        # the value, so a bundle could claim a count its row never stated and no
        # reader could tell.  The predicate is the one A316 applies on the read
        # side (``scripts/check_evidence.py``), so reader and writer judge the same
        # bytes the same way; an absent key (the seven legacy rows) still falls
        # back to the literal, and a ``config`` that is not a dict is not a
        # statement at all.
        raw = config["threads"]
        if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
            raise BundleError(
                f"refusing to freeze run {cycle.get('run_id')!r}: the row states "
                f"threads={raw!r}, which is not a positive integer, although the row "
                "states the field; a bundle that names a thread count its row never "
                "stated describes a machine the run did not use, and an immutable "
                "version can never be corrected afterwards"
            )
        contract["threads"] = raw
    return contract


def _reason_full(cycle: dict) -> str:
    """The row's whole ``reason``, before the display cap."""
    return str(cycle.get("reason") or "")


def _reason(cycle: dict) -> str:
    """The reason as frozen: at most ``REASON_LIMIT`` chars.

    The bundle states why the release was cut, and the ledger keeps the whole
    sentence.  The manifest used to cut at 600 with nothing to say it had, so a
    reader could not tell half a reason from a whole one -- nine of the eleven
    archived reasons fit, and v010's does not (600 of 634 chars, frozen that
    way).  The cap stays, because the bundle is immutable and the text is for
    display; what changes is that the writer now records the original length and
    whether it cut, so the truncation is a fact in the bundle instead of a
    silence.
    """
    return _reason_full(cycle)[:REASON_LIMIT]


def _accuracy_text(accuracy) -> str:
    if not isinstance(accuracy, dict):
        return ""
    exact, total = _num(accuracy.get("exact")), _num(accuracy.get("total"))
    if exact is None or total is None:
        return ""
    return f"{int(exact)}/{int(total)}"


def _next_version(used: set[str]) -> str:
    n = 1
    while f"v{n:03d}" in used:
        n += 1
    return f"v{n:03d}"


# --------------------------------------------------------------------------- #
# bundle writers
# --------------------------------------------------------------------------- #


def _metrics_csv(cycle: dict) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["case", "label", "unit", "baseline", "candidate", "ratio_vs_baseline", "note"])
    for row in _case_rows(cycle):
        unit = "ms" if row["kind"] == "ttft" else "tok/s"
        note = "lower_is_better" if row["kind"] == "ttft" else "higher_is_better"
        writer.writerow(
            [
                row["case"],
                row["label"],
                unit,
                "" if row["baseline"] is None else f"{row['baseline']:.4f}",
                "" if row["candidate"] is None else f"{row['candidate']:.4f}",
                "" if row["ratio"] is None else f"{row['ratio']:.4f}",
                note,
            ]
        )
    return buffer.getvalue()


def _trend_json(cycles: list[dict], cycle: dict) -> str:
    history = [
        {
            "n": c["n"],
            "run_id": c["run_id"],
            "created_at": c["created_at"],
            "decision": c["decision"],
            "perf_index": c["perf_index"],
            "cumulative": c["cumulative"],
        }
        for c in cycles
        if c["n"] <= cycle["n"]
    ]
    payload = {
        "this_version_perf_index": cycle["perf_index"],
        "cumulative": cycle["cumulative"],
        "gate": _gate_bar(cycle),
        "points": history,
    }
    return json.dumps(payload, indent=1, ensure_ascii=False) + "\n"


def _chain_versions(cycles: list[dict], cycle: dict) -> int:
    """How many accepted versions the cumulative product includes by ``cycle``."""
    count = sum(1 for c in cycles if c.get("accepted") and c.get("n", 0) <= cycle["n"])
    if count < 1:
        raise BundleError(
            f"refusing to freeze a bundle for run {cycle['run_id']!r}: it is not "
            "an accepted member of the chain its README would describe"
        )
    return count


def _readme(manifest: dict, chain_versions: int) -> str:
    cases = manifest.get("cases") or {}
    lines = [
        f"# mini-vllm {manifest['version']} · run `{manifest['run_id']}`",
        "",
        f"- 合入时间：{manifest.get('created_at', '')}",
        f"- 提案：`{manifest.get('proposal_id') or '—'}` · agent `{manifest.get('agent') or '—'}`",
        f"- 候选 commit：`{manifest.get('candidate_sha') or '—'}`",
        f"- 基线 commit：`{manifest.get('baseline_sha') or '—'}`（ref `{manifest.get('baseline_ref') or 'prerelease'}`）",
        f"- perf_index：**{manifest.get('perf_index'):.4f}×**（门禁 ≥ {GATE:.2f}，当轮 ABBA 同基线）",
        f"- 累计 accepted 轮几何链乘（非端到端）：**{manifest.get('cumulative'):.3f}×**——{chain_versions} 版{CHAIN_NOTE}",
        "- 精度：" + (manifest.get("accuracy") or "—") + " · CV_max："
        + ("—" if manifest.get("cv_max") is None else f"{manifest['cv_max']}%"),
        "",
        "| case | baseline | candidate | ratio | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for case, (label, kind) in CASES.items():
        block = cases.get(case) or {}
        baseline = _num(block.get("baseline"))
        candidate = _num(block.get("candidate"))
        ratio = _num(block.get("ratio"))
        unit = "ms" if kind == "ttft" else "tok/s"
        better = "越低越好" if kind == "ttft" else "越高越好"
        lines.append(
            f"| {label} | {'—' if baseline is None else f'{baseline:.2f} {unit}'} "
            f"| {'—' if candidate is None else f'{candidate:.2f} {unit}'} "
            f"| {'—' if ratio is None else f'×{ratio:.4f}'} | {better} |"
        )
    lines += [
        "",
        "## 本目录内容",
        "",
        "- `manifest.json` — 版本契约（指标、门禁、commit、环境），看板直接读它",
        "- `ledger.jsonl` — 该轮原始 ledger 条目，逐字节拷贝，未加工",
        "- `metrics.csv` — 三 case 的 baseline/candidate/ratio，可直接进表格",
        "- `trend.json` — 该版本在全局曲线上的位置（截至本轮的完整序列）",
        "- `dashboard.html` — 截至本版本的看板快照，`file://` 可直接打开",
        "",
        f"原始证据：`{manifest.get('ledger_entry')}`",
        "",
        f"_由 `scripts/version_snapshot.py` 生成于 {manifest.get('snapshot_at', '')}，内容不可回改。_",
        "",
    ]
    return "\n".join(lines)


def _version_dashboard(cycles: list[dict], cycle: dict, manifest: dict) -> str:
    prefix = [c for c in cycles if c["n"] <= cycle["n"]]
    # The page must describe the version it belongs to, not today's HEAD.
    meta = {
        "branch": "prerelease",
        "head_sha": manifest.get("candidate_sha") or "",
        "head_subject": f"{manifest['version']} · {manifest['run_id']} · 已合入",
        "dirty": False,
    }
    model = build_model(prefix, [manifest], meta)
    # Two callers feed this renderer: the freeze itself, and --refresh-dashboards,
    # which rewrites an existing vNNN/dashboard.html in place to apply a template
    # fix.  ``build_model`` stamps ``generated_at`` from the wall clock
    # (make_dashboard.py:874), so a refresh used to walk every archived board's
    # badge forward to the day it ran -- measured on the real archive: 11/11
    # boards moved, e.g. v011 2026-12-03T03:37:08+0800 -> the run's day -- while
    # the sibling README.md in the same immutable bundle kept stamping
    # ``manifest['snapshot_at']`` and says 内容不可回改.  Two files of one frozen
    # bundle then disagreed about when it was frozen, and the flag's own help
    # scopes it to "template fixes only".  Pin the one clock the bundle already
    # carries -- set before this render in ``build_bundle`` -- so refreshing a
    # template-current bundle is byte-identical.
    model["generated_at"] = manifest.get("snapshot_at") or model["generated_at"]
    title = f"mini-vllm {manifest['version']} · 版本快照"
    subtitle = f"{manifest['run_id']} · ×{manifest['perf_index']:.4f} · 截至第 {cycle['n']} 轮"
    return render_html(model, title=title, subtitle=subtitle)


def _freeze_preconditions(cycle: dict, version: str, ledger_dir: Path = LEDGER) -> Path:
    """Everything a frozen bundle must name, resolved without writing anything.

    The rules live here, in one copy, because two callers need them: the freeze
    itself (``build_bundle``) and ``snapshot()``'s pre-pass.  They used to sit
    only in ``build_bundle``, i.e. after the ``--refresh-dashboards`` loop had
    already rewritten frozen boards and after an earlier pending cycle had
    already been published -- so a run that refused still left immutable
    evidence mutated (measured on a copy of the real archive: 8 of 11 boards
    rewritten, and a ``--backfill`` that published ``v012`` while the catalogue
    stayed at ``count=11 / latest=v011``), while ``main`` printed "nothing was
    changed".  Raising from here first makes the refusal write-free.
    """
    # Resolve the evidence before creating the bundle: a version directory is
    # immutable, so a bundle must never be left on disk whose ledger.jsonl is a
    # re-serialization of the loaded cycle instead of the file the cycle came
    # from.  Failing here keeps the cycle pending (``_existing`` needs a
    # manifest) and lets the next run retry against a repaired ledger.
    source = _ledger_path(cycle["run_id"], ledger_dir)
    if source is None:
        raise FileNotFoundError(
            f"no ledger file for run {cycle['run_id']!r} in {ledger_dir}; "
            "refusing to freeze a version bundle whose evidence is not on disk"
        )
    # A bundle is immutable and only the freeze can still refuse it.  A row with
    # no sha is not a blank field by the time it reaches here: ``load_cycles``
    # derives ``sha``/``base_sha`` through ``_short_sha``, which substitutes the
    # em dash for an empty, missing or non-string sha.  Writing that sentinel into
    # ``manifest.json`` used to be *invisible* rather than wrong-looking, because
    # ``check_evidence._a13_short`` re-applies the same substitution to the row it
    # compares against -- so a bundle that named no code at all matched forever.
    # Every accepted row in the archive carries both fields; the dash never is one.
    for field, key in (("candidate_sha", "sha"), ("baseline_sha", "base_sha")):
        identity = str(cycle.get(key) or "").strip()
        if not identity or identity == "—":
            raise BundleError(
                f"refusing to freeze {version}: run {cycle['run_id']!r} carries no "
                f"{field}; a frozen bundle must name the code it measured"
            )
    # Same reason as the shas above, one fact further: the manifest's
    # ``proposal_id`` is what the release cites as the TL's approval, and every
    # later reader (registry, trend, dashboard, A13) repeats it.  ``load_cycles``
    # turns a missing value into "", so a row recorded without the flag freezes a
    # release whose approval cannot be named -- permanently, and with nothing on
    # disk that contradicts it.  46 archived rows are blank, all of them
    # rejected; every accepted row names its proposal.
    proposal_id = str(cycle.get("proposal_id") or "").strip()
    if not proposal_id:
        raise BundleError(
            f"refusing to freeze {version}: run {cycle['run_id']!r} names no "
            "proposal_id; a frozen release bundle must name the approval it cites"
        )
    # The contract is the one statement in the manifest the writer types in:
    # ``_contract`` builds four keys, two copied from the row and two constants,
    # and only ``build_bundle`` ever puts them on disk.  Nothing checked them, so
    # a partial contract could be frozen -- and a version directory is never
    # rewritten, so A20 could only accuse it afterwards ("a key absent from an
    # immutable version can never be added").  Ask A20's own question here, while
    # the run can still be refused without writing.
    contract = _contract(cycle)
    if not isinstance(contract, dict):
        raise BundleError(
            f"refusing to freeze {version}: run {cycle['run_id']!r} would freeze "
            f"a contract that is {type(contract).__name__}, not an object; every "
            "frozen bundle must state model, dtype, device and threads, and a "
            "key absent from an immutable version can never be added afterwards"
        )
    absent = [key for key in CONTRACT_KEYS if contract.get(key) is None]
    if absent:
        raise BundleError(
            f"refusing to freeze {version}: run {cycle['run_id']!r} would freeze "
            f"a contract that does not state {', '.join(absent)}; every frozen "
            "bundle must state model, dtype, device and threads, and a key absent "
            "from an immutable version can never be added afterwards"
        )
    # Presence is not usability.  ``""`` and ``0`` are stated keys, so the check
    # above lets them through and the bundle is frozen -- and a version directory
    # is never rewritten, so nothing can repair it afterwards.  Measured: A20
    # accepts a frozen ``{"dtype": "", ...}`` as "matched" (counts [1, 1, 1, 0, 0]),
    # because presence passes and its value is deliberately unbound, so the freeze
    # is the only place this can be caught.
    #
    # Which keys can be judged here is not a matter of taste.  ``model`` and
    # ``threads`` are copied from the row and fall back to this writer's literal
    # when the row records neither -- the seven legacy rows do exactly that -- so a
    # rule that asked *where* the value came from would audit the fallback as if it
    # were the row's own statement, i.e. it would need the row's history to mean
    # anything.  ``dtype`` and ``device`` come from no row at all (A20 states the
    # archive records no dtype), so their only source is this writer's literal:
    # blank or non-text there is a writer defect, which is exactly what this
    # refuses.  ``threads`` is judged below by its value alone -- the literal 8 and
    # a stated 8 are the same 8, so nothing about the fallback is being audited --
    # and a text-shaped rule there would refuse all 11 bundles, legacy and bindable
    # alike, which is why its rule is arithmetic instead.
    unusable = [
        key
        for key in CONTRACT_LITERAL_KEYS
        if not isinstance(contract.get(key), str) or not contract.get(key).strip()
    ]
    if unusable:
        detail = ", ".join(f"{key}={contract.get(key)!r}" for key in unusable)
        raise BundleError(
            f"refusing to freeze {version}: run {cycle['run_id']!r} would freeze "
            f"a contract that states {detail}, not a non-empty string; dtype and "
            "device are this writer's own literals -- no row records either -- so a "
            "blank one is a defect in the writer, and an immutable version can "
            "never be corrected afterwards"
        )
    # The residue the clause above left open (runbook §7.361.G#1).  ``threads`` is
    # not a writer literal in the bindable case: it is the row's own
    # ``config.threads``, which is why the sentence above declines to judge it by
    # *provenance*.  By *value* it can be judged, and at HEAD it is not: measured,
    # a row stating ``config.threads = 0`` freezes ``threads: 0`` and one stating
    # ``-1`` freezes ``-1``, and A20 calls both matched (counts [1, 1, 1, 0, 0], 0
    # errors) because presence passes and its agreement check finds the frozen
    # value equal to the row's own.  So the reader cannot see it either, and a
    # version directory is never rewritten.
    #
    # The predicate is the runtime's own: torch raises ``set_num_threads expects a
    # positive integer`` for 0 and -1 (measured), and the gate arms the count at
    # ``bench_gate.py:298``, so no successful run can produce one.  ``bool`` is
    # named first because ``True`` is an ``int`` and ``True == 1``; ``_contract``
    # no longer launders one into ``1`` (it refuses a stated ``True``, §7.367), so
    # this arm is what a hand-written or older bundle would meet.
    # Nothing legitimate is refused: 11/11 frozen bundles state 8, all 71 ledger
    # rows that state a thread count state int 8 (66 when §7.362 measured this),
    # and the seven legacy rows still freeze the literal (measured).
    threads = contract.get("threads")
    if isinstance(threads, bool) or not isinstance(threads, int) or threads <= 0:
        raise BundleError(
            f"refusing to freeze {version}: run {cycle['run_id']!r} would freeze "
            f"a contract that states threads={threads!r}, not a positive integer; "
            "a bundle that names no usable thread count describes a run that could "
            "not have happened, and an immutable version can never be corrected "
            "afterwards"
        )
    return source


# The two names this writer types in as literals, and the only two whose value
# ``_freeze_preconditions`` can judge without inventing history: ``model`` and
# ``threads`` are copied from the accepted row (``provenance.argv``'s ``--model``,
# ``config.threads``) and fall back to these literals for the seven legacy rows.
CONTRACT_LITERAL_KEYS = ("dtype", "device")


# The four names a frozen contract must state, in the order every reader quotes
# them.  A copy of the checker's ``A20_CONTRACT_KEYS`` instead of an import: the
# writer must not depend on the reader that later audits it, and the two copies
# are pinned together by ``tests/test_version_snapshot_contract_presence.py``.
CONTRACT_KEYS = ("model", "dtype", "device", "threads")


def build_bundle(
    cycle: dict,
    cycles: list[dict],
    version: str,
    versions_dir: Path,
    ledger_dir: Path = LEDGER,
) -> dict:
    source = _freeze_preconditions(cycle, version, ledger_dir)
    metrics = cycle["cases"]
    manifest = {
        "schema_version": 1,
        "version": version,
        "run_id": cycle["run_id"],
        "created_at": cycle["created_at"],
        "snapshot_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cycle": cycle["n"],
        "decision": cycle["decision"],
        "perf_index": cycle["perf_index"],
        "cumulative": cycle["cumulative"],
        "candidate_sha": cycle.get("sha") or "",
        "baseline_sha": cycle.get("base_sha") or "",
        # The full commit, beside the 8-char display prefix the older bundles
        # froze.  ``load_cycles`` keeps the truncated form for the dashboard, and
        # a bundle that records only that prefix can never be checked past it --
        # so the identity is recorded twice and A13 requires the two to agree.
        "candidate_sha_full": cycle.get("sha_full") or "",
        "baseline_sha_full": cycle.get("base_sha_full") or "",
        "baseline_ref": _baseline_ref(cycle),
        "proposal_id": cycle.get("proposal_id") or "",
        "agent": cycle.get("agent") or "",
        "accuracy": _accuracy_text(cycle.get("accuracy")),
        "cv_max": round(cycle["cv_max"] * 100, 2) if _num(cycle.get("cv_max")) else None,
        "reason": _reason(cycle),
        "reason_chars": len(_reason_full(cycle)),
        "reason_truncated": len(_reason_full(cycle)) > REASON_LIMIT,
        "cases": {
            case: {
                "baseline": _num(metrics[case]["baseline"]),
                "candidate": _num(metrics[case]["candidate"]),
                "ratio": next(r["ratio"] for r in _case_rows(cycle) if r["case"] == case),
            }
            for case in CASES
        },
        "gate": _gate_bar(cycle),
        "contract": _contract(cycle),
        "ledger_entry": _ledger_entry(cycle["run_id"], ledger_dir),
        "files": list(BUNDLE_FILES),
    }

    target = versions_dir / version
    if target.exists():
        # ``_existing`` already refuses occupied slots; this is the last line of
        # defence against overwriting an immutable bundle.
        raise BundleError(f"{target}: version directory already exists; refusing to overwrite it")
    # Stage the whole bundle in a hidden sibling directory and publish it with a
    # single rename.  The six files used to be written straight into the final
    # vNNN, so an interruption (or a full disk) left a directory with no
    # manifest.json -- a state ``_existing`` refuses forever: every later
    # ``--backfill`` and every ``prelease_publish.py --run-id`` exits 1 while
    # ``--check`` still prints "up to date" and exits 0, the unit suite stays
    # green, and the cycle's own ``git add -A`` commits the half-built slot into
    # prerelease.  Because a vNNN must never be rewritten, the only repair is a
    # manual ``rm -rf`` of an already-pushed directory.  A POSIX rename is
    # atomic: after it, the slot is either absent or complete, and a crash can
    # only leave the hidden staging directory that ``snapshot()`` sweeps.
    staging = versions_dir / f".tmp-{version}-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        shutil.copyfile(source, staging / "ledger.jsonl")
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
        (staging / "metrics.csv").write_text(_metrics_csv(cycle))
        (staging / "trend.json").write_text(_trend_json(cycles, cycle))
        (staging / "README.md").write_text(
            _readme(manifest, _chain_versions(cycles, cycle))
        )
        (staging / "dashboard.html").write_text(_version_dashboard(cycles, cycle, manifest))
        os.rename(staging, target)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return manifest


def update_index(versions_dir: Path, manifests: list[dict]) -> dict:
    """Catalogue rebuilt from manifests on disk, ordered by version."""
    ordered = sorted(manifests, key=lambda m: str(m.get("version")))
    index = {
        "schema_version": 1,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "count": len(ordered),
        "latest": ordered[-1]["version"] if ordered else None,
        "versions": [
            {
                "version": m["version"],
                "run_id": m["run_id"],
                "created_at": m["created_at"],
                "cycle": m.get("cycle"),
                "perf_index": m.get("perf_index"),
                "cumulative": m.get("cumulative"),
                "candidate_sha": m.get("candidate_sha"),
                "proposal_id": m.get("proposal_id"),
                "cases": m.get("cases"),
            }
            for m in ordered
        ],
    }
    path = versions_dir / INDEX
    payload = {k: v for k, v in index.items() if k != "updated_at"}
    if path.exists():
        try:
            previous = json.loads(path.read_text())
        except json.JSONDecodeError:
            previous = {}
        # The catalogue is *derived* from the manifests above, so a file that
        # parses to something that is not an object carries nothing worth
        # preserving -- rebuild it instead of calling .items() on a list.  A
        # writing run reaches this first: prelease_publish.py step 1 spawns
        # ``version_snapshot.py --latest`` before its summary, so the old
        # AttributeError aborted the publish with a traceback naming no file.
        if not isinstance(previous, dict):
            previous = {}
        if {k: v for k, v in previous.items() if k != "updated_at"} == payload:
            return previous  # nothing changed: do not dirty the tree every cycle
    path.write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n")
    return index


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def snapshot(
    *,
    ledger_dir: Path = LEDGER,
    versions_dir: Path = VERSIONS,
    latest_only: bool = False,
    dry_run: bool = False,
    refresh_dashboards: bool = False,
) -> dict:
    cycles = load_cycles(ledger_dir)
    accepted = [c for c in cycles if c["accepted"]]
    # Blocking a bad publish is not enough if its leftovers persist: a crashed
    # build leaves only its hidden staging directory now (never a partial vNNN),
    # but ``git add -A`` would still commit it and the next clone would inherit
    # it, so every real run removes them before reading the archive.
    if not dry_run and versions_dir.is_dir():
        for stale in sorted(versions_dir.glob(".tmp-v*")):
            if stale.is_dir():
                shutil.rmtree(stale, ignore_errors=True)
    known = _existing(versions_dir)
    used = {m["version"] for m in known.values() if m.get("version")}

    pending = [c for c in accepted if c["run_id"] not in known]
    if latest_only and pending:
        pending = [pending[-1]]

    # Refuse the whole run *before* its first write.  Both write paths below come
    # after this point: the refresh loop rewrites frozen ``vNNN/dashboard.html``
    # files in place, and ``build_bundle`` publishes a version directory that
    # ``update_index`` then catalogues.  While the refusals lived only inside
    # ``build_bundle``, a run that ended in exit 1 with "refusing to write;
    # nothing was changed" had already rewritten immutable boards, and a
    # ``--backfill`` could publish a vNNN that the (never-rewritten) catalogue
    # omitted.  Fail-closed for the run is what ``prelease_publish`` already does
    # by preflighting steps 0c-0f before step 1.  The version numbers are
    # allocated in the same order as the loop below, so a refusal names exactly
    # the version it would have frozen.
    if not dry_run:
        planned = set(used)
        for cycle in pending:
            version = _next_version(planned)
            _freeze_preconditions(cycle, version, ledger_dir)
            planned.add(version)

    refreshed = 0
    if refresh_dashboards and not dry_run:
        for manifest in known.values():
            match = next((c for c in accepted if c["run_id"] == manifest["run_id"]), None)
            if match is None:
                continue
            html = _version_dashboard(cycles, match, manifest)
            # Never a prefix: the bundle is frozen evidence and nothing rebuilds
            # the board (see ``_write_text_atomic``).
            _write_text_atomic(versions_dir / manifest["_dir"] / "dashboard.html", html)
            refreshed += 1

    created: list[dict] = []
    manifests = list(known.values())
    for cycle in pending:
        version = _next_version(used)
        if dry_run:
            created.append({"version": version, "run_id": cycle["run_id"], "dry_run": True})
            used.add(version)
            continue
        manifest = build_bundle(cycle, cycles, version, versions_dir, ledger_dir)
        used.add(version)
        manifests.append(manifest)
        created.append(manifest)

    if not dry_run:
        index = update_index(versions_dir, [m for m in manifests if m.get("version")])
    else:
        index = {"count": len(manifests) + len(created)}

    return {
        "cycles": len(cycles),
        "accepted": len(accepted),
        "existing": len(known),
        "created": created,
        "index": index,
        "refreshed": refreshed,
        "skipped": len(accepted) - len(pending),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="freeze per-version performance bundles")
    parser.add_argument("--ledger-dir", default=str(LEDGER))
    parser.add_argument("--versions-dir", default=str(VERSIONS))
    parser.add_argument("--backfill", action="store_true", help="snapshot every accepted cycle")
    parser.add_argument("--latest", action="store_true", help="snapshot only the newest accepted cycle")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--refresh-dashboards",
        action="store_true",
        help="rewrite dashboard.html inside existing bundles (template fixes only)",
    )
    args = parser.parse_args()

    if not (args.backfill or args.latest):
        args.latest = True

    try:
        result = snapshot(
            ledger_dir=Path(args.ledger_dir),
            versions_dir=Path(args.versions_dir),
            latest_only=args.latest and not args.backfill,
            dry_run=args.dry_run,
            refresh_dashboards=args.refresh_dashboards,
        )
    except BundleError as exc:
        print(f"version_snapshot: {exc}", file=sys.stderr)
        print("version_snapshot: refusing to write; nothing was changed", file=sys.stderr)
        return 1

    if result.get("refreshed"):
        print(f"  ~ refreshed {result['refreshed']} 个快照的 dashboard.html（manifest/metrics 未动）")

    made = result["created"]
    if not made:
        print(f"versions: {result['existing']} 个快照已是最新（accepted {result['accepted']} 轮）")
        return 0
    for item in made:
        if item.get("dry_run"):
            print(f"  would create {item['version']}  <- {item['run_id']}")
            continue
        print(
            f"  + {item['version']}  run={item['run_id']}  cycle#{item['cycle']}  "
            f"perf_index={item['perf_index']:.4f}  cumulative={item['cumulative']:.3f}"
        )
    print(
        f"versions: {len(made)} 个新快照，共 {result['index'].get('count')} 个"
        f"{'（dry-run）' if args.dry_run else ''}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
