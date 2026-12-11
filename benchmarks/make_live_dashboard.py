"""Build ``dashboard/live.html`` — a dashboard that loads its data at runtime.

The static board (``index.html``) is rebuilt every cycle and ships its numbers
inside the file.  This one is the opposite: it ships *no* numbers, only the
loader, and reads the version artifacts straight out of the directory when the
page opens::

    benchmarks/results/versions/index.json          # catalogue
    benchmarks/results/versions/vNNN/manifest.json  # one contract per version
    benchmarks/results/versions/vNNN/metrics.csv    # optional, for the detail panel

Why: the artifacts are the source of truth and they keep changing (every cycle
writes a new ledger entry, every accepted merge writes a new ``vNNN``).  A page
that re-reads them on open — and then polls for changes — never needs a rebuild
to stay honest.

Two modes:

* **live** — served over http(s); the page fetches the directory and re-fetches
  every ``REFRESH_MS``, so a new version shows up without touching the file;
* **seed** — opened from ``file://``; browsers block ``fetch`` on local files,
  so the page falls back to the manifest snapshot embedded at build time and
  says so in the header.

Serve it with::

    python -m http.server -d benchmarks/results 8787
    # http://localhost:8787/dashboard/live.html

Usage::

    python benchmarks/make_live_dashboard.py
    python benchmarks/make_live_dashboard.py --out-dir /tmp/x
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

RESULTS = ROOT / "benchmarks" / "results"
DASHBOARD = RESULTS / "dashboard"
VERSIONS = RESULTS / "versions"
INDEX = "index.json"

PAGE_TITLE = "mini-vllm · 版本性能流"
REFRESH_MS = 30000


# --------------------------------------------------------------------------- #
# seed
# --------------------------------------------------------------------------- #


def collect_seed(versions_dir: Path = VERSIONS) -> dict:
    """Everything the page needs if it cannot fetch: index + every manifest."""
    index_path = versions_dir / INDEX
    index: dict = {"versions": []}
    if index_path.exists():
        try:
            index = json.loads(index_path.read_text())
        except (OSError, json.JSONDecodeError):
            index = {"versions": []}
        else:
            # Same fallback as an unparseable catalogue: the seed is embedded,
            # so a value the page cannot map over would be frozen into
            # live.html.  ``make_dashboard.load_versions`` and
            # ``version_snapshot._load_index`` treat a non-object the same way.
            if not isinstance(index, dict):
                index = {"versions": []}
    manifests: dict[str, dict] = {}
    for path in sorted(versions_dir.glob("*/manifest.json")):
        # Same predicate as ``make_dashboard.load_versions``: the glob decides
        # existence (a fresh clone has no manifests at all), but a manifest that
        # is found and cannot be used is a shipped release the page would list
        # one short -- and the seed is embedded, so the loss would be frozen into
        # live.html until the next build.  ``--check`` compares that file too, so
        # the disagreement would show up as a stale board rather than as the
        # corrupt artifact that caused it.
        try:
            manifest = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"version manifest {path} is present but unreadable: {exc}; "
                "refusing to embed a board that silently drops a release"
            ) from exc
        if not isinstance(manifest, dict) or not manifest.get("version"):
            raise ValueError(
                f"version manifest {path} is not an object carrying a version; "
                "refusing to embed a board that silently drops a release"
            )
        manifests[manifest["version"]] = manifest
    return {
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "versions_dir": "benchmarks/results/versions",
        "index": index,
        "manifests": manifests,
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
input{min-width:280px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
h2{font-size:14px;font-weight:600;margin:26px 0 10px;color:#c8d6e5;
  display:flex;align-items:center;gap:8px}
h2 .hint{font-weight:400;color:var(--dim);font-size:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px 16px}
.grid{display:grid;gap:14px}
.grid.kpi{grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}
.grid.two{grid-template-columns:repeat(auto-fit,minmax(420px,1fr))}
.kpi .k{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.kpi .k span{display:block;color:var(--dim);font-size:12px}
.kpi .k b{display:block;font-size:24px;font-weight:650;letter-spacing:.4px;margin-top:4px}
.kpi .k i{display:block;font-style:normal;color:var(--dim);font-size:11px;margin-top:2px}
.up{color:var(--green)}.down{color:var(--red)}.flat{color:var(--dim)}
table{width:100%;border-collapse:collapse;font-size:12.5px;font-variant-numeric:tabular-nums}
th{position:sticky;top:0;background:#101a24;color:var(--dim);font-weight:600;text-align:left;
  padding:8px 10px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:2}
td{padding:8px 10px;border-bottom:1px solid #16202b;white-space:nowrap}
tbody tr:hover{background:#131f2b}
tbody tr.sel{background:#16283a}
.num{text-align:right}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.muted{color:var(--dim)}
.tag{display:inline-block;padding:1px 7px;border-radius:6px;background:#16283a;font-size:11px;
  font-family:ui-monospace,Menlo,monospace;color:#a9c4dd}
.badge{display:inline-block;padding:1px 6px;border-radius:5px;font-size:11px;font-variant-numeric:tabular-nums}
.badge.good{color:#0b1016;background:var(--green)}
.badge.bad{color:#0b1016;background:var(--red)}
.badge.mid{color:#0b1016;background:var(--amber)}
.scroll{max-height:520px;overflow:auto;border:1px solid var(--line);border-radius:12px}
.note{color:var(--dim);font-size:11.5px;margin:8px 2px 0;line-height:1.6}
.banner{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:10px;
  border:1px solid #3a2f12;background:rgba(251,191,36,.08);color:#e8c877;font-size:12.5px;margin:10px 0}
.banner.err{border-color:#3d1d1d;background:rgba(248,113,113,.08);color:#f0a0a0}
.banner code{background:#1a2430;padding:1px 6px;border-radius:5px;font-size:11.5px}
.empty{color:var(--dim);font-size:13px;padding:18px 4px}
svg text{font-size:11px;fill:#8fa3b8}
svg .axis-line{stroke:#233040}
.sel-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px}
.sel-row label{color:var(--dim);font-size:12px}
.files{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px;margin-top:10px}
.file{display:flex;justify-content:space-between;gap:8px;padding:7px 10px;border-radius:8px;
  background:var(--panel2);border:1px solid var(--line);font-family:ui-monospace,Menlo,monospace;font-size:11.5px}
.file b{font-weight:600;color:var(--text)}
.file.ok b{color:var(--green)}
.file.miss b{color:var(--red)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
"""

_JS = r"""
const CASES = [
  {key:'decode_b1',  label:'B1 decode', unit:'tok/s', digits:1, better:'high'},
  {key:'decode_b8',  label:'B8 decode', unit:'tok/s', digits:1, better:'high'},
  {key:'prefill_512',label:'prefill 512 TTFT', unit:'ms', digits:0, better:'low'},
];
const REFRESH_MS = __REFRESH_MS__;
const SEED = JSON.parse(document.getElementById('seed').textContent);

const S = {
  mode: 'seed',
  dir: '../versions/',
  index: null,
  versions: [],
  manifests: {},
  errors: [],
  loadedAt: 0,
  online: false,
  selected: null,
};

/* ---------------------------------------------------------------- helpers */
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
  {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = (v) => (v == null || Number.isNaN(Number(v)) ? null : Number(v));
const fmt = (v, d = 2) => (num(v) == null ? '—' : num(v).toFixed(d));
const pct = (v) => (num(v) == null ? '—' : ((v - 1) * 100 >= 0 ? '+' : '') + ((v - 1) * 100).toFixed(1) + '%');
const cls = (v) => (num(v) == null ? 'flat' : v > 1.0005 ? 'up' : v < 0.9995 ? 'down' : 'flat');
const badge = (v) => {
  const c = cls(v);
  const tone = c === 'up' ? 'good' : c === 'down' ? 'bad' : 'mid';
  return `<span class="badge ${tone}">×${fmt(v, 3)}</span>`;
};
const stamp = (iso) => (iso || '').replace('T', ' ').slice(0, 16);

/* ---------------------------------------------------------------- loading */
async function fetchJson(url) {
  const res = await fetch(url, {cache: 'no-store'});
  if (!res.ok) throw new Error(`HTTP ${res.status} ${url}`);
  return await res.json();
}

async function mapLimit(items, limit, fn) {
  const out = new Array(items.length);
  let cursor = 0;
  const workers = new Array(Math.min(limit, items.length)).fill(0).map(async () => {
    while (cursor < items.length) {
      const i = cursor++;
      out[i] = await fn(items[i], i);
    }
  });
  await Promise.all(workers);
  return out;
}

/** Read index.json + every manifest it lists. Throws when the directory is unreachable. */
async function loadDirectory(dir) {
  const index = await fetchJson(dir + 'index.json');
  const listed = (index.versions || []).filter((v) => v && v.version);
  if (!listed.length) throw new Error('index.json 里没有版本');

  const manifests = {};
  const errors = [];
  await mapLimit(listed, 6, async (item) => {
    try {
      manifests[item.version] = await fetchJson(dir + item.version + '/manifest.json');
    } catch (err) {
      manifests[item.version] = {...item, _missing: true};
      errors.push(`${item.version}: ${err.message}`);
    }
  });
  return {index, listed, manifests, errors};
}

/** No index.json? Probe v001..vNNN so a bare directory still works. */
async function probeDirectory(dir, ceiling = 200) {
  const listed = [];
  const manifests = {};
  let misses = 0;
  for (let i = 1; i <= ceiling && misses < 6; i += 1) {
    const version = 'v' + String(i).padStart(3, '0');
    try {
      const m = await fetchJson(dir + version + '/manifest.json');
      manifests[version] = m;
      listed.push({version, run_id: m.run_id, created_at: m.created_at,
                   perf_index: m.perf_index, cumulative: m.cumulative});
      misses = 0;
    } catch (err) {
      misses += 1;
    }
  }
  if (!listed.length) throw new Error('目录里没有找到任何 vNNN/manifest.json');
  return {index: {versions: listed, probed: true}, listed, manifests, errors: []};
}

async function load(dir, {announce = true} = {}) {
  try {
    let bundle;
    try {
      bundle = await loadDirectory(dir);
    } catch (err) {
      bundle = await probeDirectory(dir);
    }
    S.dir = dir;
    S.index = bundle.index;
    S.manifests = bundle.manifests;
    S.errors = bundle.errors;
    S.versions = bundle.listed
      .map((item) => normalize(item, bundle.manifests[item.version]))
      .sort((a, b) => a.version.localeCompare(b.version));
    S.mode = 'live';
    S.loadedAt = Date.now();
    S.selected = S.versions.length ? S.versions[S.versions.length - 1].version : null;
    render();
    if (announce) setStatus();
    return true;
  } catch (err) {
    S.errors = [String(err.message || err)];
    if (S.mode !== 'live') useSeed();
    setStatus(`读取 ${dir} 失败：${err.message || err}`);
    return false;
  }
}

function normalize(item, manifest) {
  const src = manifest || item;
  const cases = src.cases || item.cases || {};
  return {
    version: item.version,
    run_id: src.run_id || item.run_id,
    created_at: src.created_at || item.created_at,
    cycle: src.cycle == null ? item.cycle : src.cycle,
    perf_index: num(src.perf_index != null ? src.perf_index : item.perf_index),
    cumulative: num(src.cumulative != null ? src.cumulative : item.cumulative),
    candidate_sha: src.candidate_sha || item.candidate_sha || '',
    proposal_id: src.proposal_id || item.proposal_id || '',
    accuracy: src.accuracy || '',
    cv_max: num(src.cv_max),
    cases,
    missing: Boolean(src._missing),
  };
}

function useSeed() {
  // An empty array is truthy in JS, and collect_seed() deliberately emits
  // {"versions": []} when index.json is unreadable. Falling through on
  // truthiness would render an empty board; fall back on length instead.
  const indexed = (SEED.index && SEED.index.versions) || [];
  const listed = indexed.length ? indexed : Object.keys(SEED.manifests).map((v) => ({version: v}));
  S.mode = 'seed';
  S.index = SEED.index;
  S.manifests = SEED.manifests;
  S.versions = listed
    .map((item) => normalize(item, SEED.manifests[item.version]))
    .sort((a, b) => a.version.localeCompare(b.version));
  S.loadedAt = Date.now();
  S.selected = S.versions.length ? S.versions[S.versions.length - 1].version : null;
  render();
  setStatus();
}

/* ---------------------------------------------------------------- status */
function setStatus(message) {
  const dot = $('dot');
  const label = $('source');
  const stampEl = $('loaded');
  if (S.mode === 'live') {
    dot.className = 'dot live';
    label.textContent = 'live · 直接读目录';
  } else if (S.errors.length) {
    dot.className = 'dot err';
    label.textContent = 'seed · 目录不可读';
  } else {
    dot.className = 'dot seed';
    label.textContent = 'seed · 内嵌快照';
  }
  stampEl.textContent = S.loadedAt ? new Date(S.loadedAt).toLocaleTimeString('zh-CN', {hour12: false}) : '—';
  const banner = $('banner');
  if (S.mode === 'live') {
    banner.style.display = S.errors.length ? 'flex' : 'none';
    banner.className = 'banner';
    banner.innerHTML = S.errors.length
      ? `部分版本产物缺失：<code>${esc(S.errors.slice(0, 3).join(' · '))}</code>`
      : '';
  } else {
    banner.style.display = 'flex';
    banner.className = 'banner';
    banner.innerHTML = location.protocol === 'file:'
      ? `当前是 <code>file://</code>，浏览器禁止读本地目录，显示的是构建时内嵌的快照。
         想看实时目录：<code>python -m http.server -d benchmarks/results 8787</code>，
         再开 <code>http://localhost:8787/dashboard/live.html</code>。`
      : `目录读不到，已回退到内嵌快照。`;
  }
  if (message) {
    banner.style.display = 'flex';
    banner.className = 'banner err';
    banner.textContent = message;
  }
}

/* ---------------------------------------------------------------- render */
/* Contract: every panel below is a pure function of S.selected and the A/B
   selects.  Anything that changes one of them calls render(); never refresh a
   hand-picked subset of panels, because the one you forget is the bug. */
function render() {
  renderKpis();
  renderCurve();
  renderBars();
  renderTable();
  renderCompareOptions();
  renderCompare();
  inspectArtifacts();
}

function renderKpis() {
  const vs = S.versions;
  const last = vs[vs.length - 1];
  const prev = vs[vs.length - 2];
  if (!last) {
    $('kpis').innerHTML = '<div class="panel empty">目录里还没有版本产物。</div>';
    return;
  }
  const deltaCum = prev && prev.cumulative && last.cumulative ? last.cumulative / prev.cumulative : null;
  const cells = [
    {label: '版本数', value: String(vs.length), hint: `${vs[0].version} → ${last.version}`},
    {label: '累计加速', value: `×${fmt(last.cumulative, 3)}`, hint: 'accepted 几何链乘'},
    {label: `最新 ${last.version}`, value: `×${fmt(last.perf_index, 4)}`, hint: 'perf_index · 当轮 ABBA'},
    {label: '本版增益', value: deltaCum ? `×${fmt(deltaCum, 4)}` : '—', hint: prev ? `vs ${prev.version}` : '首个版本'},
    {label: '最近合入', value: stamp(last.created_at).slice(5), hint: last.run_id || ''},
    {label: '产物目录', value: S.mode === 'live' ? '已连通' : '内嵌', hint: S.dir},
  ];
  $('kpis').innerHTML = cells.map((c) => `
    <div class="k"><span>${esc(c.label)}</span><b>${esc(c.value)}</b><i>${esc(c.hint)}</i></div>
  `).join('');
}

function svgCurve(points, {width = 880, height = 260, title = '', ylabel = '', step = false, zero = false} = {}) {
  const padL = 58, padR = 18, padT = 26, padB = 34;
  const w = width - padL - padR, h = height - padT - padB;
  const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
  if (!points.length) return '<div class="empty">没有数据</div>';
  let x0 = Math.min(...xs), x1 = Math.max(...xs);
  if (x0 === x1) { x0 -= 0.5; x1 += 0.5; }
  let y0 = zero ? 0 : Math.min(...ys), y1 = Math.max(...ys);
  const span = (y1 - y0) || Math.max(Math.abs(y1) * 0.1, 0.1);
  if (!zero) { y0 -= span * 0.12; y1 += span * 0.12; }
  const sx = (x) => padL + (x - x0) / (x1 - x0) * w;
  const sy = (y) => padT + h - (y - y0) / (y1 - y0) * h;

  let g = '';
  for (let i = 0; i <= 4; i += 1) {
    const value = y0 + (y1 - y0) * i / 4;
    const y = sy(value);
    g += `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${padL + w}" y2="${y.toFixed(1)}" stroke="#233040"/>`;
    g += `<text x="${padL - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end">${value.toFixed(2)}</text>`;
  }
  const everyX = Math.max(1, Math.ceil(points.length / 12));
  points.forEach((p, i) => {
    if (i % everyX) return;
    g += `<text x="${sx(p.x).toFixed(1)}" y="${padT + h + 16}" text-anchor="middle">${esc(p.label)}</text>`;
  });

  let d = '';
  points.forEach((p, i) => {
    if (i === 0) d += `M${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
    else if (step) d += `L${sx(p.x).toFixed(1)},${sy(points[i - 1].y).toFixed(1)}L${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
    else d += `L${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
  });
  g += `<path d="${d}" fill="none" stroke="#38bdf8" stroke-width="2"/>`;
  points.forEach((p) => {
    g += `<circle cx="${sx(p.x).toFixed(1)}" cy="${sy(p.y).toFixed(1)}" r="4" fill="#0b1016" stroke="#38bdf8" stroke-width="2"><title>${esc(p.tip || p.label)}</title></circle>`;
  });
  return `<svg viewBox="0 0 ${width} ${height}" width="100%" height="${height}" role="img">
    ${title ? `<text x="${padL}" y="16" fill="#c8d6e5" style="font-size:12px;font-weight:600">${esc(title)}</text>` : ''}
    ${ylabel ? `<text transform="translate(14,${padT + h / 2}) rotate(-90)" text-anchor="middle">${esc(ylabel)}</text>` : ''}
    ${g}</svg>`;
}

function renderCurve() {
  const vs = S.versions;
  if (!vs.length) { $('curve').innerHTML = ''; return; }
  const cum = vs.map((v, i) => ({
    x: i + 1, y: v.cumulative == null ? 1 : v.cumulative, label: v.version,
    tip: `${v.version} 累计 ×${fmt(v.cumulative, 4)}`,
  }));
  const perf = vs.map((v, i) => ({
    x: i + 1, y: num(v.perf_index), label: v.version,
    tip: `${v.version} perf_index ${fmt(v.perf_index, 4)}`,
  })).filter((p) => p.y != null);
  $('curve').innerHTML = `
    <div class="panel">${svgCurve(cum, {title: '累计加速（几何链乘）', ylabel: '×', step: true, height: 250})}</div>
    <div class="panel">${svgCurve(perf, {title: '每个版本的 perf_index（当轮同基线）', ylabel: 'perf_index', height: 250})}</div>`;
}

function caseScale(versions) {
  /* Each case gets its own full-scale so a 2% B1 move is as visible as a 12% B8 move.
     Use the 75th percentile, not the max: a first-version outlier must not flatten the column. */
  const scales = {};
  CASES.forEach((c) => {
    const devs = versions
      .map((v) => num(((v.cases || {})[c.key] || {}).ratio))
      .filter((r) => r != null)
      .map((r) => Math.abs(r - 1))
      .sort((a, b) => a - b);
    const p75 = devs.length ? devs[Math.min(devs.length - 1, Math.floor(devs.length * 0.75))] : 0;
    scales[c.key] = Math.min(Math.max(p75 * 1.3, 0.02), 0.15);
  });
  return scales;
}

function renderBars() {
  const all = S.versions.slice().reverse();
  const vs = all.slice(0, 40);
  if (!vs.length) { $('bars').innerHTML = ''; return; }
  const SCALE = caseScale(S.versions);
  const rows = vs.map((v) => {
    const cells = CASES.map((c) => {
      const block = (v.cases || {})[c.key] || {};
      const ratio = num(block.ratio);
      const cand = num(block.candidate);
      const widthPct = ratio == null ? 0 : Math.max(Math.min(Math.abs(ratio - 1) / SCALE[c.key], 1) * 50, 1.5);
      const color = ratio == null ? '#334155' : ratio >= 1 ? 'var(--green)' : 'var(--red)';
      const left = ratio == null ? 50 : ratio >= 1 ? 50 : 50 - widthPct;
      return `<td class="num" title="${esc(c.label)} ${fmt(block.baseline, c.digits)} → ${fmt(cand, c.digits)} ${c.unit}">
        <div style="position:relative;height:9px;background:#0d1620;border-radius:4px;overflow:hidden">
          <div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:#2a3a4b"></div>
          <div style="position:absolute;left:${left}%;width:${widthPct}%;top:0;bottom:0;background:${color};opacity:.85"></div>
        </div>
        <span class="mono" style="font-size:11px">${fmt(cand, c.digits)} <span class="${cls(ratio)}">${badge(ratio)}</span></span>
      </td>`;
    }).join('');
    return `<tr data-v="${esc(v.version)}"><td class="tag">${esc(v.version)}</td>
      <td class="mono muted">${esc(stamp(v.created_at).slice(5))}</td>${cells}
      <td class="num">${v.perf_index == null ? '—' : `<b class="${cls(v.perf_index)}">${fmt(v.perf_index, 4)}</b>`}</td>
      <td class="num muted">${fmt(v.cumulative, 3)}</td></tr>`;
  }).join('');
  $('bars').innerHTML = `
    <div class="panel">
      <div class="scroll" style="border:0;max-height:420px">
        <table><thead><tr><th>版本</th><th>时间</th>
        ${CASES.map((c) => `<th class="num">${esc(c.label)}<span class="muted"> (${c.unit}, ${c.better === 'low' ? '越低越好' : '越高越好'}; 满格 ±${(SCALE[c.key] * 100).toFixed(1)}%)</span></th>`).join('')}
        <th class="num">perf_index</th><th class="num">累计</th></tr></thead>
        <tbody>${rows}</tbody></table>
      </div>
      <p class="note">条形从 1.00 出发：向右是变快，向左是变慢。每列独立刻度（见表头的「满格」值），
        所以同一列内可比、跨列不可比。ratio 已按方向归一（>1 一律更快，prefill 亦然）。
        悬停看 baseline→candidate 绝对值；最小 1.5% 保证噪声级变化也看得见，
        超过满格的早期大改动会被截断（准确倍数看 badge）。</p>
    </div>`;
}

function renderTable() {
  const vs = S.versions.slice().reverse();
  if (!vs.length) { $('versions').innerHTML = ''; return; }
  const rows = vs.map((v) => {
    const sel = v.version === S.selected ? ' sel' : '';
    return `<tr class="${sel}" data-v="${esc(v.version)}">
      <td class="tag">${esc(v.version)}</td>
      <td class="mono">${esc(v.run_id || '')}</td>
      <td class="mono muted">${esc(stamp(v.created_at))}</td>
      <td class="num muted">${v.cycle == null ? '—' : '#' + v.cycle}</td>
      <td class="mono">${esc((v.candidate_sha || '').slice(0, 8) || '—')}</td>
      <td class="num ${cls(v.perf_index)}">${v.perf_index == null ? '—' : fmt(v.perf_index, 4)}</td>
      <td class="num">${fmt(v.cumulative, 3)}</td>
      <td class="num muted">${v.cv_max == null ? '—' : fmt(v.cv_max, 2) + '%'}</td>
      <td class="num muted">${esc(v.accuracy || '—')}</td>
      <td class="muted" style="max-width:280px;overflow:hidden;text-overflow:ellipsis">${esc(v.proposal_id || '')}</td>
    </tr>`;
  }).join('');
  $('versions').innerHTML = `
    <div class="scroll"><table><thead><tr>
      <th>版本</th><th>run_id</th><th>时间</th><th class="num">cycle</th><th>commit</th>
      <th class="num">perf_index</th><th class="num">累计</th><th class="num">CV</th><th class="num">精度</th><th>提案</th>
    </tr></thead><tbody>${rows}</tbody></table></div>
    <p class="note">点一行选中它，下面的对比面板与产物清单会跟着变。</p>`;
  document.querySelectorAll('#versions tbody tr').forEach((tr) => {
    tr.addEventListener('click', () => {
      S.selected = tr.dataset.v;
      /* The note above promises both panels follow the click, so 对比 (B, the
         version being inspected) becomes the clicked row and 基准 (A, its
         reference) the version just before it; the oldest row has no
         predecessor, so it compares against the next one. */
      const idx = S.versions.findIndex((v) => v.version === S.selected);
      if (idx > 0) $('selA').value = S.versions[idx - 1].version;
      else if (idx === 0) $('selA').value = S.versions[Math.min(1, S.versions.length - 1)].version;
      $('selB').value = S.selected;
      render();
    });
  });
}

function renderCompareOptions() {
  const opts = S.versions.map((v) => `<option value="${esc(v.version)}">${esc(v.version)} · ${esc(v.proposal_id || v.run_id || '')}</option>`).join('');
  const a = $('selA'), b = $('selB');
  /* Preserve the pair the user (or a row click) chose; only seed it the first
     time and re-seed a value that no longer exists.  Unconditionally rewriting
     them here is what used to snap A/B back to "previous vs latest" on every
     render, including on each poll. */
  const keepA = getVersion(a.value) ? a.value : null;
  const keepB = getVersion(b.value) ? b.value : null;
  a.innerHTML = opts; b.innerHTML = opts;
  const vs = S.versions;
  if (vs.length) {
    a.value = keepA || (vs.length >= 2 ? vs[vs.length - 2].version : vs[0].version);
    b.value = keepB || vs[vs.length - 1].version;
  }
}

function getVersion(name) { return S.versions.find((v) => v.version === name) || null; }

function renderCompare() {
  const A = getVersion($('selA').value);
  const B = getVersion($('selB').value);
  if (!A || !B) { $('compare').innerHTML = ''; return; }
  const rows = CASES.map((c) => {
    const a = (A.cases || {})[c.key] || {};
    const b = (B.cases || {})[c.key] || {};
    const av = num(a.candidate), bv = num(b.candidate);
    const change = av && bv ? (c.better === 'low' ? av / bv : bv / av) : null;
    return `<tr><td>${esc(c.label)}</td>
      <td class="num mono">${fmt(av, c.digits)} ${c.unit}</td>
      <td class="num mono">${fmt(bv, c.digits)} ${c.unit}</td>
      <td class="num"><b class="${cls(change)}">${change == null ? '—' : pct(change)}</b></td>
      <td class="num muted">${fmt(b.ratio, 3)}</td></tr>`;
  }).join('');
  $('compare').innerHTML = `
    <div class="panel">
      <table><thead><tr><th>case</th><th class="num">${esc(A.version)} 绝对</th>
        <th class="num">${esc(B.version)} 绝对</th><th class="num">${esc(A.version)} → ${esc(B.version)}</th>
        <th class="num">${esc(B.version)} 同轮 ratio</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="note">跨版本绝对值是两次不同门禁跑出来的，噪声约 ±2%（详见 A/A 基线）；
        同轮 ratio（最后一列，>1 即更快）才是当轮可信增益。</p>
    </div>`;
}

/* ---------------------------------------------------------------- artifacts */
async function inspectArtifacts() {
  const version = S.selected;
  const box = $('artifacts');
  if (!version) { box.innerHTML = '<div class="empty">先选一个版本</div>'; return; }
  const manifest = S.manifests[version] || {};
  const files = manifest.files || ['manifest.json', 'ledger.jsonl', 'metrics.csv', 'trend.json', 'dashboard.html', 'README.md'];
  box.innerHTML = '<div class="empty">读取中…</div>';
  if (S.mode !== 'live') {
    box.innerHTML = `<div class="empty">${esc(version)} 的产物清单需要实时目录（当前是内嵌快照）。
      用 <code>python -m http.server</code> 打开即可逐文件校验。</div>`;
    return;
  }
  const cards = await mapLimit(files, 6, async (name) => {
    const url = S.dir + version + '/' + name;
    try {
      const res = await fetch(url, {method: 'HEAD', cache: 'no-store'});
      const size = Number(res.headers.get('content-length'));
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const kb = size ? size / 1024 : 0;
      const human = !kb ? 'empty' : kb < 10 ? kb.toFixed(1) + ' KB' : Math.round(kb) + ' KB';
      return `<a class="file ok" href="${esc(url)}" target="_blank"><span>${esc(name)}</span><b>${human}</b></a>`;
    } catch (err) {
      return `<div class="file miss"><span>${esc(name)}</span><b>missing</b></div>`;
    }
  });
  box.innerHTML = `<div class="files">${cards.join('')}</div>
    <p class="note">这些就是 ${esc(version)} 目录里实际存在的 artifact，点文件名直接打开原件。</p>`;
}

/* ---------------------------------------------------------------- wiring */
$('reload').addEventListener('click', () => load($('dir').value.trim() || '../versions/', {}));
$('dir').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('reload').click(); });
$('inspect').addEventListener('click', inspectArtifacts);
$('selA').addEventListener('change', renderCompare);
$('selB').addEventListener('change', renderCompare);
$('mode-toggle').addEventListener('click', () => {
  if (S.mode === 'live') { useSeed(); } else { load($('dir').value.trim() || '../versions/', {}); }
});

(async function boot() {
  if (location.protocol === 'file:') {
    /* Browsers refuse fetch() on local files; go straight to the embedded seed. */
    useSeed();
    S.errors = [];
    setStatus();
    return;
  }
  useSeed();
  await load('../versions/', {announce: true});
  setInterval(async () => {
    try {
      const res = await fetch('../versions/index.json', {cache: 'no-store'});
      if (!res.ok) return;
      const index = await res.json();
      const before = JSON.stringify((S.index && S.index.versions || []).map((v) => v.version));
      const after = JSON.stringify((index.versions || []).map((v) => v.version));
      if (before !== after) await load('../versions/', {announce: true});
      else if (S.mode === 'live') $('loaded').textContent = new Date().toLocaleTimeString('zh-CN', {hour12: false});
    } catch (err) { /* keep the last good view */ }
  }, REFRESH_MS);
})();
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
    <div class="brand"><b>mini-vllm</b><span>版本性能流 · 运行时读取 artifact</span></div>
    <div class="spacer"></div>
    <span class="pill"><span id="dot" class="dot seed"></span><b id="source">seed</b></span>
    <span class="pill">读取于 <b id="loaded">—</b></span>
    <span class="pill">build @@built_at@@</span>
    <button id="mode-toggle" title="在内嵌快照与实时目录之间切换">切换数据源</button>
  </header>

  <div class="sel-row">
    <label>产物目录</label>
    <input id="dir" value="../versions/" spellcheck="false"/>
    <button id="reload">重新加载</button>
    <button id="inspect">检查选中版本的产物</button>
  </div>

  <div id="banner" class="banner" style="display:none"></div>

  <div id="kpis" class="grid kpi"></div>

  <h2>版本曲线 <span class="hint">累计加速与每版 perf_index，坐标来自目录里的 manifest</span></h2>
  <div id="curve" class="grid two"></div>

  <h2>逐版本性能变化 <span class="hint">三个 case 各自相对当轮 baseline</span></h2>
  <div id="bars"></div>

  <h2>产物清单 <span class="hint">选中版本目录里的真实文件</span></h2>
  <div id="artifacts" class="panel"><div class="empty">先选一个版本</div></div>

  <h2>版本对比 <span class="hint">跨版本绝对速度 vs 同轮比值</span></h2>
  <div class="sel-row">
    <label>基准</label><select id="selA"></select>
    <label>对比</label><select id="selB"></select>
  </div>
  <div id="compare"></div>

  <h2>全部版本 <span class="hint">点一行选中</span></h2>
  <div id="versions"></div>

  <p class="note">
    本页不含任何写死的性能数字：打开时 fetch <code>index.json</code> 与每个 <code>vNNN/manifest.json</code>，
    再按需 HEAD 校验目录里的文件。http 下每 @@refresh_s@@ 秒轮询一次 index，出现新版本自动重绘；
    <code>file://</code> 下回退到构建时内嵌的快照（浏览器不允许读本地目录）。
    数据口径见 <a href="../DASHBOARD.md">benchmarks/DASHBOARD.md</a>。
  </p>
</div>
<script id="seed" type="application/json">@@seed@@</script>
<script>@@js@@</script>
</body>
</html>
"""


def build_html(seed: dict) -> str:
    seed_json = json.dumps(seed, ensure_ascii=False).replace("</", "<\\/")
    js = _JS.replace("__REFRESH_MS__", str(REFRESH_MS))
    html = _PAGE
    for key, value in (
        ("@@title@@", PAGE_TITLE),
        ("@@css@@", _CSS),
        ("@@js@@", js),
        ("@@seed@@", seed_json),
        ("@@built_at@@", seed.get("built_at", "")),
        ("@@refresh_s@@", str(REFRESH_MS // 1000)),
    ):
        html = html.replace(key, value)
    return html


def write(out_dir: Path = DASHBOARD, versions_dir: Path = VERSIONS) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    seed = collect_seed(versions_dir)
    target = out_dir / "live.html"
    target.write_text(build_html(seed))
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="build the runtime-loading version dashboard")
    parser.add_argument("--out-dir", default=str(DASHBOARD))
    parser.add_argument("--versions-dir", default=str(VERSIONS))
    args = parser.parse_args()
    target = write(Path(args.out_dir), Path(args.versions_dir))
    seed = collect_seed(Path(args.versions_dir))
    count = len(seed["manifests"])
    size = target.stat().st_size / 1024
    print(f"live dashboard: {target}  ({count} versions, {size:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
