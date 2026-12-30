/* Données fictives pour la capture du README. */
const repo = (id, name, category, rank, more = {}) => ({ id, name, category, rank, branch: 'main', dirty: 0, ahead: 0, behind: 0, state: 'clean', ship_ok: true, ...more });
const repos = [repo('1', 'Atlas', 'Apps iOS', 0, { dirty: 4 }), repo('2', 'Nova', 'Apps iOS', 0), repo('3', 'Harbor', 'Web', 2, { behind: 2 }),
  repo('4', 'Lumen', 'Web', 2, { ahead: 1 }), repo('5', 'Paper Trail', 'Web', 2), repo('6', 'Sextant', 'Outils', 3), repo('7', 'Tidepool', 'Outils', 3)];
const busy = (r) => r.dirty || r.ahead || r.behind;
const app = (id, name) => ({ id, name, icon: '' });
const demo = {
  name: '',
  git: { repos, attention: repos.filter(busy), clean: repos.filter((r) => !busy(r)), summary: { status: 'warn' } },
  apps: { favorites: ['Firefox', 'Editor', 'Terminal', 'Notes', 'Music'].map((n) => app(n, n)), running: ['Firefox', 'Terminal'].map((n) => app(n, n)) },
  state: { date: 'mercredi 30 décembre', failed: [{ id: '2', url: '#', workflow: 'tests' }],
    agents: [{ app: 'CLAUDE', id: 'a', title: 'Refonte de la page d’accueil', project: 'Harbor', label: 'à toi', state: 'wait', ago: '3 min' },
      { app: 'CODEX', id: 'b', title: 'Migration des tests', project: 'Atlas', label: 'en cours', state: 'run', ago: '1 min' }] },
  sys: { cpu: 12, temp: { label: '46 °C' }, ram: { pct: 38, used_gb: 5.6 }, battery: { pct: 82, eta: '5 h 10' } },
  local: repos.slice(0, 5).map((r, i) => ({ name: r.name, running: i === 0 })),
  disk: { free_gb: 214 }, wake: { on: true },
  dock: { items: [['⌂', 'FICHIERS'], ['❯', 'TERMINAL'], ['⎇', 'GITHUB'], ['⚙', 'RÉGLAGES'], ['⏻', 'VERROU']].map(([icon, name]) => ({ id: name, icon, name })), hidden: [] },
};
for (const [key, value] of Object.entries(demo)) window.apollo.update(key, value);
