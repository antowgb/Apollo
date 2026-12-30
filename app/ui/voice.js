/* Dictée : Apollo écoute jusqu'à « terminé », montre ce qu'il a compris, puis envoie seul. */
const Voice = (() => {
  const box = $('voice');
  let f = null, shown = 0, later;  // le formulaire en cours

  const open = () => !box.hidden;
  function leave() {
    clearTimeout(later); box.hidden = true; box.dataset.state = 'off'; f = null;
    if (document.body.classList.contains('summoned')) { document.body.classList.remove('summoned'); send('dismiss'); }
  }
  function close() { send('voice.cancel'); leave(); }
  const button = (cls, label, onclick) => h('button.' + cls, { type: 'button', textContent: label, onclick });
  const hint = (word, text) => h('span.hint', null, 'Dis ', h('b', null, `« ${word} »`), ` ${text}`);
  /* Liste déroulante aux couleurs d'Apollo : celle de WebKit s'ouvre toute blanche. */
  function picker(options, value, pick) {
    const current = options.find((o) => o[0] === value) || options[0];
    const el = h('div.pick', null);
    const list = h('div.pick-list', { hidden: true }, options.map(([id, label]) =>
      button('pick-item' + (id === current[0] ? '.on' : ''), label, () => pick(id))));
    el.append(h('button.pick-head', { type: 'button', onclick: () => {
      const open = list.hidden;
      box.querySelectorAll('.pick-list').forEach((l) => { l.hidden = true; });
      list.hidden = !open;
      if (open) list.querySelector('.on')?.scrollIntoView({ block: 'nearest' });
    } }, h('span', null, current[1])), list);
    return el;
  }
  const core = () => h('div.orb-voice', null, h('i'), h('i'), h('i'));

  /* On touche au panneau : l'envoi automatique s'arrête. */
  function hold() {
    if (!f || !f.auto) return;
    f.auto = f.go = false; send('voice.hold');
    box.querySelector('.count')?.remove();
  }
  const askHistory = () => {
    f.history = null; f.session = ''; paint();
    if (f.resume) send('voice.history', JSON.stringify({ project: f.project, about: f.about }));
  };
  function submit() {
    if (!f) return;
    if (f.resume && !f.session) return toast('Aucune discussion à reprendre', false);
    f.auto = f.go = false;
    send('voice.send', JSON.stringify({ project: f.project, session: f.resume ? f.session : '', prompt: f.prompt }));
  }
  const ready = () => { if (f && f.go && (!f.resume || f.session)) submit(); };

  function paint() {
    const project = picker([['', 'Sans projet'], ...f.projects.map((p) => [p, p])], f.project || '', (v) => { f.project = v; askHistory(); });
    let sessions = null;
    if (f.resume && f.history && f.history.length) {
      sessions = picker(f.history.map((s) => [s.id, s.label]), f.session, (v) => { f.session = v; paint(); });
    } else if (f.resume) sessions = h('div.empty', null, f.history ? 'Aucune discussion à reprendre' : 'Recherche…');
    const prompt = h('textarea', { value: f.prompt, placeholder: 'Discussion vide', rows: 5, oninput: (e) => { f.prompt = e.target.value; } });
    box.replaceChildren(
      h('h2', null, f.unknown ? `PROJET « ${f.unknown.toUpperCase()} » INCONNU : CHOISIS` : 'COMPRIS · ANTIGRAVITY'),
      h('div.choices', null, [[false, 'NOUVELLE'], [true, 'REPRENDRE']].map(([v, label]) =>
          button('mini' + (f.resume === v ? '.on' : ''), label, () => { f.resume = v; askHistory(); }))),
      project, ...(sessions ? [sessions] : []), prompt,
      f.auto ? h('div.count', null, h('i'), hint('annule', 'pour ne rien envoyer')) : null,
      h('div.choices', null, button('cta', 'ENVOYER', submit), button('mini', 'REDIRE', () => send('voice.toggle')), button('mini', 'FERMER', close)));
  }

  function listening(v) {
    if (box.dataset.state !== v.state) {
      const live = v.state === 'listening';
      box.replaceChildren(core(), h('h2', null, live ? 'JE T’ÉCOUTE' : 'JE TRANSCRIS'), h('div.partial'),
        live ? h('div.hints', null, hint('terminé', 'pour envoyer'), hint('annule', 'pour fermer')) : null,
        h('div.choices.center', null, live ? button('cta', 'TERMINÉ', () => send('voice.toggle')) : null, button('mini', 'ANNULER', close)));
    }
    box.style.setProperty('--level', (v.level || 0) / 100);
    if (v.partial !== undefined) box.querySelector('.partial').textContent = v.partial;
  }

  function show(v) {
    if (v.state === 'go') { if (f && f.auto && v.at === shown) { f.go = true; ready(); } return; }
    if (v.state === 'off') { if (open()) leave(); return; }
    clearTimeout(later);
    if (v.state === 'ready') {
      if (v.at === shown) return;
      shown = v.at; box.hidden = false;
      f = { projects: v.projects, project: v.project || '', unknown: v.unknown, resume: v.resume, about: v.about,
        prompt: v.prompt, auto: v.auto, go: false, history: null, session: '' };
      askHistory();
    } else {
      box.hidden = false; f = null;
      if (v.state === 'listening' || v.state === 'transcribing') listening(v);
      else if (v.state === 'cancelled') { box.replaceChildren(h('h2', null, 'ANNULÉ')); later = setTimeout(leave, 900); }
      else if (v.state === 'error') {
        box.replaceChildren(h('h2', null, 'DICTÉE'), h('div.red', null, v.error),
          h('div.choices', null, button('cta', 'RÉESSAYER', () => send('voice.toggle')), button('mini', 'FERMER', close)));
      }
    }
    box.dataset.state = v.state;
  }
  function history(r) {
    if (!f || r.project !== f.project) return;
    f.history = r.items; f.session = r.items.length ? r.items[0].id : ''; paint(); ready();
  }
  function sent(r) { if (r.ok && f) leave(); }

  box.addEventListener('pointerdown', hold);
  box.addEventListener('input', hold);
  addEventListener('keydown', (e) => {
    if (!open()) return;
    if (e.key === 'Escape') { e.stopImmediatePropagation(); close(); }
    else if (e.key === 'Enter' && e.ctrlKey && f) submit();
    else hold();
  }, true);
  $('mic').onclick = () => send('voice.toggle');
  $('wake').onclick = () => send('wake.toggle');
  const wake = (w) => $('wake').setAttribute('aria-checked', w.on);
  return { show, history, sent, wake };
})();
