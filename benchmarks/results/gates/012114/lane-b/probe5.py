"""Lane B probe 5: paired per-rep ratio of body p8 vs p64 (rows=8), min + median of paired ratios."""
import json, statistics, time, torch

torch.set_num_threads(8)
try:
    torch.set_num_interop_threads(1)
except Exception:
    pass

H, I, M, L, V = 1024, 3072, 8, 28, 151936
BODY = [("qkv", H, 4096), ("gate_up", H, 6144), ("o_proj", 2048, H), ("down", I, H)]
OUT = "/data/home/lucasbai/dsh_output/012114/lane-b/probe5.json"


def wp_of(w, p):
    return w.view(p, w.size(0) // p, w.size(1)).transpose(1, 2)


def run(x, wp, p, o):
    return torch.bmm(x.expand(p, -1, -1), wp).transpose(0, 1).reshape(M, o)


def main():
    res = {"loadavg_start": open("/proc/loadavg").read().split()[:3]}
    body = {n: [torch.rand(o, k) for _ in range(L)] for n, k, o in BODY}
    head = torch.rand(V, H)
    x = torch.rand(M, H); xo = torch.rand(M, 2048); xi = torch.rand(M, I)
    XIN = {"qkv": x, "gate_up": x, "o_proj": xo, "down": xi}
    WPS = {(p, n): [wp_of(w, p) for w in body[n]] for p in (8, 32, 64) for n, _, _ in BODY}
    WPH = wp_of(head, 4)

    def body(p):
        for n, k, o in BODY:
            for wp in WPS[(p, n)]:
                run(XIN[n], wp, p, o)

    reps = {k: [] for k in ("p8", "p32", "p64", "head")}
    for r in range(9):
        for k in ("p8", "p64", "p32", "head"):
            t = time.perf_counter()
            body(int(k[1:])) if k.startswith("p") else run(x, WPH, 4, V)
            reps[k].append((time.perf_counter() - t) * 1e3)
    res["min_ms"] = {k: round(min(v), 3) for k, v in reps.items()}
    res["median_ms"] = {k: round(statistics.median(v), 3) for k, v in reps.items()}
    res["all_ms"] = {k: [round(z, 2) for z in v] for k, v in reps.items()}
    for a, b in (("p8", "p64"), ("p8", "p32")):
        rs = [x1 / x2 for x1, x2 in zip(reps[a], reps[b])]
        res[f"paired_ratio_{a}_over_{b}"] = {"median": round(statistics.median(rs), 4),
                                             "per_rep": [round(z, 3) for z in rs]}
    step = 96.6
    for a, b, lab in (("p8", "p64", "8->64"), ("p8", "p32", "8->32")):
        d = min(reps[a]) - min(reps[b])
        r = step / (step - d)
        res[f"lever_{lab}"] = {"delta_ms": round(d, 2), "r_b8": round(r, 4), "index": round(r ** (1 / 3), 4)}
    d = min(reps["p8"]) - min(reps["p64"])
    res["all_linear_best_panel"] = {"delta_ms": round(d, 2), "r_b8": round(step / (step - d), 4),
                                    "index": round((step / (step - d)) ** (1 / 3), 4)}
    res["linear_shipped_ms"] = round(min(reps["p8"]) + min(reps["head"]), 2)
    res["linear_share"] = round((min(reps["p8"]) + min(reps["head"])) / step, 3)
    res["loadavg_end"] = open("/proc/loadavg").read().split()[:3]
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))


with torch.no_grad():
    main()
