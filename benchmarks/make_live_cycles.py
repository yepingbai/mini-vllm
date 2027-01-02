"""Build ``dashboard/live-cycles.html`` — the per-cycle board, read at runtime.

``live.html`` answers "what did each *merged version* deliver".  This one answers
the other question: "what happened in *every* cycle" — including the rejected,
the unmeasured and the tooling-only rounds that never become a version.  That
history is the ledger, one JSON file per cycle::

    benchmarks/ledger/<run_id>.json        # 90+ entries, append-only

The page ships no numbers, only a loader; it discovers the ledger when it opens
and re-reads it every ``REFRESH_MS``.  Four tiers, tried in order:

1. ``ledger-index.json`` (written next to the page) → fetch ``../../ledger/<run>.json``
2. directory listing of ``../../ledger/`` → same
3. ``../dashboard.json`` — the static board's machine-readable twin; identical
   cycle records, so the page still works when the ledger is out of reach
   (e.g. served with ``-d benchmarks/results``)
4. the seed embedded at build time (``file://`` blocks ``fetch`` entirely)

Serve it with::

    python -m http.server -d benchmarks 8787
    # http://localhost:8787/results/dashboard/live-cycles.html

Usage::

    python benchmarks/make_live_cycles.py
    python benchmarks/make_live_cycles.py --out-dir /tmp/x
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import GATE, load_cycles  # noqa: E402

RESULTS = ROOT / "benchmarks" / "results"
DASHBOARD = RESULTS / "dashboard"
LEDGER = ROOT / "benchmarks" / "ledger"

PAGE = "live-cycles.html"
DATA = "live-cycles-data.js"
STATIC = "live-cycles-static.html"
INDEX = "ledger-index.json"
PAGE_TITLE = "mini-vllm · 轮次实况"
REFRESH_MS = 30000


# --------------------------------------------------------------------------- #
# seed
# --------------------------------------------------------------------------- #

#: Fields the page actually renders.  The raw entry carries six sample vectors
#: per case; shipping those would triple the file for pixels nobody sees.
_KEEP = (
    "n",
    "run_id",
    "created_at",
    "stamp",
    "decision",
    "accepted",
    "perf_index",
    "cumulative",
    "cv_max",
    "proposal_id",
    "sha",
    "reason",
)


def _compact(cycle: dict) -> dict:
    out = {key: cycle.get(key) for key in _KEEP}
    out["accuracy"] = cycle.get("accuracy") or {}
    out["cases"] = {
        key: {field: value.get(field) for field in ("label", "kind", "baseline", "candidate", "ratio", "cv")}
        for key, value in (cycle.get("cases") or {}).items()
        if isinstance(value, dict)
    }
    out["reason"] = str(out.get("reason") or "")[:220]
    return out


def collect_seed(ledger_dir: Path = LEDGER) -> dict:
    cycles = [_compact(c) for c in load_cycles(ledger_dir)]
    return {
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "gate": GATE,
        "ledger_dir": "benchmarks/ledger",
        "cycles": cycles,
    }


def build_index(seed: dict) -> dict:
    runs = [c["run_id"] for c in seed["cycles"] if c.get("run_id")]
    return {
        "generated_at": seed["built_at"],
        "gate": seed["gate"],
        "count": len(runs),
        "runs": runs,
    }


# --------------------------------------------------------------------------- #
# page
# --------------------------------------------------------------------------- #

_CSS = """
:root{
  --bg:#080d13;--panel:#111a24;--panel2:#0e1620;--line:#1f2c3a;--line2:#27384a;
  --text:#e8eef5;--dim:#8698ac;--dim2:#6c8095;
  --green:#34d399;--red:#f87171;--amber:#fbbf24;--cyan:#38bdf8;--violet:#a78bfa;--slate:#64748b;
}
*{box-sizing:border-box}
body{margin:0;color:var(--text);
  background:
    radial-gradient(1100px 520px at 12% -8%, #16283c 0%, rgba(22,40,60,0) 62%),
    radial-gradient(820px 460px at 96% -4%, #1b2233 0%, rgba(27,34,51,0) 58%),
    var(--bg);
  background-attachment:fixed;
  font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",Roboto,sans-serif;
  -webkit-font-smoothing:antialiased}
a{color:var(--cyan);text-decoration:none}
a:hover{text-decoration:underline}
.wrap{max-width:1500px;margin:0 auto;padding:26px 26px 70px}

/* ---------------------------------------------------------------- header */
.hero{display:flex;flex-wrap:wrap;align-items:flex-start;gap:18px;padding:4px 2px 18px;
  border-bottom:1px solid var(--line);margin-bottom:22px}
.brand{display:flex;flex-direction:column;gap:5px}
.brand b{font-size:20px;font-weight:650;letter-spacing:.2px;display:flex;align-items:center;gap:9px}
.brand b::before{content:"";width:8px;height:8px;border-radius:50%;background:var(--cyan);
  box-shadow:0 0 0 4px rgba(56,189,248,.13)}
.brand span{color:var(--dim);font-size:12.5px}
.spacer{flex:1}
.status{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:flex-end}
.pill{display:inline-flex;align-items:center;gap:7px;padding:5px 11px;border-radius:999px;
  border:1px solid var(--line);background:rgba(17,26,36,.75);font-size:11.5px;color:var(--dim);
  white-space:nowrap;backdrop-filter:blur(6px)}
.pill b{color:var(--text);font-weight:600;font-variant-numeric:tabular-nums}
.dot{width:7px;height:7px;border-radius:50%;background:var(--slate)}
.dot.live{background:var(--green);box-shadow:0 0 0 3px rgba(52,211,153,.16)}
.dot.seed{background:var(--amber);box-shadow:0 0 0 3px rgba(251,191,36,.14)}
.dot.err{background:var(--red);box-shadow:0 0 0 3px rgba(248,113,113,.14)}

button,input,select{font:inherit;color:inherit;background:rgba(17,26,36,.9);
  border:1px solid var(--line);border-radius:9px;padding:6px 11px}
button{cursor:pointer;transition:border-color .12s,background .12s,color .12s}
button:hover{border-color:var(--line2);background:#152130}
button.on{border-color:#2f5d7c;background:#13293a;color:#bfe4ff}
input{min-width:290px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;
  color:var(--dim)}
input:focus{outline:none;border-color:var(--line2);color:var(--text)}

/* ------------------------------------------------------------------ grid */
.grid{display:grid;gap:14px}
.grid.kpi{grid-template-columns:repeat(7,minmax(0,1fr))}
/* 7 cards: never leave a single orphan card on the next row */
@media (max-width:1300px){.grid.kpi{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media (max-width:780px){.grid.kpi{grid-template-columns:repeat(2,minmax(0,1fr))}}
.grid.two{grid-template-columns:repeat(auto-fit,minmax(420px,1fr))}
.kpi .k{position:relative;overflow:hidden;border:1px solid var(--line);border-radius:15px;
  padding:14px 16px 15px;background:linear-gradient(158deg,#16222f 0%,#101a24 58%,#0e1721 100%)}
.kpi .k::after{content:"";position:absolute;inset:0 0 auto 0;height:2px;
  background:linear-gradient(90deg,rgba(56,189,248,.55),rgba(167,139,250,.35) 45%,transparent 85%)}
.kpi .k span{display:block;color:var(--dim);font-size:11.5px;letter-spacing:.04em}
.kpi .k b{display:block;font-size:27px;font-weight:650;letter-spacing:.2px;margin-top:5px;
  font-variant-numeric:tabular-nums}
.kpi .k i{display:block;font-style:normal;color:var(--dim2);font-size:11.5px;margin-top:3px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.up{color:var(--green)}.down{color:var(--red)}.flat{color:var(--text)}
.acc{color:#7dd3fc}.warn{color:#fbbf24}

/* --------------------------------------------------------------- section */
h2{font-size:15px;font-weight:600;margin:30px 0 12px;color:#dbe6f1;
  display:flex;align-items:baseline;gap:10px}
h2 .no{font:600 11px/1 ui-monospace,SFMono-Regular,Menlo,monospace;color:var(--violet);
  letter-spacing:.12em;opacity:.9}
h2 .hint{font-weight:400;color:var(--dim);font-size:12px}

.panel{border:1px solid var(--line);border-radius:16px;padding:16px 20px 18px;
  background:linear-gradient(180deg,#131d28 0%,#0f1720 62%,#0d151d 100%);
  box-shadow:0 1px 0 rgba(255,255,255,.02) inset}
.panel + .panel{margin-top:14px}
.ph{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin-bottom:10px}
.ph h3{margin:0;font-size:13px;font-weight:600;color:#cfdcea;letter-spacing:.2px}
.ph .meta{margin-left:auto;color:var(--dim);font-size:11.5px}

/* ----------------------------------------------------------------- table */
table{width:100%;border-collapse:collapse;font-size:12.5px;font-variant-numeric:tabular-nums}
th{position:sticky;top:0;background:#0f1a24;color:var(--dim);font-weight:600;text-align:left;
  padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:2;font-size:11.5px;
  letter-spacing:.03em}
td{padding:8px 10px;border-bottom:1px solid #16202a;white-space:nowrap}
tbody tr:nth-child(even){background:rgba(255,255,255,.014)}
tbody tr:hover{background:#152131}
.num{text-align:right}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px}
.muted{color:var(--dim)}
.tag{display:inline-block;padding:1px 8px;border-radius:7px;background:#16283a;font-size:11px;
  font-family:ui-monospace,Menlo,monospace;color:#a9c4dd}
.badge{display:inline-block;padding:2px 8px;border-radius:7px;font-size:11px;font-weight:600;
  font-variant-numeric:tabular-nums}
.badge.good{color:#7ff0c4;background:rgba(52,211,153,.16);box-shadow:0 0 0 1px rgba(52,211,153,.25) inset}
.badge.bad{color:#ffb0b0;background:rgba(248,113,113,.15);box-shadow:0 0 0 1px rgba(248,113,113,.24) inset}
.badge.mid{color:#ffd98a;background:rgba(251,191,36,.15);box-shadow:0 0 0 1px rgba(251,191,36,.24) inset}
.badge.none{color:#b9c8d8;background:rgba(148,163,184,.15);box-shadow:0 0 0 1px rgba(148,163,184,.22) inset}
.scroll{max-height:600px;overflow:auto;border:1px solid var(--line);border-radius:13px;
  background:#0d151d}

/* ------------------------------------------------------------------ bits */
.note{color:var(--dim2);font-size:11.5px;margin:10px 2px 0;line-height:1.65}
.banner{display:flex;gap:10px;align-items:flex-start;padding:11px 14px;border-radius:12px;
  border:1px solid #3d1d1d;background:rgba(248,113,113,.07);color:#f0a0a0;font-size:12.5px;margin:0 0 16px}
.banner code{background:#1a2430;padding:1px 6px;border-radius:5px;font-size:11.5px;color:#cfe0ef}
.empty{color:var(--dim);font-size:13px;padding:22px 6px;text-align:center}
svg text{font-size:11px;fill:#7e91a6;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
svg text.t{fill:#a9bccd;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",sans-serif}

.sel-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px}
.sel-row label{color:var(--dim);font-size:12px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}
.chips button{font-size:12px;padding:5px 12px;border-radius:999px}
.gaps{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.gap{padding:3px 10px;border-radius:9px;background:#141d26;border:1px solid #22303d;
  font-size:11.5px;color:#9fb3c8;font-variant-numeric:tabular-nums}
.legend{display:flex;gap:14px;flex-wrap:wrap;color:var(--dim);font-size:11.5px}
.legend span{display:inline-flex;align-items:center;gap:6px}
.legend i{display:inline-block;width:8px;height:8px;border-radius:50%}
.footer{margin-top:34px;padding-top:16px;border-top:1px solid var(--line);
  color:var(--dim2);font-size:11.5px;line-height:1.75;display:flex;flex-wrap:wrap;gap:6px 18px}
.footer code{color:#a9c4dd}
"""

_JS = r"""
const CASES = [
  {key:'decode_b1',  label:'B1 decode',        unit:'tok/s', digits:1, kind:'tok_s'},
  {key:'decode_b8',  label:'B8 decode',        unit:'tok/s', digits:1, kind:'tok_s'},
  {key:'prefill_512',label:'prefill 512 TTFT', unit:'ms',    digits:0, kind:'ttft'},
];
const DECISION = {accepted:'合入', rejected:'否决', inconclusive:'不确定', timeout:'超时', skipped:'跳过', unknown:'未知'};
const COLOR = {accepted:'#34d399', rejected:'#f87171', inconclusive:'#fbbf24', timeout:'#a78bfa', skipped:'#64748b', unknown:'#94a3b8'};
const GATE = __GATE__;
const AA = [0.98, 1.02];
const AA_DEFAULT_LO = AA[0];  // below the A/A band is the only honest "regression"

const REFRESH_MS = __REFRESH_MS__;
const DATA_FILE = __DATA_FILE__;

const S = {
  mode: 'none',             // data | ledger | listing | board | none
  dir: '../../ledger/',
  cycles: [],
  errors: [],
  loadedAt: 0,
  builtAt: '',
  filter: 'all',
  window: 100,
  fingerprint: '',
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
  {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = (v) => (v == null || v === '' || Number.isNaN(Number(v)) ? null : Number(v));
const fmt = (v, d = 2) => (num(v) == null ? '—' : num(v).toFixed(d));
const stamp = (iso) => String(iso || '').replace('T', ' ').slice(5, 16);
const share = (n, total) => (total ? (n / total * 100).toFixed(0) + '%' : '—');
const cls = (v) => (num(v) == null ? 'flat' : v >= GATE ? 'up' : v >= AA_DEFAULT_LO ? 'flat' : 'down');

/* ------------------------------------------------------------- normalise */
/** Raw ledger entry → the record shape the board renders (mirrors load_cycles). */
function fromLedger(entry) {
  const cases = {};
  let cvMax = null;
  CASES.forEach((def) => {
    const block = ((entry.metrics || {})[def.key]) || {};
    const base = block.baseline || {};
    const cand = block.candidate || {};
    let baseline = null, candidate = null, ratio = null, cvs = [];
    if (def.kind === 'tok_s') {
      baseline = num(base.primary_tok_s) ?? num(base.out_tok_s);
      candidate = num(cand.primary_tok_s) ?? num(cand.out_tok_s);
      ratio = num(block.ratio_tok_s);
      cvs = [num(base.primary_tok_s_cv), num(cand.primary_tok_s_cv)].filter((v) => v != null);
    } else {
      baseline = num(base.ttft_p50_ms);
      candidate = num(cand.ttft_p50_ms);
      ratio = num(block.ratio_ttft_base_over_candidate);
      if (ratio == null && baseline && candidate) ratio = baseline / candidate;
      cvs = [num(base.ttft_cv), num(cand.ttft_cv)].filter((v) => v != null);
    }
    const cv = cvs.length ? Math.max(...cvs) : null;
    if (cv != null) cvMax = cvMax == null ? cv : Math.max(cvMax, cv);
    cases[def.key] = {label: def.label, kind: def.kind, baseline, candidate, ratio, cv};
  });
  const acc = entry.accuracy || {};
  return {
    run_id: String(entry.run_id || ''),
    created_at: String(entry.created_at || ''),
    stamp: stamp(entry.created_at),
    decision: String(entry.decision || 'unknown'),
    perf_index: num(entry.perf_index),
    cases,
    cv_max: cvMax,
    accuracy: {exact: num(acc.exact), total: num(acc.total)},
    proposal_id: String(entry.proposal_id || ''),
    sha: String((entry.candidate || {}).sha || '').slice(0, 8),
    reason: String(entry.reason || ''),
    notes: String(entry.notes || ''),
  };
}

/** Order, number, and chain the cumulative speedup over accepted cycles. */
function finalize(records) {
  const sorted = records.slice().sort((a, b) => (
    String(a.created_at).localeCompare(String(b.created_at)) || String(a.run_id).localeCompare(String(b.run_id))
  ));
  let cumulative = 1;
  return sorted.map((r, i) => {
    const accepted = r.decision === 'accepted' && num(r.perf_index) != null && num(r.perf_index) >= GATE;
    if (accepted) cumulative *= r.perf_index;
    return {...r, n: i + 1, accepted, cumulative};
  });
}

/* ---------------------------------------------------------------- loading */
async function fetchJson(url) {
  const res = await fetch(url, {cache: 'no-store'});
  if (!res.ok) throw new Error(`HTTP ${res.status} ${url}`);
  return await res.json();
}

async function mapLimit(items, limit, fn) {
  const out = new Array(items.length);
  let cursor = 0;
  await Promise.all(new Array(Math.min(limit, items.length)).fill(0).map(async () => {
    while (cursor < items.length) {
      const i = cursor++;
      out[i] = await fn(items[i], i);
    }
  }));
  return out;
}

async function fetchRuns(dir, runs) {
  const errors = [];
  const entries = await mapLimit(runs, 8, async (run) => {
    try {
      return await fetchJson(dir + run + '.json');
    } catch (err) {
      errors.push(`${run}: ${err.message}`);
      return null;
    }
  });
  const kept = entries.filter(Boolean);
  if (!kept.length) throw new Error('ledger 条目全部读取失败');
  return {entries: kept, errors};
}

/** Discover the ledger: generated index → directory listing → dashboard.json. */
async function loadCycles(dir) {
  try {
    const index = await fetchJson('ledger-index.json');
    const runs = (index.runs || []).filter(Boolean);
    if (runs.length) {
      const {entries, errors} = await fetchRuns(dir, runs);
      return {mode: 'ledger', records: entries.map(fromLedger), errors};
    }
  } catch (err) { /* fall through */ }

  try {
    const res = await fetch(dir, {cache: 'no-store'});
    if (res.ok) {
      const text = await res.text();
      const runs = [...text.matchAll(/href="([^"?#]+\.json)"/g)]
        .map((m) => decodeURIComponent(m[1]).split('/').pop().replace(/\.json$/, ''));
      if (runs.length) {
        const {entries, errors} = await fetchRuns(dir, runs);
        return {mode: 'listing', records: entries.map(fromLedger), errors};
      }
    }
  } catch (err) { /* fall through */ }

  const board = await fetchJson('../dashboard.json');
  const cycles = (board.cycles || []).filter(Boolean);
  if (!cycles.length) throw new Error('dashboard.json 里没有轮次');
  return {mode: 'board', records: cycles, errors: []};
}

async function load(dir, {announce = true} = {}) {
  try {
    const {mode, records, errors} = await loadCycles(dir);
    S.dir = dir;
    S.mode = mode;
    S.errors = errors;
    S.cycles = finalize(records);
    S.loadedAt = Date.now();
    S.fingerprint = fingerprintOf(S.cycles);
    render();
    if (announce) setStatus();
    return true;
  } catch (err) {
    S.errors = [String(err.message || err)];
    setStatus(`读取 ${dir} 失败：${err.message || err}`);
    return false;
  }
}

/* --------------------------------------------------------- local bundle */
/**
 * Read ``live-cycles-data.js`` with a <script> tag.
 *
 * This is the only local read a browser allows from ``file://``: fetch() and
 * XHR are both blocked there, but subresource script loads are not. The bundle
 * is rewritten from the ledger on every publish, so a refresh picks up the
 * artifacts currently on disk without touching this (static) page.
 */
function injectScript(src) {
  return new Promise((resolve, reject) => {
    const tag = document.createElement('script');
    tag.src = src;
    tag.onload = () => { tag.remove(); resolve(window.__CYCLES__); };
    tag.onerror = () => { tag.remove(); reject(new Error(`载入 ${src} 失败`)); };
    document.head.appendChild(tag);
  });
}

async function loadDataFile({announce = true} = {}) {
  const bust = `?t=${Date.now()}`;
  let payload = null;
  try {
    payload = await injectScript(DATA_FILE + bust);
  } catch (err) {
    // Some browsers refuse a query string on file:// URLs; retry plainly.
    payload = await injectScript(DATA_FILE).catch(() => null);
  }
  if (!payload || !Array.isArray(payload.cycles)) {
    S.errors = [`${DATA_FILE} 缺失或格式不对`];
    setStatus(`读不到本地产物 <code>${DATA_FILE}</code>：先跑 `
      + '<code>python benchmarks/make_live_cycles.py</code>（它和本页同目录）。');
    return false;
  }
  S.mode = 'data';
  S.errors = [];
  S.builtAt = String(payload.built_at || '');
  S.cycles = finalize(payload.cycles);
  S.loadedAt = Date.now();
  S.fingerprint = fingerprintOf(S.cycles);
  render();
  if (announce) setStatus();
  return true;
}

/** The single-file build bakes the numbers in; there is nothing to fetch. */
function adoptEmbedded() {
  const payload = window.__CYCLES__;
  if (!payload || !Array.isArray(payload.cycles)) return false;
  S.mode = 'static';
  S.errors = [];
  S.builtAt = String(payload.built_at || '');
  S.cycles = finalize(payload.cycles);
  S.loadedAt = Date.now();
  S.fingerprint = fingerprintOf(S.cycles);
  return true;
}

const fingerprintOf = (cycles) => `${cycles.length}:${cycles.length ? cycles[cycles.length - 1].run_id : ''}`;

/* ----------------------------------------------------------------- status */
const SOURCE_LABEL = {
  static: 'static · 单文件快照',
  data: 'data · 本地产物',
  ledger: 'ledger · 逐轮读取',
  listing: 'ledger · 目录列表',
  board: 'dashboard.json',
  none: '未加载',
};

function setStatus(message) {
  const ok = S.mode === 'static' || S.mode === 'data' || S.mode === 'ledger'
    || S.mode === 'listing';
  $('dot').className = 'dot ' + (S.errors.length ? 'err' : ok ? 'live' : S.mode === 'board' ? 'seed' : 'err');
  $('source').textContent = SOURCE_LABEL[S.mode] || S.mode;
  $('loaded').textContent = S.loadedAt
    ? new Date(S.loadedAt).toLocaleTimeString('zh-CN', {hour12: false}) : '—';
  $('count').textContent = String(S.cycles.length);
  $('built').textContent = S.builtAt
    ? S.builtAt.replace('T', ' ').slice(0, 16)
    : (S.mode === 'ledger' || S.mode === 'listing' ? '实时读取' : '—');

  const banner = $('banner');
  if (message) {
    banner.style.display = 'flex';
    banner.className = 'banner err';
    banner.innerHTML = message;
    return;
  }
  if (S.mode === 'static' || S.mode === 'data') {
    // the normal case: the footer already explains where the numbers come from,
    // a banner here would read like a warning.
    banner.style.display = 'none';
    return;
  }
  if (S.mode === 'board') {
    banner.style.display = 'flex';
    banner.className = 'banner';
    banner.innerHTML = `没读到 <code>ledger/</code>（服务根目录不包含它？），已回退到
      <code>dashboard.json</code>——轮次数据相同，只是少了原始 metrics 明细。
      想看真 ledger：<code>python -m http.server -d benchmarks 8787</code>。`;
    return;
  }
  if (S.mode === 'none') {
    banner.style.display = 'flex';
    banner.className = 'banner err';
    banner.innerHTML = `还没有数据。生成产物：<code>python benchmarks/make_live_cycles.py</code>，`
      + `它会在本页旁边写出 <code>${DATA_FILE}</code>、<code>ledger-index.json</code>。`;
    return;
  }
  if (S.errors.length) {
    banner.style.display = 'flex';
    banner.className = 'banner';
    banner.innerHTML = `部分 ledger 条目读不到：<code>${esc(S.errors.slice(0, 3).join(' · '))}</code>`;
    return;
  }
  banner.style.display = 'none';
}

/* ----------------------------------------------------------------- render */
function render() {
  renderKpis();
  renderPerf();
  renderCumulative();
  renderThroughput();
  renderDecisions();
  renderTable();
}

const measured = () => S.cycles.filter((c) => c.perf_index != null);
const accepted = () => S.cycles.filter((c) => c.accepted);

function median(values) {
  if (!values.length) return null;
  const sorted = values.slice().sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function renderKpis() {
  const all = S.cycles;
  if (!all.length) {
    $('kpis').innerHTML = '<div class="panel empty">还没有轮次数据。</div>';
    return;
  }
  const last = all[all.length - 1];
  const acc = accepted();
  const recent = measured().slice(-10).map((c) => c.perf_index);
  const gaps = gapRuns(all);
  const cells = [
    {label: '总轮次', value: String(all.length), hint: `${all[0].stamp} → ${last.stamp}`},
    {label: '合入', value: String(acc.length), hint: `占比 ${share(acc.length, all.length)}`},
    {label: '否决 / 未测', value: `${all.filter((c) => c.decision === 'rejected').length} / ${all.filter((c) => c.perf_index == null).length}`, hint: '未测=无 perf_index'},
    {label: '当前累计', value: `×${fmt(last.cumulative, 3)}`, hint: 'accepted 几何链乘', tone: 'acc'},
    {label: '近 10 轮中位', value: fmt(median(recent), 3), hint: `门禁 ${GATE.toFixed(2)}`, tone: cls(median(recent))},
    {label: '未测缺口', value: String(gaps.length), hint: gaps.length ? `最长 ${gaps[0].length} 轮` : '无', tone: gaps.length ? 'warn' : ''},
    {label: '最新一轮', value: last.stamp, hint: `${last.run_id} · ${DECISION[last.decision] || last.decision}`},
  ];
  $('kpis').innerHTML = cells.map((c) => `
    <div class="k"><span>${esc(c.label)}</span>
      <b class="${esc(c.tone || '')}">${esc(c.value)}</b>
      <i>${esc(c.hint)}</i></div>`).join('');
}

/** Runs of consecutive cycles with no perf_index — the "we stopped measuring" holes. */
function gapRuns(cycles) {
  const runs = [];
  let start = null;
  cycles.forEach((c, i) => {
    if (c.perf_index == null) {
      if (start == null) start = i;
    } else if (start != null) {
      runs.push({from: cycles[start].n, to: cycles[i - 1].n, length: i - start});
      start = null;
    }
  });
  if (start != null) runs.push({from: cycles[start].n, to: cycles[cycles.length - 1].n, length: cycles.length - start});
  return runs.sort((a, b) => b.length - a.length);
}

/* ------------------------------------------------------------------ chart */
/** Pick a human step (1/2/2.5/5 × 10^k) so grid lines land on round numbers. */
function niceScale(lo, hi, target = 7) {
  const span = hi - lo || Math.abs(hi) || 1;
  const raw = span / Math.max(target - 1, 1);
  const steps = [0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10,
                 20, 25, 50, 100, 200, 250, 500, 1000, 2500, 5000];
  const step = steps.find((s) => s >= raw) || steps[steps.length - 1];
  const nlo = Math.floor(lo / step) * step;
  const nhi = Math.ceil(hi / step) * step;
  const ticks = [];
  for (let v = nlo; v <= nhi + step * 1e-6; v += step) ticks.push(Number(v.toFixed(10)));
  const text = String(step);
  const dot = text.indexOf('.');
  const decimals = dot < 0 ? 0 : text.length - dot - 1;
  return {lo: nlo, hi: nhi, step, ticks, decimals};
}
function chart(points, opts = {}) {
  const {
    width = 1080, height = 300, title = '', ylabel = '', xlabel = '',
    step = false, bands = [], hlines = [], vlines = [], digits = 2, zero = false,
    radius = 3.6, xTicks = 12, connect = true, yMin = null, dotStroke = '#0b1016',
  } = opts;
  if (!points.length) return '<div class="empty">没有数据</div>';

  const padL = 56, padR = 16, padT = title ? 26 : 14, padB = 40;
  const w = width - padL - padR, h = height - padT - padB;

  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y).concat(hlines.map((l) => l.y));
  let x0 = Math.min(...xs), x1 = Math.max(...xs);
  if (x0 === x1) { x0 -= 0.5; x1 += 0.5; }
  let y0 = zero ? 0 : Math.min(...ys), y1 = Math.max(...ys);
  if (y0 === y1) { y0 -= 0.1; y1 += 0.1; }
  let grid;
  if (zero) {
    y0 = 0;
    grid = niceScale(0, y1, 6);
    y1 = grid.hi;
  } else {
    const pad = (y1 - y0) * 0.10;
    let low = y0 - pad, high = y1 + pad;
    if (opts.yMin != null) low = Math.max(low, opts.yMin);
    grid = niceScale(low, high, 7);
    y0 = grid.lo; y1 = grid.hi;
  }
  const tickDigits = grid.decimals;
  const sx = (x) => padL + (x - x0) / (x1 - x0) * w;
  const sy = (y) => padT + h - (y - y0) / (y1 - y0) * h;

  let g = '';
  bands.forEach((band) => {
    const top = sy(Math.min(band.to, y1));
    const bottom = sy(Math.max(band.from, y0));
    if (bottom <= top) return;
    g += `<rect x="${padL}" y="${top.toFixed(1)}" width="${w}" height="${(bottom - top).toFixed(1)}"
      fill="${band.color}" opacity="${band.opacity ?? 0.10}"/>`;
    if (band.label) {
      // label under the band: the points live on the 1.00 line, the space below is empty
      g += `<text x="${padL + w}" y="${(bottom + 12).toFixed(1)}" text-anchor="end"
        fill="${band.color}" opacity=".7" style="font-size:10px">${esc(band.label)}</text>`;
    }
  });

  grid.ticks.forEach((value) => {
    const y = sy(value);
    if (y < padT - 0.5 || y > padT + h + 0.5) return;
    g += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + w}" y2="${y.toFixed(1)}" stroke="#233040"/>`;
    g += `<text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end">${value.toFixed(tickDigits)}</text>`;
  });

  vlines.forEach((line) => {
    if (line.x < x0 || line.x > x1) return;
    const x = sx(line.x);
    g += `<line x1="${x.toFixed(1)}" y1="${padT}" x2="${x.toFixed(1)}" y2="${(padT + h).toFixed(1)}"
      stroke="${line.color || '#4a5d73'}" stroke-width="1" stroke-dasharray="4 5" opacity=".8"/>`;
    if (line.label) {
      g += `<text x="${(x - 6).toFixed(1)}" y="${(padT + 12).toFixed(1)}" text-anchor="end"
        fill="${line.color || '#7e91a6'}" style="font-size:10px">${esc(line.label)}</text>`;
    }
  });

  hlines.forEach((line) => {
    const y = sy(line.y);
    g += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + w}" y2="${y.toFixed(1)}"
      stroke="${line.color}" stroke-width="1.3" stroke-dasharray="5 4" opacity=".85"/>`;
    if (line.label) {
      const lw = String(line.label).length * 6.1 + 12;
      const rx = padL + w - lw;
      g += `<rect x="${rx.toFixed(1)}" y="${(y - 17).toFixed(1)}" width="${lw.toFixed(1)}" height="15"
        rx="4" fill="#0d151d" opacity=".85"/>`;
      g += `<text x="${(rx + lw - 6).toFixed(1)}" y="${(y - 6).toFixed(1)}" fill="${line.color}"
        text-anchor="end" style="font-size:10px">${esc(line.label)}</text>`;
    }
  });

  g += `<line x1="${padL}" y1="${(padT + h).toFixed(1)}" x2="${padL + w}" y2="${(padT + h).toFixed(1)}"
    stroke="#2a3a4c"/>`;

  // ticks live on the cycle-number axis, not on the point index: a sparsely
  // measured series must not produce an uneven, abruptly ending rule
  const xraw = (x1 - x0) / Math.max(1, xTicks);
  const xmag = Math.pow(10, Math.floor(Math.log10(Math.max(1e-9, xraw))));
  const xnorm = xraw / xmag;
  const xstep = Math.max(1, (xnorm <= 1 ? 1 : xnorm <= 2 ? 2 : xnorm <= 5 ? 5 : 10) * xmag);
  for (let v = Math.ceil(x0 / xstep) * xstep; v <= x1 + 1e-9; v += xstep) {
    const x = sx(v);
    const anchor = x < padL + 12 ? 'start' : (x > padL + w - 12 ? 'end' : 'middle');
    g += `<text x="${x.toFixed(1)}" y="${padT + h + 16}" text-anchor="${anchor}">${esc('#' + Number(v.toFixed(6)))}</text>`;
  }
  if (xlabel) g += `<text x="${padL + w / 2}" y="${padT + h + 31}" text-anchor="middle"
    style="font-size:10.5px;letter-spacing:.04em">${esc(xlabel)}</text>`;

  if (connect) {
    let d = '';
    let prev = null;
    points.forEach((p) => {
      const gap = prev && Math.abs(p.x - prev.x) > 1.5;
      if (!prev || gap) d += `M${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
      else if (step) d += `L${sx(p.x).toFixed(1)},${sy(prev.y).toFixed(1)}L${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
      else d += `L${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
      prev = p;
    });
    g += `<path d="${d}" fill="none" stroke="#3d5a75" stroke-width="1.6"/>`;
  }

  points.forEach((p) => {
    const color = p.c || '#38bdf8';
    const r = p.r == null ? radius : p.r;
    if (!r) return;
    const ring = dotStroke === 'none' ? ''
      : ` stroke="${dotStroke}" stroke-width="1.2"`;
    g += `<circle cx="${sx(p.x).toFixed(1)}" cy="${sy(p.y).toFixed(1)}" r="${r}"
      fill="${color}"${ring}><title>${esc(p.tip || '')}</title></circle>`;
  });

  return `<svg viewBox="0 0 ${width} ${height}" width="100%"
    style="height:auto;display:block" preserveAspectRatio="xMidYMid meet" role="img">
    ${title ? `<text x="${padL}" y="16" fill="#c8d6e5" style="font-size:12px;font-weight:600">${esc(title)}</text>` : ''}
    ${ylabel ? `<text transform="translate(13,${padT + h / 2}) rotate(-90)" text-anchor="middle">${esc(ylabel)}</text>` : ''}
    ${g}</svg>`;
}

function legendHtml() {
  return `<div class="legend">
    ${Object.entries(DECISION).filter(([k]) => k !== 'unknown' && k !== 'skipped').map(([k, label]) =>
      `<span><i style="background:${COLOR[k]}"></i>${esc(label)}</span>`).join('')}
    <span><i style="background:#64748b"></i>未测</span>
  </div>`;
}

/** Panel chrome: title on the left, free-form meta (legend, counts) on the right. */
function panelHtml(title, meta, body) {
  return `<div class="panel">
    <div class="ph"><h3>${esc(title)}</h3><span class="meta">${meta}</span></div>
    ${body}</div>`;
}

/** The trailing run of cycles with no perf_index, as a chart annotation. */
function trailingGap() {
  const all = S.cycles;
  if (!all.length || all[all.length - 1].perf_index != null) return null;
  let start = all.length - 1;
  while (start > 0 && all[start - 1].perf_index == null) start -= 1;
  return {after: all[start - 1] ? all[start - 1].n : all[start].n, count: all.length - start};
}

function renderPerf() {
  const rows = measured();
  const dense = rows.length > 400;
  const radius = dense ? 1.9 : rows.length > 150 ? 2.6 : 3.6;
  const points = rows.map((c) => ({
    x: c.n, y: c.perf_index, c: COLOR[c.decision] || '#38bdf8',
    r: c.accepted ? Math.max(radius, 3.2) : radius,
    tip: `#${c.n} ${c.run_id} · ${DECISION[c.decision] || c.decision} · perf_index ${fmt(c.perf_index, 4)}`,
    tick: '#' + c.n,
  }));
  if (!points.length) { $('perf').innerHTML = '<div class="panel empty">没有带 perf_index 的轮次。</div>'; return; }
  const gaps = gapRuns(S.cycles);
  const tail = trailingGap();
  const vlines = tail && tail.count > 1
    ? [{x: tail.after + 0.5, color: '#7f8fa6', label: `此后 ${tail.count} 轮未测`}]
    : [];
  $('perf').innerHTML = panelHtml(
    'perf_index · 全部轮次（同轮 ABBA 配对）',
    `${legendHtml()}`,
    `${chart(points, {
      ylabel: 'perf_index vs 同轮 baseline', xlabel: '优化周期（cycle #）', digits: 2,
      dotStroke: dense ? 'none' : '#0b1016',
      hlines: [{y: GATE, color: '#34d399', label: `门禁 G3 ${GATE.toFixed(2)}`}],
      bands: [{from: AA[0], to: AA[1], color: '#38bdf8', label: 'A/A 噪声带 0.98–1.02'}],
      vlines,
    })}
    <div class="gaps">${gaps.length
      ? gaps.map((g) => `<span class="gap">第 ${g.from}–${g.to} 轮未测（${g.length} 轮）</span>`).join('')
      : '<span class="gap">没有未测缺口</span>'}</div>
    <p class="note">每点是一轮的同基线比值，不是跨历史绝对值；点在 1.00 附近波动属于 A/A 噪声（基线 ≈1.007）。
      缺口处断开连线，不插值。</p>`);
}

function renderCumulative() {
  const last = S.cycles[S.cycles.length - 1];
  const points = S.cycles.map((c) => ({
    x: c.n, y: c.cumulative,
    c: c.accepted ? COLOR.accepted : c === last ? '#38bdf8' : '#3d5a75',
    // the flat stretches are hundreds of identical points; a dot there is noise
    r: c.accepted ? 4 : c === last ? 3.4 : 0,
    tip: `#${c.n} 累计 ×${fmt(c.cumulative, 4)}${c.accepted ? '（本轮合入）' : ''}`,
    tick: '#' + c.n,
  }));
  const acc = accepted().length;
  $('cum').innerHTML = panelHtml(
    '累计加速（仅合入轮次相乘）',
    `<span class="meta">${acc} 次合入 → ×${fmt(last.cumulative, 3)}</span>`,
    `${chart(points, {
      ylabel: '×', xlabel: '优化周期（cycle #）', digits: 2, step: true, radius: 3, yMin: 1,
    })}
    <p class="note">阶梯只在 decision=accepted 且 perf_index 存在的轮次上抬升；其余轮次是平台的灰色点。</p>`);
}

function renderThroughput() {
  const series = [
    {key: 'decode_b8', title: 'B8 decode 绝对吞吐', unit: 'tok/s', better: 'high'},
    {key: 'decode_b1', title: 'B1 decode 绝对吞吐', unit: 'tok/s', better: 'high'},
    {key: 'prefill_512', title: 'prefill 512 · p50 TTFT', unit: 'ms', better: 'low'},
  ];
  const panels = series.map((def) => {
    const rows = S.cycles.filter((c) => c.cases && c.cases[def.key] && c.cases[def.key].candidate != null);
    if (!rows.length) return '';
    const points = rows.map((c) => ({
      x: c.n, y: c.cases[def.key].candidate,
      c: c.accepted ? COLOR.accepted : '#3d5a75', r: c.accepted ? 4 : 2.6,
      tip: `#${c.n} ${c.run_id} · ${fmt(c.cases[def.key].candidate, 1)} ${def.unit}`,
      tick: '#' + c.n,
    }));
    const best = def.better === 'low' ? Math.min(...rows.map((c) => c.cases[def.key].candidate))
                                     : Math.max(...rows.map((c) => c.cases[def.key].candidate));
    return panelHtml(
      def.title,
      `<span class="meta">${rows.length} 轮有数 · 最佳 ${fmt(best, def.unit === 'ms' ? 0 : 1)} ${def.unit} · ${
        def.better === 'low' ? '越低越好' : '越高越好'}</span>`,
      chart(points, {ylabel: def.unit, xlabel: '优化周期（cycle #）', digits: 0, radius: 2.6, height: 250}));
  }).join('');
  $('abs').innerHTML = (panels || '<div class="panel empty">没有实测吞吐。</div>')
    + `<p class="note">每点是当轮 candidate 的实测值，绿点=当轮合入；右侧最后一个绿点是最近一次测到的轮次。
       中间空档是那几轮没有实测数据，不补点。</p>`;
}

function renderDecisions() {
  const total = S.cycles.length;
  const order = ['accepted', 'rejected', 'inconclusive', 'timeout', 'skipped', 'unknown'];
  const tone = {accepted: 'good', rejected: 'bad', inconclusive: 'mid', timeout: 'mid',
                skipped: 'none', unknown: 'none'};
  const counts = order.map((key) => ({
    key, label: DECISION[key] || key,
    n: S.cycles.filter((c) => (c.decision || 'unknown') === key).length,
  })).filter((row) => row.n);
  const unmeasured = S.cycles.filter((c) => c.perf_index == null).length;
  const bar = (n, color) => `<div style="position:relative;height:8px;background:#0d1620;
      border-radius:5px;overflow:hidden">
      <div style="position:absolute;inset:0 auto 0 0;width:${(n / total * 100).toFixed(1)}%;
        background:${color};opacity:.9;border-radius:5px"></div></div>`;
  const rows = counts.map((row) => `
    <tr><td><span class="badge ${tone[row.key]}">${esc(row.label)}</span></td>
      <td class="num"><b>${row.n}</b></td>
      <td class="num muted">${share(row.n, total)}</td>
      <td style="width:46%">${bar(row.n, COLOR[row.key])}</td></tr>`).join('');
  $('decisions').innerHTML = panelHtml(
    '全部轮次的决策分布',
    `<span class="meta">共 ${total} 轮 · ${share(accepted().length, total)} 合入</span>`,
    `<table style="max-width:760px"><thead><tr><th>决策</th><th class="num">轮次</th><th class="num">占比</th><th>分布</th></tr></thead>
      <tbody>${rows}
        <tr><td><span class="badge none">未测</span></td><td class="num"><b>${unmeasured}</b></td>
          <td class="num muted">${share(unmeasured, total)}</td>
          <td style="width:46%">${bar(unmeasured, '#64748b')}</td></tr>
      </tbody></table>
    <p class="note">未测是另一个维度：它按「有没有 perf_index」统计，和决策列会重叠（比如 rejected 但没测到数）。</p>`);
}

/* ------------------------------------------------------------------ table */
function visibleCycles() {
  const rows = S.cycles.slice().reverse();
  const byFilter = rows.filter((c) => {
    if (S.filter === 'all') return true;
    if (S.filter === 'accepted') return c.accepted;
    if (S.filter === 'rejected') return c.decision === 'rejected';
    if (S.filter === 'unmeasured') return c.perf_index == null;
    return true;
  });
  return S.window === 0 ? byFilter : byFilter.slice(0, S.window);
}

function renderTable() {
  const rows = visibleCycles();
  if (!rows.length) { $('cycles').innerHTML = '<div class="panel empty">当前筛选下没有轮次。</div>'; return; }
  const body = rows.map((c) => {
    const b8 = (c.cases || {}).decode_b8 || {};
    const acc = c.accuracy || {};
    return `<tr>
      <td class="num muted">#${c.n}</td>
      <td class="tag">${esc(c.run_id)}</td>
      <td class="mono muted">${esc(c.stamp)}</td>
      <td><span class="badge ${c.accepted ? 'good' : c.decision === 'rejected' ? 'bad' : c.decision === 'unknown' ? 'none' : 'mid'}">${esc(DECISION[c.decision] || c.decision)}</span></td>
      <td class="num ${c.perf_index == null ? 'muted' : cls(c.perf_index)}">${c.perf_index == null ? '未测' : fmt(c.perf_index, 4)}</td>
      <td class="num mono">${b8.candidate == null ? '—' : `${fmt(b8.baseline, 1)} → ${fmt(b8.candidate, 1)}`}</td>
      <td class="num muted">${acc.exact == null ? '—' : `${acc.exact}/${acc.total ?? '?'}`}</td>
      <td class="num muted">${c.cv_max == null ? '—' : fmt(c.cv_max * 100, 1) + '%'}</td>
      <td class="mono">${esc(c.sha || '—')}</td>
      <td class="muted" style="max-width:220px;overflow:hidden;text-overflow:ellipsis">${esc(c.proposal_id || '')}</td>
      <td class="muted" style="max-width:340px;overflow:hidden;text-overflow:ellipsis"${
        c.reason ? ` title="${esc(c.reason)}"` : ''}>${c.reason ? esc(c.reason) : '—'}</td>
    </tr>`;
  }).join('');
  $('cycles').innerHTML = panelHtml(
    '周期明细',
    `<span class="meta">显示 ${rows.length} / ${S.cycles.length} 轮</span>`,
    `<div class="scroll"><table><thead><tr>
      <th class="num">#</th><th>run_id</th><th>时间</th><th>决策</th>
      <th class="num">perf_index</th><th class="num">B8 tok/s</th><th class="num">精度</th>
      <th class="num">CV</th><th>commit</th><th>提案</th><th>理由</th>
    </tr></thead><tbody>${body}</tbody></table></div>
    <p class="note">新的在上。CV 是当轮样本里最差的变异系数，如实测值。</p>`);
}

/* ---------------------------------------------------------------- wiring */
document.querySelectorAll('[data-filter]').forEach((btn) => {
  btn.addEventListener('click', () => {
    S.filter = btn.dataset.filter;
    document.querySelectorAll('[data-filter]').forEach((b) => b.classList.toggle('on', b === btn));
    renderTable();
  });
});

$('window').addEventListener('change', (e) => {
  S.window = Number(e.target.value);
  renderTable();
});

$('reload').addEventListener('click', () => refresh({announce: true}));
$('dir').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('reload').click(); });

/** One refresh pass: http reads the ledger, file:// re-reads the local bundle. */
function refresh(opts = {}) {
  if (location.protocol === 'file:') return loadDataFile(opts);
  return load($('dir').value.trim() || '../../ledger/', opts)
    .then((ok) => ok || loadDataFile(opts));
}

(async function boot() {
  if (window.__STATIC__ && adoptEmbedded()) {
    // snapshot: no polling, no directory input — the numbers cannot change
    const row = $('dir').closest('.sel-row');
    if (row) row.style.display = 'none';
    render();
    setStatus();
    return;
  }
  // no data is baked into this page: it is a static shell, the numbers live in
  // the generated bundle (or, over http, straight in the ledger).
  if (location.protocol !== 'file:') {
    const ok = await load('../../ledger/', {announce: false});
    if (!ok) await loadDataFile({announce: false});
  } else {
    await loadDataFile({announce: false});
  }
  setStatus();
  if (!S.cycles.length) return;

  setInterval(async () => {
    if (location.protocol === 'file:') {
      const before = S.fingerprint;
      await loadDataFile({announce: false});
      if (S.fingerprint !== before) setStatus();
      else $('loaded').textContent = new Date().toLocaleTimeString('zh-CN', {hour12: false});
      return;
    }
    try {
      const index = await fetchJson('ledger-index.json');
      const next = `${index.count}:${(index.runs || []).slice(-1)[0] || ''}`;
      if (next !== S.fingerprint && next !== fingerprintLoose(S.cycles)) {
        await load($('dir').value.trim() || '../../ledger/', {announce: true});
      } else {
        $('loaded').textContent = new Date().toLocaleTimeString('zh-CN', {hour12: false});
      }
    } catch (err) { /* keep the last good view */ }
  }, REFRESH_MS);
})();

function fingerprintLoose(cycles) {
  return `${cycles.length}:${cycles.length ? cycles[cycles.length - 1].run_id : ''}`;
}
"""

_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>@@title@@</title>
<style>@@css@@</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div class="brand">
      <b>mini-vllm · 轮次实况</b>
      <span>每一轮都在图上：合入、否决，以及没测到数据的那些轮</span>
    </div>
    <div class="spacer"></div>
    <div class="status">
      <span class="pill"><span id="dot" class="dot seed"></span><b id="source">未加载</b></span>
      <span class="pill">轮次 <b id="count">—</b></span>
      <span class="pill">读取于 <b id="loaded">—</b></span>
      <span class="pill">数据 build <b id="built">—</b></span>
    </div>
  </header>

  <div class="sel-row">
    <label>ledger 目录</label>
    <input id="dir" value="../../ledger/" spellcheck="false"/>
    <button id="reload">重新加载</button>
    <a class="pill" href="live.html">版本看板 →</a>
  </div>

  <div id="banner" class="banner" style="display:none"></div>

  <div id="kpis" class="grid kpi"></div>

  <h2><i class="no">01</i>性能优化曲线<span class="hint">每轮 perf_index（同轮 ABBA 配对），含否决与未测</span></h2>
  <div id="perf"></div>

  <h2><i class="no">02</i>累计加速<span class="hint">只有合入轮次抬高阶梯</span></h2>
  <div id="cum"></div>

  <h2><i class="no">03</i>分项实测<span class="hint">每轮 candidate 绝对值；绿点=当轮合入</span></h2>
  <div id="abs" class="grid"></div>

  <h2><i class="no">04</i>决策分布<span class="hint">全部轮次</span></h2>
  <div id="decisions"></div>

  <h2><i class="no">05</i>周期明细<span class="hint">全部轮次，新的在上</span></h2>
  <div class="chips">
    <button data-filter="all" class="on">全部</button>
    <button data-filter="accepted">仅合入</button>
    <button data-filter="rejected">仅否决</button>
    <button data-filter="unmeasured">仅未测</button>
  </div>
  <div class="sel-row">
    <label>窗口</label>
    <select id="window">
      <option value="50">最近 50 轮</option>
      <option value="100" selected>最近 100 轮</option>
      <option value="200">最近 200 轮</option>
      <option value="0">全部</option>
    </select>
  </div>
  <div id="cycles"></div>

  <div class="footer">@@footer@@</div>
</div>
@@data@@<script>@@js@@</script>
</body>
</html>
"""


FOOTER_RUNTIME = """    <span>静态页，不含任何数字：打开或刷新时读同目录的 <code>live-cycles-data.js</code>（由 <code>ledger/</code> 生成）。</span>
    <span>用 http 打开则直读 <code>ledger-index.json</code> → 目录列表 → <code>dashboard.json</code>。</span>
    <span>两种方式每 {seconds} 秒比对一次轮次指纹。</span>
    <span>口径见 <a href="../../DASHBOARD.md">benchmarks/DASHBOARD.md</a>。</span>"""

FOOTER_STATIC = """    <span>单文件快照：数字在生成时内嵌在这张页里，打开即看，不联网、不读 <code>ledger/</code>。</span>
    <span>它不会自己更新；要最新轮次用同目录的 <code>live-cycles.html</code>。</span>
    <span>口径见 <code>benchmarks/DASHBOARD.md</code>。</span>"""


def build_page(seed: dict | None = None) -> str:
    """The shell — no data inside, unless a seed is passed (single-file build)."""
    js = (
        _JS.replace("__REFRESH_MS__", str(REFRESH_MS))
        .replace("__GATE__", f"{GATE:.2f}")
        .replace("__DATA_FILE__", json.dumps(DATA))
    )
    if seed is None:
        data_block = ""
        footer = FOOTER_RUNTIME.format(seconds=REFRESH_MS // 1000)
    else:
        payload = build_data(seed).replace("</", "<\\/")  # never close the tag early
        data_block = f"<script>\n{payload}window.__STATIC__ = true;\n</script>\n"
        footer = FOOTER_STATIC
    html = _PAGE
    for key, value in (
        ("@@title@@", PAGE_TITLE),
        ("@@css@@", _CSS),
        ("@@js@@", js),
        ("@@data@@", data_block),
        ("@@footer@@", footer),
        ("@@refresh_s@@", str(REFRESH_MS // 1000)),
    ):
        html = html.replace(key, value)
    return html


def build_static(seed: dict) -> str:
    """One portable file: the same board with the cycles baked in."""
    return build_page(seed)


def build_data(seed: dict) -> str:
    """The artifact the page reads on every refresh: ``window.__CYCLES__ = {...}``."""
    payload = json.dumps(seed, ensure_ascii=False, separators=(",", ":"))
    return f"/* generated by benchmarks/make_live_cycles.py — do not edit */\nwindow.__CYCLES__ = {payload};\n"


def write(out_dir: Path = DASHBOARD, ledger_dir: Path = LEDGER) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    seed = collect_seed(ledger_dir)
    page = out_dir / PAGE
    page.write_text(build_page())
    data = out_dir / DATA
    data.write_text(build_data(seed))
    index = out_dir / INDEX
    index.write_text(json.dumps(build_index(seed), ensure_ascii=False, indent=1) + "\n")
    return [page, data, index]


def write_static(path: Path, ledger_dir: Path = LEDGER) -> Path:
    """Write the single-file snapshot (no sibling data file, no refresh)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    seed = collect_seed(ledger_dir)
    path.write_text(build_static(seed))
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="build the runtime-loading per-cycle board")
    parser.add_argument("--out-dir", default=str(DASHBOARD))
    parser.add_argument("--ledger-dir", default=str(LEDGER))
    parser.add_argument(
        "--static", nargs="?", const="", default=None, metavar="PATH",
        help="also/instead write one self-contained html with the cycles baked in",
    )
    args = parser.parse_args()
    if args.static is not None:
        target = Path(args.static) if args.static else Path(args.out_dir) / STATIC
        out = write_static(target, Path(args.ledger_dir))
        seed = collect_seed(Path(args.ledger_dir))
        print(
            f"live snapshot: {out}  (single file, {len(seed['cycles'])} cycles, "
            f"{out.stat().st_size / 1024:.0f} KB)"
        )
        return 0

    page, data, index = write(Path(args.out_dir), Path(args.ledger_dir))
    seed = collect_seed(Path(args.ledger_dir))
    kb = lambda p: p.stat().st_size / 1024  # noqa: E731
    print(
        f"live cycles: {page}  (static shell, {kb(page):.0f} KB)\n"
        f"             {data.name}  ({len(seed['cycles'])} cycles, {kb(data):.0f} KB)\n"
        f"             {index.name}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
