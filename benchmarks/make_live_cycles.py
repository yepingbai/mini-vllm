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
  --bg:#0b1016;--panel:#111a23;--panel2:#0e1620;--line:#1e2a37;--text:#e6edf3;--dim:#8fa3b8;
  --green:#34d399;--red:#f87171;--amber:#fbbf24;--cyan:#38bdf8;--violet:#a78bfa;--slate:#64748b;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
  font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",Roboto,sans-serif}
a{color:var(--cyan);text-decoration:none}
a:hover{text-decoration:underline}
.wrap{max-width:1500px;margin:0 auto;padding:20px 22px 60px}
header.top{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin-bottom:18px}
.brand{display:flex;align-items:baseline;gap:10px}
.brand b{font-size:18px;letter-spacing:.3px}
.brand span{color:var(--dim);font-size:12px}
.spacer{flex:1}
.pill{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;
  border:1px solid var(--line);background:var(--panel2);font-size:12px;color:var(--dim);white-space:nowrap}
.pill b{color:var(--text);font-weight:600}
.dot{width:7px;height:7px;border-radius:50%;background:var(--slate)}
.dot.live{background:var(--green);box-shadow:0 0 0 3px rgba(52,211,153,.15)}
.dot.seed{background:var(--amber)}
.dot.err{background:var(--red)}
button,input,select{font:inherit;color:inherit;background:var(--panel2);
  border:1px solid var(--line);border-radius:8px;padding:6px 10px}
button{cursor:pointer}
button:hover{border-color:#2c3e52;background:#131f2b}
button.on{border-color:#2f5d7c;background:#152b3a;color:#bfe4ff}
input{min-width:300px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
h2{font-size:14px;font-weight:600;margin:26px 0 10px;color:#c8d6e5;
  display:flex;align-items:center;gap:8px}
h2 .hint{font-weight:400;color:var(--dim);font-size:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.grid{display:grid;gap:14px}
.grid.kpi{grid-template-columns:repeat(auto-fit,minmax(164px,1fr))}
.grid.two{grid-template-columns:repeat(auto-fit,minmax(430px,1fr))}
.grid.three{grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.kpi .k{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.kpi .k span{display:block;color:var(--dim);font-size:12px}
.kpi .k b{display:block;font-size:24px;font-weight:650;letter-spacing:.4px;margin-top:4px}
.kpi .k i{display:block;font-style:normal;color:var(--dim);font-size:11px;margin-top:2px}
.up{color:var(--green)}.down{color:var(--red)}.flat{color:var(--dim)}
table{width:100%;border-collapse:collapse;font-size:12.5px;font-variant-numeric:tabular-nums}
th{position:sticky;top:0;background:#101a24;color:var(--dim);font-weight:600;text-align:left;
  padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:2}
td{padding:7px 10px;border-bottom:1px solid #16202b;white-space:nowrap}
tbody tr:hover{background:#131f2b}
.num{text-align:right}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.muted{color:var(--dim)}
.tag{display:inline-block;padding:1px 7px;border-radius:6px;background:#16283a;font-size:11px;
  font-family:ui-monospace,Menlo,monospace;color:#a9c4dd}
.badge{display:inline-block;padding:1px 6px;border-radius:5px;font-size:11px;font-variant-numeric:tabular-nums}
.badge.good{color:#0b1016;background:var(--green)}
.badge.bad{color:#0b1016;background:var(--red)}
.badge.mid{color:#0b1016;background:var(--amber)}
.badge.none{color:#c8d6e5;background:#26333f}
.scroll{max-height:560px;overflow:auto;border:1px solid var(--line);border-radius:12px}
.note{color:var(--dim);font-size:11.5px;margin:8px 2px 0;line-height:1.6}
.banner{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:10px;
  border:1px solid #3a2f12;background:rgba(251,191,36,.08);color:#e8c877;font-size:12.5px;margin:10px 0}
.banner.err{border-color:#3d1d1d;background:rgba(248,113,113,.08);color:#f0a0a0}
.banner code{background:#1a2430;padding:1px 6px;border-radius:5px;font-size:11.5px}
.empty{color:var(--dim);font-size:13px;padding:18px 4px}
svg text{font-size:11px;fill:#8fa3b8}
.sel-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px}
.sel-row label{color:var(--dim);font-size:12px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.chip{display:inline-flex;gap:6px;align-items:center;padding:3px 9px;border-radius:999px;
  background:var(--panel2);border:1px solid var(--line);font-size:11.5px;color:var(--dim)}
.chip b{color:var(--text)}
.gaps{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.gap{padding:3px 9px;border-radius:8px;background:#161d26;border:1px solid #22303d;
  font-size:11.5px;color:#9fb3c8;font-variant-numeric:tabular-nums}
.legend{display:flex;gap:14px;flex-wrap:wrap;color:var(--dim);font-size:11.5px;margin-top:6px}
.legend i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px}
.logic{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;font-size:11.5px;color:var(--dim)}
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
const cls = (v) => (num(v) == null ? 'flat' : v >= GATE ? 'up' : 'down');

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
    const accepted = r.decision === 'accepted' && r.perf_index != null;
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

const fingerprintOf = (cycles) => `${cycles.length}:${cycles.length ? cycles[cycles.length - 1].run_id : ''}`;

/* ----------------------------------------------------------------- status */
const SOURCE_LABEL = {
  data: 'data · 本地产物',
  ledger: 'ledger · 逐轮读取',
  listing: 'ledger · 目录列表',
  board: 'dashboard.json',
  none: '未加载',
};

function setStatus(message) {
  const ok = S.mode === 'data' || S.mode === 'ledger' || S.mode === 'listing';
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
  if (S.mode === 'data') {
    banner.style.display = 'flex';
    banner.className = 'banner';
    banner.innerHTML = location.protocol === 'file:'
      ? `静态页 + 本地产物：每次刷新都用 <code>&lt;script&gt;</code> 重新读一遍同目录的
         <code>${DATA_FILE}</code>（它由 ledger 生成），所以新轮次只要产物更新了就能看到，
         不需要开服务器、也不用重新生成这一页。`
      : `本页没有内嵌数据，读的是同目录的 <code>${DATA_FILE}</code>；要逐轮直读
         <code>ledger/</code>：<code>python -m http.server -d benchmarks 8787</code>。`;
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
    {label: '当前累计', value: `×${fmt(last.cumulative, 3)}`, hint: 'accepted 几何链乘'},
    {label: '近 10 轮中位', value: fmt(median(recent), 3), hint: `门禁 ${GATE.toFixed(2)}`, tone: cls(median(recent))},
    {label: '未测缺口', value: String(gaps.length), hint: gaps.length ? `最长 ${gaps[0].length} 轮` : '无'},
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
    step = false, bands = [], hlines = [], digits = 2, zero = false,
    radius = 3.6, xTicks = 12, connect = true, yMin = null,
  } = opts;
  if (!points.length) return '<div class="empty">没有数据</div>';

  const padL = 56, padR = 16, padT = title ? 26 : 14, padB = 34;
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

  hlines.forEach((line) => {
    const y = sy(line.y);
    g += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + w}" y2="${y.toFixed(1)}"
      stroke="${line.color}" stroke-width="1.3" stroke-dasharray="5 4" opacity=".85"/>`;
    g += `<text x="${padL + 6}" y="${(y - 5).toFixed(1)}" fill="${line.color}"
      style="font-size:10px">${esc(line.label || '')}</text>`;
  });

  const every = Math.max(1, Math.ceil(points.length / xTicks));
  points.forEach((p, i) => {
    if (i % every) return;
    g += `<text x="${sx(p.x).toFixed(1)}" y="${padT + h + 16}" text-anchor="middle">${esc(p.tick ?? p.x)}</text>`;
  });
  if (xlabel) g += `<text x="${padL + w}" y="${padT + h + 30}" text-anchor="end">${esc(xlabel)}</text>`;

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
    g += `<circle cx="${sx(p.x).toFixed(1)}" cy="${sy(p.y).toFixed(1)}" r="${r}"
      fill="${color}" stroke="#0b1016" stroke-width="1.2"><title>${esc(p.tip || '')}</title></circle>`;
  });

  return `<svg viewBox="0 0 ${width} ${height}" width="100%"
    style="height:auto;display:block" preserveAspectRatio="xMidYMid meet" role="img">
    ${title ? `<text x="${padL}" y="16" fill="#c8d6e5" style="font-size:12px;font-weight:600">${esc(title)}</text>` : ''}
    ${ylabel ? `<text transform="translate(13,${padT + h / 2}) rotate(-90)" text-anchor="middle">${esc(ylabel)}</text>` : ''}
    ${g}</svg>`;
}

function legendHtml() {
  return `<div class="legend">
    ${Object.entries(DECISION).filter(([k]) => k !== 'unknown').map(([k, label]) =>
      `<span><i style="background:${COLOR[k]}"></i>${esc(label)}</span>`).join('')}
    <span><i style="background:#64748b"></i>未测（灰点在 0 线不画）</span>
  </div>`;
}

function renderPerf() {
  const points = measured().map((c) => ({
    x: c.n, y: c.perf_index, c: COLOR[c.decision] || '#38bdf8',
    tip: `#${c.n} ${c.run_id} · ${DECISION[c.decision] || c.decision} · perf_index ${fmt(c.perf_index, 4)}`,
    tick: '#' + c.n,
  }));
  if (!points.length) { $('perf').innerHTML = '<div class="panel empty">没有带 perf_index 的轮次。</div>'; return; }
  const gaps = gapRuns(S.cycles);
  $('perf').innerHTML = `
    <div class="panel">
      ${chart(points, {
        title: 'perf_index · 全部轮次（同轮 ABBA 配对）', ylabel: 'perf_index', digits: 2,
        hlines: [{y: GATE, color: '#34d399', label: `门禁 G3 ${GATE.toFixed(2)}`}],
        bands: [{from: AA[0], to: AA[1], color: '#38bdf8', label: 'A/A 噪声带 0.98–1.02'}],
      })}
      ${legendHtml()}
      <div class="gaps">${gaps.length
        ? gaps.map((g) => `<span class="gap">第 ${g.from}–${g.to} 轮未测（${g.length} 轮）</span>`).join('')
        : '<span class="gap">没有未测缺口</span>'}</div>
      <p class="note">每点是一轮的同基线比值，不是跨历史绝对值；点在 1.00 附近波动属于 A/A 噪声（基线 ≈1.007）。
        缺口处断开连线，不插值。</p>
    </div>`;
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
  $('cum').innerHTML = `<div class="panel">${chart(points, {
    title: '累计加速（仅合入轮次相乘）', ylabel: '×', digits: 2, step: true, radius: 3, yMin: 1,
  })}<p class="note">阶梯只在 decision=accepted 且 perf_index 存在的轮次上抬升；其余轮次是平台的灰色点。</p></div>`;
}

function renderThroughput() {
  const series = [
    {key: 'decode_b8', title: 'B8 decode 绝对吞吐（tok/s，越高越好）', unit: 'tok/s', better: 'high'},
    {key: 'decode_b1', title: 'B1 decode 绝对吞吐（tok/s，越高越好）', unit: 'tok/s', better: 'high'},
    {key: 'prefill_512', title: 'prefill 512 TTFT（ms，越低越好）', unit: 'ms', better: 'low'},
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
    return `<div class="panel">${chart(points, {
      title: def.title, ylabel: def.unit, digits: 0, radius: 2.6, height: 260,
    })}</div>`;
  }).join('');
  $('abs').innerHTML = panels || '<div class="panel empty">没有实测吞吐。</div>';
}

function renderDecisions() {
  const total = S.cycles.length;
  const order = ['accepted', 'rejected', 'inconclusive', 'timeout', 'skipped', 'unknown'];
  const counts = order.map((key) => ({
    key, label: DECISION[key] || key,
    n: S.cycles.filter((c) => (c.decision || 'unknown') === key).length,
  })).filter((row) => row.n);
  const unmeasured = S.cycles.filter((c) => c.perf_index == null).length;
  const rows = counts.map((row) => `
    <tr><td><span class="badge" style="background:${COLOR[row.key]};color:#0b1016">${esc(row.label)}</span></td>
      <td class="num"><b>${row.n}</b></td>
      <td class="num muted">${share(row.n, total)}</td>
      <td style="width:46%"><div style="position:relative;height:10px;background:#0d1620;border-radius:5px;overflow:hidden">
        <div style="position:absolute;left:0;top:0;bottom:0;width:${(row.n / total * 100).toFixed(1)}%;
          background:${COLOR[row.key]};opacity:.85"></div></div></td></tr>`).join('');
  $('decisions').innerHTML = `
    <div class="panel">
      <table><thead><tr><th>决策</th><th class="num">轮次</th><th class="num">占比</th><th>分布</th></tr></thead>
        <tbody>${rows}
          <tr><td><span class="badge none">未测</span></td><td class="num"><b>${unmeasured}</b></td>
            <td class="num muted">${share(unmeasured, total)}</td>
            <td style="width:46%"><div style="position:relative;height:10px;background:#0d1620;border-radius:5px;overflow:hidden">
              <div style="position:absolute;left:0;top:0;bottom:0;width:${(unmeasured / total * 100).toFixed(1)}%;
                background:#64748b;opacity:.85"></div></div></td></tr>
        </tbody></table>
      <p class="note">未测是另一个维度：它按「有没有 perf_index」统计，和决策列会重叠（比如 rejected 但没测到数）。</p>
    </div>`;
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
      <td><span class="badge" style="background:${COLOR[c.decision] || '#94a3b8'};color:#0b1016">${esc(DECISION[c.decision] || c.decision)}</span></td>
      <td class="num ${c.perf_index == null ? 'muted' : cls(c.perf_index)}">${c.perf_index == null ? '未测' : fmt(c.perf_index, 4)}</td>
      <td class="num mono">${b8.candidate == null ? '—' : `${fmt(b8.baseline, 1)} → ${fmt(b8.candidate, 1)}`}</td>
      <td class="num muted">${acc.exact == null ? '—' : `${acc.exact}/${acc.total ?? '?'}`}</td>
      <td class="num muted">${c.cv_max == null ? '—' : fmt(c.cv_max * 100, 1) + '%'}</td>
      <td class="mono">${esc(c.sha || '—')}</td>
      <td class="muted" style="max-width:220px;overflow:hidden;text-overflow:ellipsis">${esc(c.proposal_id || '')}</td>
      <td class="muted" style="max-width:340px;overflow:hidden;text-overflow:ellipsis" title="${esc(c.reason)}">${esc(c.reason || '')}</td>
    </tr>`;
  }).join('');
  $('cycles').innerHTML = `
    <div class="scroll"><table><thead><tr>
      <th class="num">#</th><th>run_id</th><th>时间</th><th>决策</th>
      <th class="num">perf_index</th><th class="num">B8 tok/s</th><th class="num">精度</th>
      <th class="num">CV</th><th>commit</th><th>提案</th><th>理由</th>
    </tr></thead><tbody>${body}</tbody></table></div>
    <p class="note">显示 ${rows.length} / ${S.cycles.length} 轮（新的在上）。CV 是当轮样本里最差的变异系数，如实测值。</p>`;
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
  <header class="top">
    <div class="brand"><b>mini-vllm</b><span>轮次实况 · 静态页，刷新读本地产物</span></div>
    <div class="spacer"></div>
    <span class="pill"><span id="dot" class="dot seed"></span><b id="source">未加载</b></span>
    <span class="pill">轮次 <b id="count">—</b></span>
    <span class="pill">读取于 <b id="loaded">—</b></span>
    <span class="pill">数据 build <b id="built">—</b></span>
  </header>

  <div class="sel-row">
    <label>ledger 目录</label>
    <input id="dir" value="../../ledger/" spellcheck="false"/>
    <button id="reload">重新加载</button>
    <a class="pill" href="live.html">← 版本看板</a>
  </div>

  <div id="banner" class="banner" style="display:none"></div>

  <div id="kpis" class="grid kpi"></div>

  <h2>perf_index 全轮次 <span class="hint">含否决与未测；门禁线与 A/A 噪声带</span></h2>
  <div id="perf"></div>

  <h2>累计加速 <span class="hint">只有合入轮次抬高阶梯</span></h2>
  <div id="cum"></div>

  <h2>绝对指标 <span class="hint">每轮 candidate 实测值；绿点=当轮合入</span></h2>
  <div id="abs" class="grid"></div>

  <h2>决策分布 <span class="hint">全部轮次</span></h2>
  <div id="decisions" class="grid two"></div>

  <h2>全部轮次 <span class="hint">点筛选、按窗口截取</span></h2>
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

  <p class="note">
    这是一张**静态页**，本身不含任何数字：打开（或刷新）时去读同目录的
    <code>live-cycles-data.js</code>——它由 <code>ledger/</code> 生成，每次发布都会重写，
    所以新轮次不需要重新生成这一页。用 http 打开时更进一步，直读
    <code>ledger-index.json</code> → 目录列表 → <code>dashboard.json</code>；
    两种方式都是每 @@refresh_s@@ 秒比对一次轮次指纹，出现新轮次自动重绘。
    数据口径见 <a href="../../DASHBOARD.md">benchmarks/DASHBOARD.md</a>。
  </p>
</div>
<script>@@js@@</script>
</body>
</html>
"""


def build_page() -> str:
    """The static shell — byte-identical for every cycle, no data inside."""
    js = (
        _JS.replace("__REFRESH_MS__", str(REFRESH_MS))
        .replace("__GATE__", f"{GATE:.2f}")
        .replace("__DATA_FILE__", json.dumps(DATA))
    )
    html = _PAGE
    for key, value in (
        ("@@title@@", PAGE_TITLE),
        ("@@css@@", _CSS),
        ("@@js@@", js),
        ("@@refresh_s@@", str(REFRESH_MS // 1000)),
    ):
        html = html.replace(key, value)
    return html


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


def main() -> int:
    parser = argparse.ArgumentParser(description="build the runtime-loading per-cycle board")
    parser.add_argument("--out-dir", default=str(DASHBOARD))
    parser.add_argument("--ledger-dir", default=str(LEDGER))
    args = parser.parse_args()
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
