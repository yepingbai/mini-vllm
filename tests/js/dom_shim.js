/* Headless DOM shim for dashboard/live.html -- no browser, no jsdom.
 *
 *   node tests/js/dom_shim.js benchmarks/results/dashboard/live.html v003
 *
 * Runs the page's inline <script> in a node vm with the page's own DOM
 * contract stubbed out (the handful of ids the loader touches), materialises
 * the #versions table rows from the freshly assigned innerHTML, then dispatches
 * a real click on the requested row and prints one JSON object:
 *
 *   {"rows": [...], "panel_before": "...", "panel_after": "...",
 *    "selA": "v002", "selB": "v003", "errors": []}
 *
 * It deliberately boots on protocol 'file:', so the embedded seed is used and
 * `fetch` is never called; that keeps it hermetic (no http server, no local
 * file fetch).  Exit status is 0 unless the page throws or the row is missing.
 */
const fs = require('fs');
const vm = require('vm');

const page = process.argv[2];
const want = process.argv[3] || 'v003';
const html = fs.readFileSync(page, 'utf8');

const seed = html.match(/<script id="seed" type="application\/json">([\s\S]*?)<\/script>/);
if (!seed) { console.error('no seed block'); process.exit(2); }
const blocks = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
if (!blocks.length) { console.error('no inline script'); process.exit(2); }
const js = blocks[blocks.length - 1][1];

const ids = ['dot', 'source', 'loaded', 'banner', 'reload', 'dir', 'inspect',
             'selA', 'selB', 'mode-toggle', 'kpis', 'curve', 'bars', 'artifacts',
             'versions', 'compare', 'seed'];
const els = {};
let rows = [];

function element(id) {
  return {
    id,
    textContent: id === 'seed' ? seed[1] : '',
    className: '', value: '', style: {}, dataset: {}, handlers: {},
    set innerHTML(markup) {
      this.markup = String(markup);
      if (id !== 'versions') return;
      /* The table body is rebuilt from a template string; a real DOM turns it
         into <tr data-v> nodes, so do the same here. */
      rows = [...this.markup.matchAll(/<tr class="[^"]*" data-v="([^"]+)">/g)].map((m) => ({
        dataset: { v: m[1] },
        handlers: {},
        addEventListener(type, fn) { this.handlers[type] = fn; },
      }));
    },
    get innerHTML() { return this.markup || ''; },
    addEventListener(type, fn) { this.handlers[type] = fn; },
    appendChild() {},
    querySelectorAll() { return []; },
  };
}
ids.forEach((id) => { els[id] = element(id); });

const errors = [];
const sandbox = {
  console,
  document: {
    getElementById: (id) => els[id] || null,
    querySelectorAll: (sel) => (sel === '#versions tbody tr' ? rows : []),
    addEventListener() {},
  },
  location: { protocol: 'file:' },
  setInterval: () => 1,
  fetch: async () => { throw new TypeError('fetch must not run on file://'); },
  Date, JSON, Math, Number, String, Array, Object, RegExp,
  isNaN, parseFloat, parseInt,
};
sandbox.window = sandbox;
vm.createContext(sandbox);
try {
  vm.runInContext(js, sandbox, {timeout: 5000});
} catch (err) {
  errors.push(err.stack || String(err));
}

setTimeout(() => {
  const before = els.artifacts.innerHTML.replace(/\s+/g, ' ').trim();
  const row = rows.find((r) => r.dataset.v === want);
  if (!row) {
    errors.push(`no row for ${want}; rows=${rows.map((r) => r.dataset.v).join(',')}`);
  } else if (!row.handlers.click) {
    errors.push(`row ${want} has no click handler`);
  } else {
    try { row.handlers.click(); } catch (err) { errors.push(err.stack || String(err)); }
  }
  const after = els.artifacts.innerHTML.replace(/\s+/g, ' ').trim();
  console.log(JSON.stringify({
    rows: rows.map((r) => r.dataset.v),
    clicked: want,
    panel_before: before,
    panel_after: after,
    selA: els.selA.value,
    selB: els.selB.value,
    errors,
  }));
  process.exit(errors.length ? 1 : 0);
}, 200);
