"""APOLLO_SELFTEST=chemin.png : clique sur chaque élément, note le résultat, capture l'écran."""
import json
import os

from gi.repository import GLib

SCRIPT = """
(async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const sent = [];
  const real = window.webkit.messageHandlers.apollo;
  const orig = window.send;
  window.send = (act, arg = '') => sent.push({ act, arg: String(arg) });
  const report = { gl: Space.gl, clicks: 0, dead: [], messages: [] };
  const press = async (b) => { const n = sent.length; b.click(); await wait(10); report.clicks++; return sent.length > n; };
  report.projects = document.querySelectorAll('#projects .proj').length;
  report.apps = document.querySelectorAll('#stats button.tr').length;
  for (const b of [...document.querySelectorAll('#favorites button, #running button, [data-act=session], #projects button, #stats button, #local button, #agents button, #gauges button, #dock button[data-act]')])
    if (!(await press(b))) report.dead.push(b.title || b.textContent);
  window.send = orig;
  report.messages = sent;
  const q = document.getElementById('q'); q.value = 'obs'; q.dispatchEvent(new Event('input')); await wait(600);
  report.search = [...document.querySelectorAll('.result')].map((r) => r.textContent);
  q.value = ''; q.dispatchEvent(new Event('input'));
  const sx = innerWidth / 1536, sy = innerHeight / 832;
  const inGlass = (x, y) => { const l = x / sx - 16, r = 1520 - x / sx, t = y / sy - 12, b = 760 - y / sy;
    return Math.min(l, r, t, b) >= 4 && Math.min(l + t, r + t, l + b, r + b) >= 66; };
  report.overflow = [...document.querySelectorAll('header .chip, header .stats, main button, main input, main h2, main .panel')].filter((e) => {
    const r = e.getBoundingClientRect();
    return r.width && !e.closest('.scroll') && ![[r.left, r.top], [r.right, r.top], [r.left, r.bottom], [r.right, r.bottom]].every(([x, y]) => inGlass(x, y));
  }).map((e) => (e.textContent || e.id).trim().slice(0, 30));
  report.size = [innerWidth, innerHeight];
  let frames = 0; const t0 = performance.now();
  await new Promise((r) => { const f = () => { frames++; performance.now() - t0 < 1000 ? requestAnimationFrame(f) : r(); }; requestAnimationFrame(f); setTimeout(r, 2000); });  // fenêtre cachée : pas d’images
  report.fps = frames;
  return JSON.stringify(report);
})()
"""


def run(app):
    import actions

    target = os.environ["APOLLO_SELFTEST"]

    def done(view, result):
        value = view.call_async_javascript_function_finish(result)
        report = json.loads(value.to_string())
        os.environ["APOLLO_DRY"] = "1"
        report["actions"] = {f"{m['act']} {m['arg']}"[:60]: actions.run(m["act"], m["arg"])
                             for m in report.pop("messages") if m["act"] not in ("reload", "search") and m["arg"] != "reload"}
        print("SELFTEST " + json.dumps(report, ensure_ascii=False), flush=True)
        app.snapshot(target, lambda: GLib.timeout_add(200, lambda: os.kill(os.getpid(), 15)))

    app.view.call_async_javascript_function("return " + SCRIPT.strip(), -1, None, None, None, None, done)
    return False
