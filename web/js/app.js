// Hash router + application shell.
import { get, post, state } from './api.js';
import { h, mount, toast, bad, ROLE_LABEL } from './ui.js';

const app = document.getElementById('app');
const nav = document.getElementById('nav');
const userbox = document.getElementById('userbox');
const top = document.getElementById('top');

const ROUTES = [];
export function route(pattern, loader, opts = {}) {
  const rx = new RegExp('^#?/' + pattern.replace(/:\w+/g, '([^/]+)') + '/?$');
  ROUTES.push({ rx, loader, ...opts });
}

export function go(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

export function isStaff() { return state.user && ['superuser', 'admin'].includes(state.user.role); }
export function isMaker() { return state.user && ['superuser', 'admin', 'maker'].includes(state.user.role); }

/* ---------------- shell ---------------- */
let unreadTimer = null;

export function renderShell() {
  const u = state.user;
  top.hidden = !u;
  if (!u) return;
  const here = location.hash || '#/quizzes';
  const links = [
    ['#/quizzes', 'Quizzes'],
    ['#/leaderboards', 'Leaderboards'],
    ['#/results', 'My results'],
  ];
  if (isMaker()) {
    links.push(['#/manage', 'My quizzes'], ['#/grading', 'Grading'],
               ['#/payments', 'Payments'], ['#/screenlogs', 'Screen logs']);
  }
  if (isStaff()) links.push(['#/users', 'Users'], ['#/settings', 'Settings']);
  mount(nav, links.map(([href, label]) =>
    h('a', { href, class: here.startsWith(href) ? 'active' : '' }, label)));
  mount(userbox,
    h('a', { href: '#/profile', class: 'btn ghost sm', title: ROLE_LABEL[u.role] },
      h('span', { class: 'badge' }, ROLE_LABEL[u.role]), ' ', u.display_name),
    h('button', {
      class: 'btn ghost sm', onclick: async () => {
        await post('/api/logout'); state.user = null; state.csrf = null; go('#/login'); location.reload();
      }
    }, 'Sign out'));
}

async function pollNotifications() {
  if (!state.user) return;
  try {
    const { notifications, unread } = await get('/api/notifications');
    if (unread) {
      const items = notifications.filter((n) => !n.is_read).slice(0, 3);
      items.forEach((n) => toast(n.body));
      await post('/api/notifications/read');
    }
  } catch { /* offline is fine */ }
}

/* ---------------- routing ---------------- */
const PUBLIC = ['#/login', '#/signup', '#/setup'];

export async function render() {
  const hash = location.hash || '#/quizzes';
  if (state.boot && state.boot.needs_setup && hash !== '#/setup') return go('#/setup');
  if (!state.user && !PUBLIC.includes(hash.split('?')[0])) return go('#/login');
  if (state.user && PUBLIC.includes(hash.split('?')[0])) return go('#/quizzes');

  renderShell();
  for (const r of ROUTES) {
    const m = hash.match(r.rx);
    if (!m) continue;
    if (r.staff && !isStaff()) { bad('You do not have access to that page.'); return go('#/quizzes'); }
    if (r.maker && !isMaker()) { bad('You do not have access to that page.'); return go('#/quizzes'); }
    try {
      const view = await r.loader(...m.slice(1));
      mount(app, view);
      window.scrollTo(0, 0);
    } catch (e) {
      if (e && e.status === 401) return go('#/login');
      mount(app, h('div', { class: 'card pad' },
        h('h2', {}, 'Something went wrong'),
        h('p', { class: 'sub' }, e.message || String(e)),
        h('button', { class: 'btn', onclick: render }, 'Try again')));
    }
    return;
  }
  mount(app, h('div', { class: 'card pad' }, h('h2', {}, 'Page not found'),
    h('p', {}, h('a', { href: '#/quizzes' }, 'Back to quizzes'))));
}

/* ---------------- boot ---------------- */
async function boot() {
  // Views register their routes on import.
  await Promise.all([
    import('./views/auth.js'), import('./views/catalog.js'), import('./views/editor.js'),
    import('./views/attempt.js'), import('./views/result.js'), import('./views/leaderboards.js'),
    import('./views/users.js'), import('./views/grading.js'), import('./views/payments.js'),
    import('./views/profile.js'), import('./views/settings.js'),
    import('./views/proctorlog.js'),
  ]);
  try {
    const b = await get('/api/bootstrap');
    state.boot = b; state.user = b.user; state.csrf = b.csrf;
  } catch (e) {
    mount(app, h('div', { class: 'card pad' }, h('h2', {}, 'Cannot reach the server'),
      h('p', { class: 'sub' }, e.message)));
    return;
  }
  window.addEventListener('hashchange', render);
  await render();
  if (state.user) { pollNotifications(); unreadTimer = setInterval(pollNotifications, 45000); }
}

export async function refreshUser() {
  const b = await get('/api/bootstrap');
  state.boot = b; state.user = b.user; state.csrf = b.csrf;
  renderShell();
}

boot();
