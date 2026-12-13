"""Lane B (012114) probe 2: in-situ cost of the panel-output transpose+reshape, and panels > 64."""
import json, time, torch

torch.set_num_threads(8)
try:
    torch.set_num_interop_threads(1)
except Exception:
    pass

H, I, M, L = 1024, 3072, 8, 28
BODY = [("qkv", H, 4096), ("gate_up", H, 6144), ("o_proj", 2048, H), ("down", I, H)]
OUT = "/data/home/lucasbai/dsh_output/012114/lane-b/probe2.json"


def wp_of(w, p):
    return w.view(p, w.size(0) // p, w.size(1)).transpose(1, 2)


def main():
    res = {"loadavg": open("/proc/loadavg").read().split()[:3]}
    body = {n: [torch.rand(o, k) for _ in range(L)] for n, k, o in BODY}
    x = torch.rand(M, H); xo = torch.rand(M, 2048); xi = torch.rand(M, I)
    XIN = {"qkv": x, "gate_up": x, "o_proj": xo, "down": xi}

    # ---- A: wider panels (64/128/256) on the real stream, interleaved
    pans = (64, 128, 256)
    ok = {}
    acc = {(p, n): [] for p in pans for n, _, _ in BODY}
    for _ in range(5):
        for p in pans:
            for n, k, o in BODY:
                w0 = body[n][0]
                if o % p:
                    continue
                ok[p] = True
                wps = [wp_of(w, p) for w in body[n]]
                xx = XIN[n]
                t = time.perf_counter()
                for wp in wps:
                    y = torch.bmm(xx.expand(p, -1, -1), wp)
                    y.transpose(0, 1).reshape(M, o)
                acc[(p, n)].append((time.perf_counter() - t) * 1e3)
    curve = {}
    for p in pans:
        per = {n: round(min(acc[(p, n)]), 3) for n, k, o in BODY if acc[(p, n)]}
        tot = sum(per.values())
        curve[p] = {"per_shape_ms": per, "total_ms": round(tot, 3),
                    "gflops": round(7.046 / (tot / 1e3), 1)}
    res["wide_panel_curve"] = curve

    # ---- B: shipped full path vs bmm-only vs bmm+transpose(view), interleaved, 28-layer stream
    arms = ("bmm", "bmm_t", "full")
    acc2 = {(p, a, n): [] for p in (8, 64) for a in arms for n, _, _ in BODY}
    wps = {(p, n): [wp_of(w, p) for w in body[n]] for p in (8, 64) for n, _, _ in BODY if body[n][0].size(0) % p == 0}
    for _ in range(5):
        for p in (8, 64):
            for a in arms:
                for n, k, o in BODY:
                    xx = XIN[n]
                    t = time.perf_counter()
                    for wp in wps[(p, n)]:
                        if a == "bmm":
                            y = torch.bmm(xx.expand(p, -1, -1), wp)
                        elif a == "bmm_t":
                            y = torch.bmm(xx.expand(p, -1, -1), wp).transpose(0, 1)
                            y = y.reshape(M, o) if False else y
                        else:
                            y = torch.bmm(xx.expand(p, -1, -1), wp).transpose(0, 1).reshape(M, o)
                    acc2[(p, a, n)].append((time.perf_counter() - t) * 1e3)
    tab = {}
    for p in (8, 64):
        tot = {a: sum(min(acc2[(p, a, n)]) for n, _, _ in BODY) for a in arms}
        tab[p] = {a: round(v, 3) for a, v in tot.items()}
        tab[p]["copy_cost_ms"] = round(tot["full"] - tot["bmm_t"], 3)
        tab[p]["view_cost_ms"] = round(tot["bmm_t"] - tot["bmm"], 3)
    res["copy_decomp"] = tab

    # ---- C: single-call cost of the reshape on a [p,8,N/p] tensor (isolated, hot)
    w0 = body["gate_up"][0]
    iso = {}
    for p in (8, 64):
        y = torch.bmm(x.expand(p, -1, -1), wp_of(w0, p))
        b = {"bmm": 1e9, "full": 1e9}
        for _ in range(40):
            t = time.perf_counter(); torch.bmm(x.expand(p, -1, -1), wp_of(w0, p)); b["bmm"] = min(b["bmm"], (time.perf_counter() - t) * 1e3)
            t = time.perf_counter(); y2 = y.transpose(0, 1).reshape(M, 6144); b["full"] = min(b["full"], (time.perf_counter() - t) * 1e3)
        iso[p] = {k: round(v, 4) for k, v in b.items()}
        iso[p]["copy_ms"] = round(b["full"] - b["bmm"], 4)
    res["isolated_reshape_gate_up"] = iso
    res["loadavg_end"] = open("/proc/loadavg").read().split()[:3]
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))


with torch.no_grad():
    main()
