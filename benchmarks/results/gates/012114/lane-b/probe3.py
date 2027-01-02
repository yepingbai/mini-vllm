"""Lane B (012114) probe 3: can bmm write panels straight into the final [rows, C, Np] buffer?"""
import json, time, torch

torch.set_num_threads(8)
try:
    torch.set_num_interop_threads(1)
except Exception:
    pass

H, I, M, L = 1024, 3072, 8, 28
BODY = [("qkv", H, 4096), ("gate_up", H, 6144), ("o_proj", 2048, H), ("down", I, H)]
OUT = "/data/home/lucasbai/dsh_output/012114/lane-b/probe3.json"


def wp_of(w, p):
    return w.view(p, w.size(0) // p, w.size(1)).transpose(1, 2)


def run_copy(x, wp, p, o):
    return torch.bmm(x.expand(p, -1, -1), wp).transpose(0, 1).reshape(M, o)


def run_out(x, wp, p, o):
    final = torch.empty((M, p, o // p))
    torch.bmm(x.expand(p, -1, -1), wp, out=final.transpose(0, 1))
    return final.view(M, o)


def main():
    res = {"loadavg": open("/proc/loadavg").read().split()[:3]}
    body = {n: [torch.rand(o, k) for _ in range(L)] for n, k, o in BODY}
    x = torch.rand(M, H); xo = torch.rand(M, 2048); xi = torch.rand(M, I)
    XIN = {"qkv": x, "gate_up": x, "o_proj": xo, "down": xi}

    # correctness + does out= land in the same buffer / stay strided?
    chk = {}
    for n, k, o in BODY:
        w = body[n][0]; xx = XIN[n]; p = 8
        wp = wp_of(w, p)
        ref = torch.nn.functional.linear(xx, w)
        try:
            y = run_out(xx, wp, p, o)
            final = torch.empty((M, p, o // p))
            torch.bmm(xx.expand(p, -1, -1), wp, out=final.transpose(0, 1))
            same_buf = (y.data_ptr() == final.data_ptr()) if y.data_ptr() == final.data_ptr() else None
            chk[n] = {"maxdiff_vs_Flinear": float((y - ref).abs().max()),
                      "out_is_view_of_final": bool(y.data_ptr() == final.data_ptr()),
                      "equal_to_copy_path": bool(torch.equal(y, run_copy(xx, wp, p, o))),
                      "out_param_kept_strides": [int(s) for s in y.stride()]}
        except Exception as e:
            chk[n] = {"error": repr(e)[:200]}
    res["out_equals_check"] = chk

    if any("error" in v for v in chk.values()):
        print(json.dumps(res, indent=1))

    # interleaved in-situ A/B on the 28-layer stream: copy path vs out= path
    arms = ("copy", "out")
    acc = {(p, a, n): [] for p in (8, 64) for a in arms for n, _, _ in BODY}
    wps = {(p, n): [wp_of(w, p) for w in body[n]] for p in (8, 64) for n, _, _ in BODY if body[n][0].size(0) % p == 0}
    buf = {(p, n): torch.empty((M, p, BODY[i][2] // p)) for p in (8, 64) for i, (n, _, _) in enumerate(BODY)
           if BODY[i][2] % p == 0}
    for _ in range(5):
        for p in (8, 64):
            for a in arms:
                for n, k, o in BODY:
                    xx = XIN[n]
                    t = time.perf_counter()
                    if a == "copy":
                        for wp in wps[(p, n)]:
                            run_copy(xx, wp, p, o)
                    else:
                        f = buf[(p, n)]
                        for wp in wps[(p, n)]:
                            torch.bmm(xx.expand(p, -1, -1), wp, out=f.transpose(0, 1))
                            y = f.view(M, o)
                    acc[(p, a, n)].append((time.perf_counter() - t) * 1e3)
    tab = {}
    for p in (8, 64):
        tot = {a: sum(min(acc[(p, a, n)]) for n, _, _ in BODY) for a in arms}
        tab[p] = {a: round(v, 3) for a, v in tot.items()}
        tab[p]["saved_ms"] = round(tot["copy"] - tot["out"], 3)
        tab[p]["gflops_out"] = round(7.046 / (tot["out"] / 1e3), 1)
    res["stream_copy_vs_out"] = tab
    res["loadavg_end"] = open("/proc/loadavg").read().split()[:3]
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))


with torch.no_grad():
    main()
