/* Données fictives pour la capture du README. */

// Heure figée : la capture ne dépend pas du moment où on la refait.
const RealDate = Date;
const NOW = new RealDate(2026, 11, 30, 9, 41).getTime();
window.Date = class extends RealDate {
  constructor(...args) { super(...(args.length ? args : [NOW])); }
  static now() { return NOW; }
};
tick();

// Icônes dessinées ici : aucune marque, juste de quoi ne pas afficher des initiales.
const icon = (color, shape) => 'data:image/svg+xml,' + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="12" fill="${color}"/>` +
  `<g fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">${shape}</g></svg>`);
const app = (id, name, color, shape) => ({ id, name, icon: icon(color, shape) });
const web = app('web', 'Navigateur', '#2f6fd6', '<circle cx="24" cy="24" r="13"/><path d="M11 24h26M24 11c-9 8-9 18 0 26M24 11c9 8 9 18 0 26"/>');
const code = app('code', 'Éditeur', '#6d55c9', '<path d="M19 15l-9 9 9 9M29 15l9 9-9 9"/>');
const term = app('term', 'Terminal', '#2b3040', '<path d="M13 16l9 8-9 8M26 33h10"/>');
const note = app('note', 'Notes', '#d08a2e', '<path d="M15 12h18v24H15zM20 20h8M20 26h8"/>');
const music = app('music', 'Musique', '#c94f6d', '<path d="M20 33V15l15-3v18"/><circle cx="16" cy="33" r="4"/><circle cx="31" cy="30" r="4"/>');
const files = app('files', 'Fichiers', '#3b9a82', '<path d="M11 16h10l4 4h12v15H11z"/>');

const repo = (id, name, category, rank, more = {}) => ({ id, name, category, rank, branch: 'main', dirty: 0, ahead: 0, behind: 0, state: 'clean', ship_ok: true, ...more });
const repos = [
  repo('1', 'Atlas', 'Apps iOS', 0, { dirty: 4 }), repo('2', 'Nova', 'Apps iOS', 0), repo('8', 'Kettle', 'Apps iOS', 0, { ahead: 2 }), repo('9', 'Morning Pages', 'Apps iOS', 0),
  repo('10', 'Ledger', 'Finance', 1, { dirty: 1 }), repo('11', 'Cashflow Lab', 'Finance', 1),
  repo('3', 'Harbor', 'Web', 2, { behind: 2 }), repo('4', 'Lumen', 'Web', 2, { ahead: 1 }), repo('5', 'Paper Trail', 'Web', 2), repo('12', 'Portfolio', 'Web', 2),
  repo('6', 'Sextant', 'Outils', 3), repo('7', 'Tidepool', 'Outils', 3), repo('13', 'Dotfiles', 'Outils', 3)];
const busy = (r) => r.dirty || r.ahead || r.behind;
const session = (who, id, title, project, state, ago) => ({ app: who, id, title, project, state, ago, label: state === 'run' ? 'en cours' : state === 'wait' ? 'à toi' : 'terminé' });
const store = (name, impressions, installs, conversion, rating, reviews) => ({ name, impressions, installs, conversion, rating, reviews, kind: 'ok', url: '#', downloads: installs });

const demo = {
  name: 'Alex',
  git: { repos, attention: repos.filter(busy), clean: repos.filter((r) => !busy(r)), summary: { status: 'warn' } },
  remote: { prs: { 5: [{ number: 14, title: 'Export CSV', url: '#' }] } },
  apps: { favorites: [web, code, term, files, note, music], running: [web, code, term] },
  state: { date: 'mercredi 30 décembre', failed: [{ id: '2', url: '#', workflow: 'tests' }],
    agents: [
      session('CLAUDE', 'a', 'Refonte de la page d’accueil', 'Harbor', 'wait', '3 min'),
      session('CODEX', 'b', 'Migration des tests', 'Atlas', 'run', '1 min'),
      session('ANTIGRAVITY', 'c', 'Écran des réglages', 'Nova', 'run', '6 min'),
      session('CLAUDE', 'd', 'Export CSV des dépenses', 'Paper Trail', 'done', '24 min'),
      session('CODEX', 'e', 'Bug du widget minuteur', 'Kettle', 'done', '1 h')],
    quota: { models: [{ name: 'Modèle principal', left: 64, reset: NOW / 1000 + 3 * 3600 }] } },
  stats: {
    apps: [store('Nova', 4200, 186, 4.4, 4.8, 23), store('Atlas', 2900, 97, 3.3, 4.6, 11), store('Kettle', 1100, 58, 5.3, 4.9, 7), store('Morning Pages', 640, 21, 3.3, 4.5, 4)],
    sales: { from: '2026-12-23', to: '2026-12-29', week: 362, before: 275, daily: [31, 38, 29, 41, 36, 52, 48, 39, 44, 51, 47, 62, 66, 53], money: [{ amount: 214, currency: 'EUR' }] } },
  sys: { cpu: 14, temp: { label: '48 °C' }, ram: { pct: 41, used_gb: 6.4 }, battery: { pct: 82, eta: '5 h 10' } },
  local: ['Atlas', 'Harbor', 'Lumen', 'Nova', 'Kettle', 'Ledger', 'Paper Trail', 'Portfolio'].map((name, i) => ({ name, running: i < 2 })),
  disk: { free_gb: 214 }, wake: { on: true },
  dock: { items: [['⌂', 'FICHIERS'], ['❯', 'TERMINAL'], ['⎇', 'GITHUB'], ['⚙', 'RÉGLAGES'], ['⏻', 'VERROU']].map(([i, name]) => ({ id: name, icon: i, name })), hidden: [] },
};
for (const [key, value] of Object.entries(demo)) window.apollo.update(key, value);
