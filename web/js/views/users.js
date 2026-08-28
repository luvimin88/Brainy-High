import { get, post, patch, del, state } from '../api.js';
import { h, mount, field, ok, bad, modal, confirmDialog, loading, empty, when, ROLE_LABEL } from '../ui.js';
import { route } from '../app.js';

route('users', async () => {
  const root = h('div', {});
  const tableBox = h('div', {}, loading());
  const filters = { q: '', role: '', grade: '', status: '', page: 1 };
  const grades = (state.boot && state.boot.grade_levels) || [];
  const isSuper = state.user.role === 'superuser';
  let defaultLimit = '—';
  get('/api/settings').then((r) => { defaultLimit = r.settings.maker_quiz_limit; }).catch(() => {});

  const search = h('input', { type: 'text', placeholder: 'Search name or email…', style: 'max-width:230px' });
  let t = null;
  search.addEventListener('input', () => {
    clearTimeout(t); t = setTimeout(() => { filters.q = search.value; filters.page = 1; load(); }, 300);
  });
  const sel = (key, label, options) => h('select', {
    style: 'max-width:170px',
    onchange: (e) => { filters[key] = e.target.value; filters.page = 1; load(); }
  }, h('option', { value: '' }, label), options.map(([v, l]) => h('option', { value: v }, l)));

  async function load() {
    const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== '' && v !== null));
    const data = await get('/api/users?' + qs.toString());
    const pages = Math.max(1, Math.ceil(data.total / data.per));
    mount(tableBox,
      data.users.length ? h('div', { class: 'table-wrap' },
        h('table', {}, h('thead', {}, h('tr', {},
          h('th', {}, 'Name'), h('th', {}, 'Email'), h('th', {}, 'Role'), h('th', {}, 'Age'),
          h('th', {}, 'Grade / limit'),
          h('th', {}, 'Status'), h('th', {}, 'Joined'), h('th', {}, 'Last seen'), h('th', {}, ''))),
          h('tbody', {}, data.users.map(rowFor)))) : empty('👥', 'No users match those filters'),
      pages > 1 ? h('div', { class: 'row', style: 'margin-top:12px' },
        h('button', { class: 'btn sm', disabled: filters.page <= 1, onclick: () => { filters.page--; load(); } }, '← Previous'),
        h('span', { class: 'sub' }, `Page ${data.page} of ${pages} · ${data.total} users`),
        h('button', { class: 'btn sm', disabled: filters.page >= pages, onclick: () => { filters.page++; load(); } }, 'Next →')) : null);
  }

  function rowFor(u) {
    return h('tr', {},
      h('td', {}, h('strong', {}, u.name),
        u.display_name !== u.name ? h('div', { class: 'lb-sub' }, 'shows as ' + u.display_name) : null),
      h('td', {}, u.email),
      h('td', {}, h('span', { class: 'badge' + (u.role === 'superuser' ? ' live' : '') }, ROLE_LABEL[u.role])),
      h('td', {}, u.age === null || u.age === undefined ? '—' : u.age),
      h('td', {}, u.role === 'maker'
        ? (u.quiz_limit === null || u.quiz_limit === undefined
            ? h('span', { class: 'sub' }, `default (${defaultLimit})`)
            : h('span', {}, u.quiz_limit === 0 ? 'Unlimited' : `${u.quiz_limit} quizzes`))
        : (u.grade_level || '—')),
      h('td', {}, u.is_active ? h('span', { class: 'badge ok' }, 'Active')
                              : h('span', { class: 'badge bad' }, 'Deactivated')),
      h('td', {}, when(u.created_at)),
      h('td', {}, when(u.last_login_at)),
      h('td', {}, h('div', { class: 'btn-row' },
        h('button', { class: 'btn sm', onclick: () => editUser(u, load) }, 'Edit'),
        h('button', {
          class: 'btn sm', onclick: async () => {
            if (!await confirmDialog('Reset password?',
              `A temporary password will be generated for ${u.name}. Their current sessions end immediately.`,
              { confirmLabel: 'Reset' })) return;
            const r = await post(`/api/users/${u.id}/reset-password`);
            modal({
              title: 'Temporary password',
              body: h('div', {}, h('p', {}, `Give this to ${u.name}. It is shown once and cannot be recovered.`),
                h('div', { class: 'instructions', style: 'font-size:17px;font-weight:700;text-align:center' }, r.temp_password)),
              actions: [{ label: 'Done' }]
            });
          }
        }, 'Reset'),
        h('button', {
          class: 'btn sm danger', onclick: async () => {
            if (!await confirmDialog(`Delete ${u.name}?`,
              h('div', {}, h('p', {}, 'This cannot be undone.'),
                h('ul', {}, h('li', {}, 'Their quizzes are transferred to you.'),
                  h('li', {}, 'Their past attempts are kept but anonymised.'),
                  h('li', {}, 'They disappear from every leaderboard.'))),
              { danger: true, confirmLabel: 'Delete user' })) return;
            await del(`/api/users/${u.id}`); ok('User deleted.'); load();
          }
        }, 'Delete'))));
  }

  function editUser(u, done) {
    const isSelf = u.id === state.user.id;
    const gradeWrap = h('div', { hidden: u.role !== 'student' });
    const gradeSel = h('select', { name: 'grade_level' },
      h('option', { value: '' }, '—'),
      grades.map((g) => h('option', { value: g, selected: g === u.grade_level }, g)));
    gradeWrap.append(field('Grade level', gradeSel));
    const limitWrap = h('div', { hidden: u.role !== 'maker' });
    const limitInput = h('input', {
      type: 'number', name: 'quiz_limit', min: 0,
      value: u.quiz_limit === null || u.quiz_limit === undefined ? '' : u.quiz_limit,
      placeholder: `Platform default (${defaultLimit})`
    });
    limitWrap.append(field('Quizzes this teacher may hold', limitInput,
      'Leave blank to follow the platform default. 0 means no limit. Deleting a quiz frees a slot.'));

    const roleSel = h('select', {
      name: 'role', disabled: !isSuper,
      onchange: (e) => {
        gradeWrap.hidden = e.target.value !== 'student';
        limitWrap.hidden = e.target.value !== 'maker';
      }
    }, ['student', 'maker', 'admin', 'superuser'].map((r) =>
      h('option', { value: r, selected: r === u.role }, ROLE_LABEL[r])));
    const [minAge, maxAge] = (state.boot && state.boot.age_range) || [3, 120];
    const form = h('form', {},
      field('Full name', h('input', { type: 'text', name: 'name', value: u.name, required: true })),
      field('Age (optional)', h('input', {
        type: 'number', name: 'age', min: minAge, max: maxAge,
        value: u.age === null || u.age === undefined ? '' : u.age, placeholder: 'Not set'
      }), 'Visible to admins and to the person themselves — never to other students or on leaderboards.'),
      field('Display name (shown on leaderboards)', h('input', { type: 'text', name: 'display_name', value: u.display_name })),
      field('Email', h('input', { type: 'email', name: 'email', value: u.email, required: true })),
      field('Role', roleSel, 'Only the superuser can change roles.'),
      gradeWrap,
      limitWrap,
      h('label', { class: 'check' }, h('input', {
        type: 'checkbox', name: 'is_active', checked: !!u.is_active, disabled: isSelf
      }), 'Account is active'));
    modal({
      title: 'Edit ' + u.name, body: form,
      actions: [{ label: 'Cancel' }, {
        label: 'Save changes', kind: 'primary', onClick: async () => {
          const f = new FormData(form);
          const body = {
            name: f.get('name'), display_name: f.get('display_name') || f.get('name'),
            email: f.get('email'), is_active: form.querySelector('[name=is_active]').checked,
            age: f.get('age') === '' ? null : f.get('age')
          };
          if (isSuper) body.role = f.get('role');
          const finalRole = isSuper ? f.get('role') : u.role;
          if (finalRole === 'student') body.grade_level = f.get('grade_level');
          if (finalRole === 'maker') body.quiz_limit = f.get('quiz_limit') === '' ? null : f.get('quiz_limit');
          try { await patch(`/api/users/${u.id}`, body); ok('User updated.'); done(); }
          catch (e) { bad(e.message); return false; }
        }
      }]
    });
  }

  function newUser() {
    const gradeWrap = h('div', { hidden: true });
    gradeWrap.append(field('Grade level', h('select', { name: 'grade_level' },
      h('option', { value: '' }, 'Select…'), grades.map((g) => h('option', { value: g }, g)))));
    const roles = isSuper ? ['student', 'maker', 'admin', 'superuser'] : ['student', 'maker'];
    const form = h('form', {},
      field('Role', h('select', {
        name: 'role', onchange: (e) => { gradeWrap.hidden = e.target.value !== 'student'; }
      }, roles.map((r) => h('option', { value: r }, ROLE_LABEL[r]))),
        isSuper ? null : 'Only the superuser can create admins.'),
      field('Full name', h('input', { type: 'text', name: 'name', required: true })),
      gradeWrap,
      field('Email', h('input', { type: 'email', name: 'email', required: true })),
      field('Temporary password', h('input', { type: 'text', name: 'password', required: true, minlength: 8 }),
        'At least 8 characters. Share it with them directly.'));
    modal({
      title: 'Create user', body: form,
      actions: [{ label: 'Cancel' }, {
        label: 'Create', kind: 'primary', onClick: async () => {
          try { await post('/api/users', Object.fromEntries(new FormData(form))); ok('User created.'); load(); }
          catch (e) { bad(e.message); return false; }
        }
      }]
    });
  }

  mount(root,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' }, h('h1', {}, 'Users'),
        h('p', { class: 'sub' }, isSuper
          ? 'As superuser you can assign any role, including other superusers.'
          : 'Admins manage accounts. Only the superuser can change a role.')),
      h('button', { class: 'btn primary', onclick: newUser }, '+ New user')),
    h('div', { class: 'row', style: 'margin-bottom:14px' }, search,
      sel('role', 'All roles', [['student', 'Students'], ['maker', 'Quiz Makers'], ['admin', 'Admins'], ['superuser', 'Superusers']]),
      sel('grade', 'All grades', grades.map((g) => [g, g])),
      sel('status', 'Any status', [['active', 'Active'], ['inactive', 'Deactivated']])),
    tableBox);
  load().catch((e) => mount(root, h('div', { class: 'card pad' }, e.message)));
  return root;
}, { staff: true });
