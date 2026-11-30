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
import shutil
import sys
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
    git_meta,
    load_cycles,
    render_html,
)

INDEX = "index.json"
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


def _existing(versions_dir: Path) -> dict[str, dict]:
    """run_id -> manifest already on disk."""
    found: dict[str, dict] = {}
    for path in sorted(versions_dir.glob("*/manifest.json")):
        try:
            manifest = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(manifest, dict) and manifest.get("run_id"):
            manifest["_dir"] = path.parent.name
            found[manifest["run_id"]] = manifest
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
        "gate": GATE,
        "points": history,
    }
    return json.dumps(payload, indent=1, ensure_ascii=False) + "\n"


def _readme(manifest: dict) -> str:
    cases = manifest.get("cases") or {}
    lines = [
        f"# mini-vllm {manifest['version']} · run `{manifest['run_id']}`",
        "",
        f"- 合入时间：{manifest.get('created_at', '')}",
        f"- 提案：`{manifest.get('proposal_id') or '—'}` · agent `{manifest.get('agent') or '—'}`",
        f"- 候选 commit：`{manifest.get('candidate_sha') or '—'}`",
        f"- 基线 commit：`{manifest.get('baseline_sha') or '—'}`（ref `{manifest.get('baseline_ref') or 'prerelease'}`）",
        f"- perf_index：**{manifest.get('perf_index'):.4f}×**（门禁 ≥ {GATE:.2f}，当轮 ABBA 同基线）",
        f"- 累计 accepted 轮几何链乘（非端到端）：**{manifest.get('cumulative'):.3f}×**——{CHAIN_NOTE}",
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
    title = f"mini-vllm {manifest['version']} · 版本快照"
    subtitle = f"{manifest['run_id']} · ×{manifest['perf_index']:.4f} · 截至第 {cycle['n']} 轮"
    return render_html(model, title=title, subtitle=subtitle)


def build_bundle(
    cycle: dict,
    cycles: list[dict],
    version: str,
    versions_dir: Path,
    ledger_dir: Path = LEDGER,
) -> dict:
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
        "baseline_ref": "prerelease",
        "proposal_id": cycle.get("proposal_id") or "",
        "agent": cycle.get("agent") or "",
        "accuracy": _accuracy_text(cycle.get("accuracy")),
        "cv_max": round(cycle["cv_max"] * 100, 2) if _num(cycle.get("cv_max")) else None,
        "reason": (cycle.get("reason") or "")[:600],
        "cases": {
            case: {
                "baseline": _num(metrics[case]["baseline"]),
                "candidate": _num(metrics[case]["candidate"]),
                "ratio": next(r["ratio"] for r in _case_rows(cycle) if r["case"] == case),
            }
            for case in CASES
        },
        "gate": GATE,
        "contract": {"model": "Qwen3-0.6B", "dtype": "float32", "device": "cpu", "threads": 8},
        "ledger_entry": _ledger_entry(cycle["run_id"], ledger_dir),
        "files": list(BUNDLE_FILES),
    }

    target = versions_dir / version
    target.mkdir(parents=True, exist_ok=True)
    # The evidence goes down first: if a later write fails, the directory has no
    # manifest.json, so ``_existing`` ignores it and the cycle is retried.
    shutil.copyfile(source, target / "ledger.jsonl")
    (target / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    (target / "metrics.csv").write_text(_metrics_csv(cycle))
    (target / "trend.json").write_text(_trend_json(cycles, cycle))
    (target / "README.md").write_text(_readme(manifest))
    (target / "dashboard.html").write_text(_version_dashboard(cycles, cycle, manifest))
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
    known = _existing(versions_dir)
    used = {m["version"] for m in known.values() if m.get("version")}

    pending = [c for c in accepted if c["run_id"] not in known]
    if latest_only and pending:
        pending = [pending[-1]]

    refreshed = 0
    if refresh_dashboards and not dry_run:
        for manifest in known.values():
            match = next((c for c in accepted if c["run_id"] == manifest["run_id"]), None)
            if match is None:
                continue
            html = _version_dashboard(cycles, match, manifest)
            (versions_dir / manifest["_dir"] / "dashboard.html").write_text(html)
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

    result = snapshot(
        ledger_dir=Path(args.ledger_dir),
        versions_dir=Path(args.versions_dir),
        latest_only=args.latest and not args.backfill,
        dry_run=args.dry_run,
        refresh_dashboards=args.refresh_dashboards,
    )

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
