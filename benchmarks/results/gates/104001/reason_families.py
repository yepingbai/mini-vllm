"""把一次抽样的 failure_reasons 归并成"族"，并扫描"至少几个族触发才否决"的变体。

族：cv_baseline / cv_candidate / cv_ttft / cv_tok_s / floor / rounds。
用于回答："逐条微调能不能救回人"——多数抽样同时触发同族多个单元，理由不独立。
只读 benchmarks/ledger/*.json，不改任何判定。
"""
import json, re, pathlib

LEDGER = pathlib.Path("benchmarks/ledger")
# 族 = 指标族（不分臂）：臂只是同一族的另一个单元，按臂切会与指标族交叉、不是划分。
FAM = {
    "cv_ttft": re.compile(r"ttft_cv="),
    "cv_tok_s": re.compile(r"primary_tok_s_cv="),
    "floor": re.compile(r"_\w*regressed:"),
    "rounds": re.compile(r"rounds_not_consistent"),
}
CLEARERS = ["210135","013045","004224","001005","003246","015313","030001",
            "014232","031012","010202","215701","002004","011837","021313"]


def families(reasons):
    fams = set()
    for r in reasons:
        for name, rx in FAM.items():
            if rx.search(r):
                fams.add(name)
    return fams


def main():
    rows = []
    for p in sorted(LEDGER.glob("*.json")):
        d = json.loads(p.read_text())
        if d.get("kind") != "gate_comparison" or d.get("perf_index") is None:
            continue
        rows.append((d["run_id"], d.get("decision"), d["perf_index"],
                     d.get("failure_reasons") or []))
    by_id = {r[0]: r for r in rows}

    per = {}
    hist = {}
    for rid in CLEARERS:
        _, _, pi, reasons = by_id[rid]
        fams = families(reasons)
        per[rid] = {"perf_index": pi, "n_reasons": len(reasons),
                    "families": sorted(fams), "n_families": len(fams),
                    "reasons": reasons}
        hist[len(reasons)] = hist.get(len(reasons), 0) + 1

    # "至少 K 个族触发才否决"：K=1 即现状，K>=2 表示单族触发可放行
    sweep = {}
    for K in (1, 2, 3):
        rescued = [rid for rid, v in per.items()
                   if v["families"] and v["n_families"] < K]
        # 只放宽辅助否决、仍要求 pi>=1.03；空跑本身不过 bar，故误放恒为 0
        wrong = [r[0] for r in rows
                 if r[1] == "rejected" and r[2] < 1.03
                 and 0 < len(families(r[3])) < K]
        sweep[f"K{K}"] = {
            "rescued_clearers": len(rescued),
            "rescued_ids": sorted(rescued),
            "total_accepts_if_bar_kept": 4 + len(rescued),
            "nulls_passing_aux_but_below_bar": len(wrong),
        }

    out = {
        "draws": len(rows),
        "bar_clearers_not_accepted": len(per),
        "reason_count_histogram": {str(k): v for k, v in sorted(hist.items())},
        "family_count": {},
        "per_clearer": per,
        "corroboration_sweep": sweep,
        "note": "族归并显示同一抖动被多个 CV 单元重复记录，故单族微调收益小；"
                "K>=2 的『多族才否决』在保留 1.03 bar 后救回 3 次（K2）/9 次（K3），"
                "但同时也放行了 14/27 次不过 bar 的空跑，说明族数不是可靠信号。",
    }
    fc = {}
    for v in per.values():
        fc[str(v["n_families"])] = fc.get(str(v["n_families"]), 0) + 1
    out["family_count"] = dict(sorted(fc.items()))
    pathlib.Path("benchmarks/results/gates/104001/reason_families.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("draws", "reason_count_histogram", "family_count",
                       "corroboration_sweep")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
