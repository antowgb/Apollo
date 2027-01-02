/* Apollo's interface. Python pushes the data (apollo.update), clicks go back as messages. */
const $ = (id) => document.getElementById(id);
const ACCENT = { em: '#70E6BD', blue: '#4CA6FF', red: '#FF4242', coral: '#F08A62', stone: '#D4D4CA', mint: '#7FD4B8', lav: '#B9A7FF', gold: '#E6B47B' };
const D = {};

function send(act, arg = '') {
  window.webkit.messageHandlers.apollo.postMessage(JSON.stringify({ act, arg: String(arg) }));
}

/* h('button.row', {act:'app', arg:id}, children…) — text always goes through textContent. */
function h(spec, attrs, ...children) {
  const [tag, ...classes] = spec.split('.');
  const el = document.createElement(tag || 'div');
  if (classes.length) el.className = classes.join(' ');
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'act' || k === 'arg' || k === 'sel') el.dataset[k] = v;
    else if (k === 'style') el.style.cssText = v;
    else el[k] = v;
  }
  for (const c of children.flat()) if (c !== null && c !== false && c !== undefined) el.append(c);
  return el;
}
/* Rebuilds a block only if its content changed: no flicker, hover kept. */
const seen = {};
function fill(id, key, build) {
  const sig = JSON.stringify(key);
  if (seen[id] === sig) return;
  seen[id] = sig;
  $(id).replaceChildren(...[build()].flat(Infinity).filter(Boolean));
}
const empty = (text) => h('div.empty', null, text);
const appIcon = (a, cls) => h('button.app' + (cls || ''), { act: 'app', arg: a.id, title: a.name },
  a.icon ? h('img', { src: a.icon, alt: '' }) : h('span.letter', null, a.name[0]));

function repoState(r) {
  if (r.state === 'diverged' || r.state === 'missing' || r.ship_ok === false) return 'BLOCKED';
  if (r.dirty) return `${r.dirty} TO COMMIT`;
  if (r.ahead) return `${r.ahead} TO PUSH`;
  if (r.behind) return `${r.behind} TO PULL`;
  return 'CLEAN';
}

/* All projects, those needing attention first: the name opens the folder, the state acts. */
function renderProjects() {
  const g = D.git; if (!g) return;
  const failed = (D.state && D.state.failed) || [];
  const broken = (r) => failed.find((f) => f.id === r.id);
  const attention = [...g.attention, ...g.clean.filter(broken)];
  const clean = g.clean.filter((r) => !broken(r));
  const prs = (D.remote && D.remote.prs) || {};
  // One heading per category; within each, what is waiting stays on top (the sort is stable).
  const sorted = [...attention, ...clean].sort((a, b) => a.rank - b.rank);
  fill('projects', [g.repos, failed, prs], () => sorted.flatMap((r, i) => {
    const fail = broken(r), ship = r.dirty || r.ahead, open = prs[r.id];
    // What is waiting on GitHub: commits to pull, open pull requests.
    const incoming = [
      r.behind ? h('button.mono.tag.pull', { act: 'project.pull', arg: r.id, title: `Pull ${r.behind} commit${r.behind > 1 ? 's' : ''}` }, `↓ ${r.behind}`) : null,
      open ? h('button.mono.tag.pr', { act: 'web.url', arg: open[0].url, title: open.map((p) => `#${p.number} ${p.title}`).join('\n') }, `PR ${open.length}`) : null];
    const state = fail ? h('button.mono.tag.bad', { act: 'web.url', arg: fail.url, title: fail.workflow }, '✕ BUILD')
      : ship ? h('button.mono.tag.go', { act: 'project.ship', arg: r.id, title: 'Review and push' }, `${ship} ↑`)
        : repoState(r) === 'BLOCKED' ? h('span.mono.tag.warn', null, 'BLOCKED') : null;
    const row = h('div.proj' + (fail || state || r.behind || open ? '.busy' : ''), null,
      h('button.open', { act: 'project.files', arg: r.id, title: `${r.name} · ${r.branch} · open the folder` }, r.name), incoming, state);
    return i && sorted[i - 1].category === r.category ? [row] : [h('div.mono.cat', null, (r.category || '').toUpperCase()), row];
  }));
  $('dot').dataset.state = g.summary.status;
}

function renderApps() {
  const a = D.apps; if (!a) return;
  fill('favorites', a.favorites.map((x) => x.id), () => a.favorites.map((x) => appIcon(x)));
  // With the GNOME extension: one entry per window, and a click returns to it without opening another.
  const w = D.windows && D.windows.windows;
  const list = w || a.running;
  if (!list) return;
  fill('running', list.map((x) => [x.id, x.title]), () => list.length
    ? [h('span.mono.muted', null, 'OPEN'), ...list.slice(0, 10).map((x) => {
      if (!w) return appIcon(x, '.live');
      const app = [...a.running, ...a.favorites].find((y) => y.id === x.app);
      const el = appIcon({ id: x.id, name: x.title || x.name, icon: app && app.icon }, '.live');
      el.dataset.act = 'window';
      return el;
    })] : []);
}

function renderState() {
  const s = D.state; if (!s) return;
  $('date').textContent = s.date;
  fill('agents', s.agents, () => s.agents.length ? s.agents.map((a) => h('button.row.' + a.state, { act: a.app === 'ANTIGRAVITY' ? 'app' : 'claude.open', arg: a.app === 'ANTIGRAVITY' ? 'antigravity.desktop' : a.id, title: `${a.title} · ${a.project} · ${a.label}` },
    h('i.dot'), h('span.mono.muted.w', null, a.app === 'ANTIGRAVITY' ? 'ANTI' : a.app), h('b', null, a.title), h('span.mono', null, a.ago))) : empty('No session in the last 12 h'));
}

function renderQuota() {
  const q = D.state && D.state.quota;
  if (!q || !$('gauges').children.length) return;
  let g = $('quota');
  if (!g) {
    g = h('button.gauge', { id: 'quota', act: 'app', arg: 'antigravity.desktop' }, h('div.ring', null, h('b'), h('small')), h('span.mono', null, 'ANTI QUOTA'));
    $('gauges').append(g);
  }
  const low = q.models[0];
  const reset = low && low.reset * 1000 > Date.now() ? new Date(low.reset * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '';
  g.firstChild.style.setProperty('--p', low ? low.left : 0);
  g.querySelector('b').textContent = low ? low.left + '%' : '—';
  g.querySelector('small').textContent = low ? reset : 'open it';
  g.title = low ? 'Remaining quota\n' + q.models.map((m) => `${m.name}: ${m.left}%`).join('\n') : 'Open Antigravity to read your quota';
}

/* My apps, in small: three figures, a curve, one line per app. What Apple does not give has no column. */
function renderStats() {
  const s = D.stats; if (!s) return;
  $('stats-panel').hidden = !s.apps.length;
  // The short name: "Nova" rather than "Running Coach - Nova".
  const short = (name) => name.split(/: | - /).sort((a, b) => a.split(' ').length - b.split(' ').length || a.length - b.length)[0];
  const num = (n, digits = 1) => n.toLocaleString('en-US', { maximumFractionDigits: digits, notation: n >= 10000 ? 'compact' : 'standard' });
  fill('stats', [s.apps, s.sales], () => {
    const v = s.sales;
    const funnel = s.apps.some((a) => a.impressions !== undefined);
    const rated = s.apps.filter((a) => a.rating);
    const reviews = rated.reduce((n, a) => n + a.reviews, 0);
    const trend = v && v.before ? Math.round((v.week - v.before) * 100 / v.before) : null;
    const kpi = (value, label, cls) => h('div.kpi', null, h('b' + (cls || ''), null, value), h('span.mono', null, label));
    // Columns of a line: [title, value], depending on what is available.
    const date = (iso) => new Date(iso + 'T12:00').toLocaleDateString('en-US', { day: 'numeric', month: 'short' });
    const cols = funnel ? [['IMPR.', (a) => a.impressions !== undefined && num(a.impressions)], ['INSTALLS', (a) => a.installs !== undefined && num(a.installs)],
      ['CONV.', (a) => a.conversion !== undefined && `${num(a.conversion)}%`]]
      : [v ? ['INSTALLS', (a) => num(a.downloads || 0)] : null, rated.length ? ['RATING', (a) => a.rating && `${num(a.rating)} ★`] : null].filter(Boolean);
    const style = `grid-template-columns: 7px 1fr ${cols.map(() => '46px').join(' ')}`;
    const rank = (a) => ({ ok: 0, wait: 1, bad: 2 }[a.kind] ?? 3);
    const apps = [...s.apps].sort((a, b) => rank(a) - rank(b) || (b.impressions || b.downloads || 0) - (a.impressions || a.downloads || 0));
    const top = v ? Math.max(1, ...v.daily) : 1;
    return [
      h('div.period.mono', null, `${v ? `${date(v.from)} TO ${date(v.to)} · ` : ''}ALL MY APPS`.toUpperCase()),
      h('div.kpis', null,
        v ? kpi(num(v.week), 'DOWNLOADS') : null,
        v ? v.money.slice(0, 1).map((m) => kpi(m.amount.toLocaleString('en-US', { style: 'currency', currency: m.currency || 'USD', maximumFractionDigits: 0 }), 'REVENUE', '.gold')) : null,
        reviews ? kpi(`${num(rated.reduce((n, a) => n + a.rating * a.reviews, 0) / reviews)} ★`, `${reviews} REVIEW${reviews > 1 ? 'S' : ''}`, '.gold') : null),
      v ? h('div.mono.caption', null, `PER DAY OVER ${v.daily.length} DAYS` + (trend === null ? '' : ` · ${trend >= 0 ? '+' : ''}${trend}% IN 7 D`)) : null,
      v ? h('div.spark', null, v.daily.map((n, i) => h('i' + (i >= v.daily.length - 7 ? '.now' : ''), { style: `height:${Math.max(6, n * 100 / top)}%`, title: v.days && v.days[i] ? `${date(v.days[i])}: ${n}` : `${n}` }))) : null,
      h('div.table', null,
        cols.length ? h('div.tr.th.mono', { style }, h('span'), h('span', null, 'APP'), cols.map(([t]) => h('span', null, t))) : null,
        apps.map((a) => h('button.tr.' + (a.kind || 'none'), { act: 'web.url', arg: a.url, style, title: [a.name, a.state, a.review].filter(Boolean).join('\n') },
          h('i.dot'), h('b', null, short(a.name)), cols.map(([, value]) => h('span', null, value(a) || '–'))))),
    ];
  });
}

/* Local projects: a click starts one, or opens the one already running (green dot). */
function renderLocal() {
  const list = D.local; if (!list) return;
  fill('local', list, () => h('div.chips-grid', null, list.map((p) => h('button.local' + (p.running ? '.on' : ''),
    { act: 'local', arg: p.name, title: p.running ? `${p.name} is running · open` : `Start ${p.name}` }, h('i.dot'), h('b', null, p.name)))));
}

function renderSys() {
  const s = D.sys; if (!s) return;
  const gauges = [['CPU', s.cpu, s.temp.label], ['RAM', s.ram.pct, `${s.ram.used_gb} GB`], ['BATTERY', s.battery.pct, s.battery.eta]];
  if (!$('gauges').children.length) {
    $('gauges').append(...gauges.map(([name]) => h('button.gauge', { act: 'system', arg: 'monitor' },
      h('div.ring', null, h('b'), h('small')), h('span.mono', null, name))));
  }
  gauges.forEach(([, v, sub], i) => {
    const g = $('gauges').children[i];
    g.querySelector('b').textContent = v + '%';
    g.querySelector('small').textContent = sub;
  });
}

const render = {
  git: renderProjects, remote: renderProjects, apps: renderApps, state: () => { renderState(); renderQuota(); renderProjects(); }, stats: renderStats,
  sys: () => { renderSys(); renderQuota(); },
  local: renderLocal,
  disk: () => { $('disk').textContent = `${D.disk.free_gb} GB free`; },
  windows: renderApps,
  dock: renderDock,
  results: () => showResults(D.results),
  voice: () => Voice.show(D.voice), wake: () => Voice.wake(D.wake), history: () => Voice.history(D.history), sent: () => Voice.sent(D.sent),
  name: () => tick(),
  toast: () => toast(D.toast.text, D.toast.ok),
};
window.apollo = {
  summon() { $('q').focus(); document.body.classList.add('summoned'); },
  update(key, value) { if (value === null && key !== 'windows') return; D[key] = value; (render[key] || (() => {}))(); },
};

let toastTimer;
function toast(text, ok = true) {
  const t = $('toast');
  t.textContent = text; t.className = 'show' + (ok ? '' : ' bad');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = ''; }, 2600);
}

/* Search */
let results = [], cursor = 0, shownFor = '', entered = null;  // entered: Enter waiting for its results
function showResults(r) {
  if (r.q !== $('q').value) return;
  results = r.items; shownFor = r.q; cursor = 0; paintResults();
  if (entered === r.q && results.length) { entered = null; $('results').children[0].click(); }
}
function paintResults() {
  $('results').replaceChildren(...results.map((r, i) => h('button.result' + (i === cursor ? '.on' : ''), { act: r.act, arg: r.arg },
    h('span.mono.muted.w', null, r.kind), h('b', null, r.label))));
}
function closeSearch() {
  entered = null; shownFor = '';
  $('q').value = ''; results = []; paintResults(); $('q').blur();
  if (document.body.classList.contains('summoned')) { document.body.classList.remove('summoned'); send('dismiss'); }
}
$('q').addEventListener('input', () => { if ($('q').value) send('search', $('q').value); else { results = []; paintResults(); } });
addEventListener('keydown', (e) => {
  if (e.target !== $('q') && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
  if (e.key === 'Escape') return closeSearch();
  if (document.activeElement !== $('q')) { if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && e.key !== ' ') $('q').focus(); return; }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    cursor = (cursor + (e.key === 'ArrowDown' ? 1 : -1) + results.length) % (results.length || 1); paintResults();
  } else if (e.key === 'Enter' && $('q').value) {
    if (shownFor !== $('q').value) entered = $('q').value;
    else if (results[cursor]) $('results').children[cursor].click();
  }
});

/* All clicks go through here. */
addEventListener('click', (e) => {
  const el = e.target.closest('button'); if (!el) return;
  if (e.detail) el.blur();  // mouse click: the keyboard keeps its selection
  if (el.id === 'edit') { editing = !editing; renderDock(); return; }
  if (el.dataset.dock) { send('dock.edit', el.dataset.dock); return; }
  if (!el.dataset.act) return;
  send(el.dataset.act, el.dataset.arg);
  if (el.classList.contains('result')) closeSearch();
});

/* Bottom bar: its content comes from the settings and is edited in place. */
let editing = false;
function renderDock() {
  const d = D.dock; if (!d) return;
  const items = editing ? [...d.items, ...d.hidden] : d.items;
  const orb = (x, on) => {
    const main = h('button.orb' + (on ? '' : '.off'), { title: x.name }, h('span', null, x.icon), h('small', null, x.name));
    if (editing) main.dataset.dock = `toggle ${x.id}`;
    else { main.dataset.act = 'dock'; main.dataset.arg = x.id; }
    if (!editing) return main;
    const tool = (label, op, title) => h('button.tool', { title, textContent: label, onclick: (e) => { e.stopPropagation(); send('dock.edit', `${op} ${x.id}`); } });
    return h('div.slot', null, main, h('div.tools', null, on ? [tool('‹', 'left', 'Move left'), tool('›', 'right', 'Move right')] : [], x.custom ? tool('×', 'remove', 'Remove') : []));
  };
  const add = editing ? h('form.add', { onsubmit: (e) => {
    e.preventDefault();
    const [name, target] = [...e.target.querySelectorAll('input')].map((i) => i.value.trim());
    if (name && target) send('dock.add', JSON.stringify({ name, target }));
  } }, h('input', { placeholder: 'Name' }), h('input', { placeholder: 'Address or app name' }), h('button.mini', { type: 'submit', textContent: 'ADD' })) : null;
  $('dock').replaceChildren(...items.map((x, i) => orb(x, i < d.items.length)),
    h('button.orb.edit', { id: 'edit' }, h('span', null, editing ? '✓' : '＋'), h('small', null, editing ? 'DONE' : 'EDIT')),
    ...(add ? [add] : []));
}

function tick() {
  const now = new Date();
  $('clock').textContent = now.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  const hour = now.getHours();
  const hello = hour < 5 ? 'GOOD NIGHT' : hour < 12 ? 'GOOD MORNING' : hour < 18 ? 'GOOD AFTERNOON' : 'GOOD EVENING';
  $('greeting').textContent = D.name ? `${hello}, ${D.name.toUpperCase()}` : hello;
}
tick(); setInterval(tick, 1000);
