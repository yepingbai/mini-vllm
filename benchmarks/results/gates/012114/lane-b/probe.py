"""Lane B (012114) read-only probe: b8 body panel lever + broadcast/reshape decomposition.

Interleaved (rep outer, arm inner), min-of-N. Streams the real 1.762 GB 28-layer body.
"""
import json, time, torch

torch.set_num_threads(8)
try:
    torch.set_num_interop_threads(1)
except Exception:
    pass

H, I, M, L = 1024, 3072, 8, 28
BODY = [("qkv", H, 4096), ("gate_up", H, 6144), ("o_proj", 2048, H), ("down", I, H)]
OUT = "/data/home/lucasbai/dsh_output/012114/lane-b/probe.json"


def panel_plan(w, np_):
    p = w.view(np_, w.size(0) // np_, w.size(1)).transpose(1, 2)
    return p


def run_full(x, w, np_):
    rows = x.size(0)
    wp = panel_plan(w, np_)
    return torch.bmm(x.expand(np_, -1, -1), wp).transpose(0, 1).reshape(rows, w.size(0))[:rows]


def main():
    res = {"torch": torch.__version__, "threads": torch.get_num_threads(),
           "loadavg_start": open("/proc/loadavg").read().split()[:3]}

    body = {n: [torch.rand(o, k) for _ in range(L)] for n, k, o in BODY}
    x = torch.rand(M, H); xo = torch.rand(M, 2048); xi = torch.rand(M, I)
    XIN = {"qkv": x, "gate_up": x, "o_proj": xo, "down": xi}

    # ---- 1. interleaved panel stream (p8 / p32 / p64), min-of-5 reps
    pans = (8, 32, 64)
    acc = {(p, n): [] for p in pans for n, _, _ in BODY}
    t_all = time.perf_counter()
    for _ in range(5):
        for p in pans:
            for n, k, o in BODY:
                ws, xx = body[n], XIN[n]
                t = time.perf_counter()
                for w in ws:
                    run_full(xx, w, p)
                acc[(p, n)].append((time.perf_counter() - t) * 1e3)
    curve = {}
    for p in pans:
        per = {n: round(min(acc[(p, n)]), 3) for n, k, o in BODY if acc[(p, n)]}
        tot = sum(per.values())
        curve[p] = {"per_shape_ms": per, "total_ms": round(tot, 3),
                    "gflops": round(7.046 / (tot / 1e3), 1), "gbs": round(1.762 / (tot / 1e-3) / 1e9, 1)}
    res["panel_curve"] = curve
    res["stream_s"] = round(time.perf_counter() - t_all, 2)

    # ---- 2. broadcast-expansion vs pre-materialised x, and reshape copy, per shape
    dec = {}
    for n, k, o in BODY:
        w = body[n][0]; xx = XIN[n]
        row = {}
        for p in (8, 64):
            wp = panel_plan(w, p)
            xp = xx.expand(p, -1, -1)
            xpc = xp.contiguous()
            row[f"p{p}_bmm_expand"] = None
            row[f"p{p}_bmm_precontig"] = None
            row[f"p{p}_full"] = None
            b = {"expand": 1e9, "pre": 1e9, "full": 1e9}
            for _ in range(7):
                t = time.perf_counter(); torch.bmm(xp, wp); b["expand"] = min(b["expand"], (time.perf_counter() - t) * 1e3)
                t = time.perf_counter(); torch.bmm(xpc, wp); b["pre"] = min(b["pre"], (time.perf_counter() - t) * 1e3)
                t = time.perf_counter(); run_full(xx, w, p); b["full"] = min(b["full"], (time.perf_counter() - t) * 1e3)
            row[f"p{p}_bmm_expand"] = round(b["expand"], 3)
            row[f"p{p}_bmm_precontig"] = round(b["pre"], 3)
            row[f"p{p}_full"] = round(b["full"], 3)
            y = torch.bmm(xp, wp)
            yr = y.transpose(0, 1).reshape(M, o)
            row[f"p{p}_reshape_is_view"] = (yr.data_ptr() == y.data_ptr())
        dec[n] = row
    res["decomp"] = dec

    # ---- 3. bit-exactness at rows=8
    exact = {}
    for n, k, o in BODY:
        w = body[n][0]; xx = XIN[n]
        r8 = run_full(xx, w, 8); r64 = run_full(xx, w, 64); fl = torch.nn.functional.linear(xx, w)
        exact[n] = {"p8_vs_Flinear": float((r8 - fl).abs().max()),
                    "p8_vs_p64": float((r8 - r64).abs().max()),
                    "equal_p8_p64": bool(torch.equal(r8, r64))}
    res["bitexact_rows8"] = exact

    # ---- 4. what does the extra reshape/broadcast cost per step (28 layers)?
    res["per_step_extra_ms"] = {
        f"p{p}": round(sum((dec[n][f'p{p}_full'] - dec[n][f'p{p}_bmm_precontig']) * L for n, k, o in BODY), 3)
        for p in (8, 64)}
    res["loadavg_end"] = open("/proc/loadavg").read().split()[:3]
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))


with torch.no_grad():
    main()
