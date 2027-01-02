"""Derive the G4 (reproducibility) registry from the immutable ledger.

``benchmarks/ledger/*.json`` is append-only: a past entry is never edited.  The
pre-``131730`` recorder wrote ``G4_reproducibility: true`` whenever the prose of
``failure_reasons`` did not contain the two letters ``cv``, so 23 cycles that
burned **no gate at all** (``metrics`` is ``null`` or ``{}``) still carry a green
square.  Those 23 squares cannot be erased without rewriting history.

This module publishes the difference instead.  It re-derives every entry's G4
with the current structural rule (``scripts.record_ledger.reproducibility``) and
writes two artifacts:

* ``benchmarks/results/gate_registry.json``  — machine-readable, one row per entry
* ``benchmarks/results/GATE_REGISTRY.md``    — the human table (house style:
  ``docs/CLOSED_DOORS.md`` 作废登记: keep the old value, register it as void,
  let the derived table win.)

Nothing under ``benchmarks/ledger`` is opened for writing, and
``record_ledger.py`` is not touched.  Inputs are the ledger JSON files plus the
existence of archived gate evidence under ``benchmarks/results/gates/<id>/``.
No model, no git, no clock: the output is byte-for-byte reproducible
(``--check`` proves it), which is what lets a test pin the artifact.

Run::

    python scripts/gate_registry.py            # regenerate the two artifacts
    python scripts/gate_registry.py --check    # exit 1 if they are stale
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # allow `python scripts/gate_registry.py`
    sys.path.insert(0, str(ROOT))

from scripts import ledger_integrity  # noqa: E402
from scripts.record_ledger import reproducibility  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
GATES = ROOT / "benchmarks" / "results" / "gates"
OUT_JSON = ROOT / "benchmarks" / "results" / "gate_registry.json"
OUT_MD = ROOT / "benchmarks" / "results" / "GATE_REGISTRY.md"

SCHEMA_VERSION = 1

#: The cycle whose recorder first wrote a structural G4 (it recorded ``None``,
#: which is the boundary proof that the fix is live).  Everything at or before
#: this run id predates the fix.
BOUNDARY_RUN_ID = "131730"

#: The 23 historical entries that recorded a green square with no evidence.
#: Frozen on purpose: this list must never grow.  A future cycle that records
#: ``G4_reproducibility: true`` with empty metrics is *not* in it, so
#: ``tests/test_gate_registry.py`` fails instead of silently exempting it.
EXEMPT_RUN_IDS = frozenset(
    {
        "052008",
        "060012",
        "061009",
        "065006",
        "070004",
        "071008",
        "072008",
        "073004",
        "083006",
        "084008",
        "090005",
        "091006",
        "093004",
        "100041",
        "101004",
        "102001",
        "103009",
        "110009",
        "113036",
        "114011",
        "115006",
        "125347",
        "130009",
    }
)

#: machine status -> (Chinese label, meaning).  ``measured_clean`` is the only
#: status a reader may quote as "G4 assessed and clean".
STATUS_LABELS = {
    "measured_clean": "已实测·干净",
    "measured_unstable": "已实测·不稳定",
    "recorded_true_unmeasured": "记录 true·未测（历史误记）",
    "recorded_false_unmeasured": "记录 false·未测",
    "not_assessed": "未评估",
    "contradiction": "冲突（需人工）",
}


def _metrics_state(metrics: object) -> str:
    """``measured`` / ``null`` / ``empty`` — the only evidence question G4 asks."""
    if metrics is None:
        return "null"
    if isinstance(metrics, dict) and not metrics:
        return "empty"
    if isinstance(metrics, dict):
        return "measured"
    return "invalid"


def _status(recorded: bool | None, structural: bool | None, metrics: str) -> str:
    if isinstance(recorded, bool) and recorded == structural and metrics == "measured":
        return "measured_clean" if structural is True else "measured_unstable"
    if structural is None and metrics != "measured":
        if recorded is True:
            return "recorded_true_unmeasured"
        if recorded is False:
            return "recorded_false_unmeasured"
        return "not_assessed"
    return "contradiction"


def _readable_artifact(path: Path) -> bool:
    """Would this file still prove anything if someone opened it?

    Same predicate the release loaders refuse on (155005, 160004): a present but
    unparseable artifact, or one that parses to something other than a non-empty
    object, is not evidence.  ``{}`` parses and carries nothing, which is the
    shape a truncated write or a hurried ``echo`` leaves behind.
    """
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(payload, dict) and bool(payload)


def _evidence(gate_dir: Path) -> str:
    """Archived evidence names, or ``—`` when only the ledger entry survives.

    A name is only listed as evidence when the file behind it can still be read:
    listing an empty or truncated ``comparison.json`` would have the registry
    vouch for a gate whose proof is gone.  Damaged names are kept and marked,
    because the alternative -- dropping them -- would hide the damage instead.
    """
    if not gate_dir.is_dir():
        return "—"
    paths = sorted(gate_dir.glob("comparison*.json"), key=lambda p: p.name)
    if (gate_dir / "no_gate.json").is_file():
        paths.append(gate_dir / "no_gate.json")
    names = [p.name if _readable_artifact(p) else f"{p.name} (unreadable)" for p in paths]
    return "+".join(sorted(names)) if names else "—"


def _digest(ledger_dir: Path) -> str:
    """SHA-256 over (filename, bytes) of every ledger entry: pins the archive."""
    sha = hashlib.sha256()
    for path in sorted(ledger_dir.glob("*.json")):
        sha.update(path.name.encode("utf-8"))
        sha.update(b"\0")
        sha.update(path.read_bytes())
        sha.update(b"\0")
    return "sha256:" + sha.hexdigest()


def build_registry(ledger_dir: Path = LEDGER, gates_dir: Path = GATES) -> dict:
    """One row per ledger entry, in chronological order, plus the summary."""
    # Fail closed: a row the registry cannot parse would otherwise vanish from
    # the published table (and from the ledger digest's row count) with exit 0.
    entries: list[dict] = []
    for entry in ledger_integrity.load_entries(ledger_dir):
        run_id = entry["run_id"]
        recorded = (entry.get("gates") if isinstance(entry.get("gates"), dict) else {}).get(
            "G4_reproducibility"
        )
        # The ledger keeps metrics + failure_reasons but never `kind`, so an
        # empty-metrics entry re-derives as None ("not assessed"), which is the
        # honest reading of an entry that carries no gate evidence.
        structural = reproducibility(
            {
                "kind": entry.get("kind"),
                "metrics": entry.get("metrics"),
                "failure_reasons": entry.get("failure_reasons"),
            }
        )
        metrics = _metrics_state(entry.get("metrics"))
        entries.append(
            {
                "run_id": run_id,
                "created_at": str(entry.get("created_at") or ""),
                "decision": str(entry.get("decision") or "unknown"),
                "recorded_g4": recorded,
                "structural_g4": structural,
                "metrics": metrics,
                "status": _status(recorded, structural, metrics),
                "evidence": _evidence(gates_dir / run_id),
                "exempt": run_id in EXEMPT_RUN_IDS,
            }
        )
    entries.sort(key=lambda r: (r["created_at"], r["run_id"]))

    by_status: dict[str, int] = {key: 0 for key in STATUS_LABELS}
    by_decision: dict[str, dict[str, int]] = {}
    for row in entries:
        by_status[row["status"]] += 1
        bucket = by_decision.setdefault(row["decision"], {key: 0 for key in STATUS_LABELS})
        bucket[row["status"]] += 1

    moves = [r for r in entries if r["recorded_g4"] != r["structural_g4"]]
    violations = [
        r
        for r in entries
        if r["run_id"] not in EXEMPT_RUN_IDS
        and r["recorded_g4"] is True
        and r["metrics"] != "measured"
    ]
    measured = [r for r in entries if r["metrics"] == "measured"]
    return {
        "schema_version": SCHEMA_VERSION,
        "source": "benchmarks/ledger/*.json",
        "rule": "scripts.record_ledger.reproducibility",
        "ledger_digest": _digest(ledger_dir),
        "summary": {
            "entries": len(entries),
            "gates_assessed_clean": by_status["measured_clean"],
            "measured_unstable": by_status["measured_unstable"],
            "recorded_true_unmeasured": by_status["recorded_true_unmeasured"],
            "not_assessed": by_status["not_assessed"],
            "measured_entries": len(measured),
            "measured_entries_that_move": sum(1 for r in measured if r["recorded_g4"] != r["structural_g4"]),
            "true_to_false": sum(1 for r in moves if r["recorded_g4"] is True and r["structural_g4"] is False),
            "moves": len(moves),
        },
        "by_status": by_status,
        "by_decision": by_decision,
        "invariant": {
            "rule": "no ledger entry recorded after 131730 may have G4_reproducibility=true with empty metrics",
            "boundary_run_id": BOUNDARY_RUN_ID,
            "exempt_run_ids": sorted(EXEMPT_RUN_IDS),
            "violations": [r["run_id"] for r in violations],
        },
        "entries": entries,
    }


def _cell(value: object) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "—"


def render_markdown(registry: dict) -> str:
    """The human table.  Deterministic: no timestamps, no counts from the clock."""
    s = registry["summary"]
    lines = [
        "# G4 可复现性登记（GATE_REGISTRY）",
        "",
        "> 本文件由 `python scripts/gate_registry.py` 生成，**不要手改**；"
        "`--check` / `tests/test_gate_registry.py` 会逐字节比对。",
        "> 输入只有 `benchmarks/ledger/*.json` 与归档证据目录的存在性：无模型、无 git、无时钟。",
        "",
        "## 为什么存在这张表",
        "",
        "`benchmarks/ledger/*.json` 是**只追加**的，历史条目不得编辑。`131730` 之前的记账器把 G4",
        "写成“`failure_reasons` 里没有 `cv` 两个字母”，于是**根本没烧 gate**（`metrics` 为 `null`",
        "或 `{}`）的轮次也记了 `true`。这些绿点删不掉，只能在派生物里作废：",
        "",
        f"- `recorded_g4`：不可变 ledger 里写的值（历史行可能是误记）。",
        f"- `structural_g4`：用当前结构规则 `scripts.record_ledger.reproducibility` 对同一份存档证据",
        "  重新判定的值。`—` 表示**未测**（不是通过，也不是失败）。",
        f"- **判定以 `structural_g4` 为准**；两者不一致的行就是历史误记。",
        f"- 只有状态 `measured_clean` 可以当作“G4 已评估且干净”。",
        f"- 作废编号 **G4-E1**：下表中 `recorded_true_unmeasured` 的全部行（{s['recorded_true_unmeasured']} 条）。",
        "",
        "## 汇总",
        "",
        "| 项 | 数量 |",
        "| --- | --- |",
        f"| ledger 条目总数 | {s['entries']} |",
        f"| 可引用的 G4 绿点（`measured_clean`） | **{s['gates_assessed_clean']}** |",
        f"| 已实测但不稳定（`measured_unstable`） | {s['measured_unstable']} |",
        f"| 记录 true 但结构上未测（`recorded_true_unmeasured`） | **{s['recorded_true_unmeasured']}** |",
        f"| 未评估（`not_assessed`） | {s['not_assessed']} |",
        f"| 有 metrics 的条目 | {s['measured_entries']} |",
        f"| 有 metrics 却改变判定的条目 | **{s['measured_entries_that_move']}** |",
        f"| true → false（把实测干净误判成失败） | **{s['true_to_false']}** |",
        f"| `recorded_g4 != structural_g4` 的条目 | {s['moves']} |",
        "",
        "### 按 decision × 状态",
        "",
        "| decision | " + " | ".join(STATUS_LABELS[k] for k in STATUS_LABELS) + " | 合计 |",
        "| --- | " + " | ".join("---" for _ in STATUS_LABELS) + " | --- |",
    ]
    for decision in sorted(registry["by_decision"]):
        bucket = registry["by_decision"][decision]
        cells = [str(bucket[k]) for k in STATUS_LABELS]
        lines.append(f"| {decision} | " + " | ".join(cells) + f" | {sum(bucket.values())} |")
    lines += [
        "",
        "### 不变量（历史条目豁免，之后一条都不许再犯）",
        "",
        f"- 规则：`{registry['invariant']['rule']}`。",
        f"- 豁免集：固定的 {len(registry['invariant']['exempt_run_ids'])} 个历史 run id（见 JSON 的",
        "  `invariant.exempt_run_ids`，全部 ≤ `131730`）。",
        f"- 当前违规：{len(registry['invariant']['violations'])} 条"
        + (f"（{', '.join(registry['invariant']['violations'])}）" if registry["invariant"]["violations"] else ""),
        "",
        "## 全表",
        "",
        "| run_id | decision | recorded G4 | structural G4 | metrics | 状态 | 证据 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in registry["entries"]:
        recorded = _cell(row["recorded_g4"])
        if row["status"] == "recorded_true_unmeasured":
            recorded = "**true ⚠**"
        lines.append(
            "| {rid} | {dec} | {rec} | {st} | {met} | {lab} | {ev} |".format(
                rid=row["run_id"],
                dec=row["decision"],
                rec=recorded,
                st=_cell(row["structural_g4"]),
                met=row["metrics"],
                lab=STATUS_LABELS[row["status"]],
                ev=row["evidence"],
            )
        )
    lines += [
        "",
        f"ledger digest: `{registry['ledger_digest']}`",
        "",
    ]
    return "\n".join(lines)


def render_artifacts(registry: dict) -> dict[str, str]:
    """The exact bytes of every derived artifact, keyed by file name.

    Both the writer and any freshness check must come through here: a second
    copy of this serialization would drift, and a byte-diff against a slightly
    different serialization reports staleness forever.
    """
    return {
        "gate_registry.json": json.dumps(registry, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        "GATE_REGISTRY.md": render_markdown(registry),
    }


def write_registry(
    *,
    ledger_dir: Path = LEDGER,
    gates_dir: Path = GATES,
    out_json: Path = OUT_JSON,
    out_md: Path = OUT_MD,
) -> dict:
    registry = build_registry(ledger_dir, gates_dir)
    payload = render_artifacts(registry)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(payload["gate_registry.json"])
    out_md.write_text(payload["GATE_REGISTRY.md"])
    return registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="derive the G4 reproducibility registry")
    parser.add_argument("--ledger-dir", default=str(LEDGER))
    parser.add_argument("--gates-dir", default=str(GATES))
    parser.add_argument("--out-json", default=str(OUT_JSON))
    parser.add_argument("--out-md", default=str(OUT_MD))
    parser.add_argument("--check", action="store_true", help="verify only; exit 1 if stale")
    args = parser.parse_args(argv)

    out_json, out_md = Path(args.out_json), Path(args.out_md)
    registry = build_registry(Path(args.ledger_dir), Path(args.gates_dir))
    payload = render_artifacts(registry)
    markdown = payload["GATE_REGISTRY.md"]

    if args.check:
        stale = []
        for path, expected in ((out_json, payload["gate_registry.json"]), (out_md, markdown)):
            if not path.is_file() or path.read_text() != expected:
                stale.append(str(path))
        violations = registry["invariant"]["violations"]
        for name in stale:
            print(f"stale: {name}")
        for run_id in violations:
            print(f"invariant violated: {run_id} recorded G4=true with no metrics")
        if stale or violations:
            print("run: python scripts/gate_registry.py")
            return 1
        print(
            f"gate_registry: {registry['summary']['entries']} entries, "
            f"{registry['summary']['recorded_true_unmeasured']} void green squares, up to date"
        )
        return 0

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(payload["gate_registry.json"])
    out_md.write_text(markdown)
    s = registry["summary"]
    print(
        f"wrote {out_json} and {out_md}  "
        f"({s['entries']} entries, {s['gates_assessed_clean']} clean, "
        f"{s['recorded_true_unmeasured']} recorded-true-unmeasured)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
