"""Lane B (012114) probe 4: tight interleaved A/B of the rows==8 panel lever (body) + head arm."""
import json, time, torch

torch.set_num_threads(8)
try:
    torch.set_num_interop_threads(1)
except Exception:
    pass

H, I, M, L, V = 1024, 3072, 8, 28, 151936
BODY = [("qkv", H, 4096), ("gate_up", H, 6144), ("o_proj", 2048, H), ("down", I, H)]
OUT = "/data/home/lucasbai/dsh_output/012114/lane-b/probe4.json"


def wp_of(w, p):
    return w.view(p, w.size(0) // p, w.size(1)).transpose(1, 2)


def run(x, wp, p, o):
    return torch.bmm(x.expand(p, -1, -1), wp).transpose(0, 1).reshape(M, o)


def main():
    res = {"loadavg": open("/proc/loadavg").read().split()[:3]}
    body = {n: [torch.rand(o, k) for _ in range(L)] for n, k, o in BODY}
    head = torch.rand(V, H)
    x = torch.rand(M, H); xo = torch.rand(M, 2048); xi = torch.rand(M, I)
    XIN = {"qkv": x, "gate_up": x, "o_proj": xo, "down": xi}

    WPS = {(p, n): [wp_of(w, p) for w in body[n]] for p in (8, 32, 64) for n, _, _ in BODY}
    WPH = wp_of(head, 4)

    arms = ("body_p8", "body_p32", "body_p64", "head_p4")
    acc = {a: [] for a in arms}
    for _ in range(7):
        for a in arms:
            t = time.perf_counter()
            if a == "head_p4":
                run(x, WPH, 4, V)
            else:
                p = int(a.split("p")[1])
                for n, k, o in BODY:
                    for wp in WPS[(p, n)]:
                        run(XIN[n], wp, p, o)
            acc[a].append((time.perf_counter() - t) * 1e3)
    t = {a: min(v) for a, v in acc.items()}
    res["arms_ms"] = {a: round(v, 3) for a, v in t.items()}
    res["body_gflops"] = {a: round(7.046 / (t[a] / 1e3), 1) for a in ("body_p8", "body_p32", "body_p64")}
    res["head_gflops"] = round(2.489 / (t["head_p4"] / 1e3), 1)
    step = 96.6
    lin_shipped = t["body_p8"] + t["head_p4"]
    res["linear_shipped_ms"] = round(lin_shipped, 2)
    res["linear_share_of_96.6"] = round(lin_shipped / step, 3)
    rows = []
    for a, lab in (("body_p32", "8->32"), ("body_p64", "8->64")):
        d = t["body_p8"] - t[a]
        r = step / (step - d)
        rows.append({"lever": lab, "delta_ms": round(d, 2), "r_b8": round(r, 4),
                     "index": round(r ** (1 / 3), 4)})
    res["lever_arith"] = rows
    # all-linear-at-best-panel ceiling (body p64 + head at its measured 4-panel rate)
    d_all = t["body_p8"] - t["body_p64"]
    r_all = step / (step - d_all)
    res["all_linear_at_best_panel"] = {"delta_ms": round(d_all, 2), "r_b8": round(r_all, 4),
                                       "index": round(r_all ** (1 / 3), 4)}
    # what the bar needs
    res["bar"] = {"b8_single_case_r": 1.0927, "needs_ms": round(step - step / 1.0927, 2),
                  "index_1.058_needs_r": round(1.058 ** 3, 4),
                  "index_1.058_needs_ms": round(step - step / 1.058 ** 3, 2),
                  "gflops_needed_across_linear_for_1.0927": round(9.535 / ((lin_shipped - (step - step / 1.0927)) / 1e3), 1)}
    res["loadavg_end"] = open("/proc/loadavg").read().split()[:3]
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))


with torch.no_grad():
    main()
