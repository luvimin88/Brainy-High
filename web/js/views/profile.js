import { patch, state } from '../api.js';
import { h, mount, field, ok, bad, ROLE_LABEL } from '../ui.js';
import { route, refreshUser } from '../app.js';

route('profile', async () => {
  const u = state.user;
  const grades = (state.boot && state.boot.grade_levels) || [];
  const err = h('div', { class: 'err', hidden: true });

  const [minAge, maxAge] = (state.boot && state.boot.age_range) || [3, 120];
  const form = h('form', {}, err,
    field('Display name', h('input', { type: 'text', name: 'display_name', value: u.display_name, required: true }),
      'This is the name shown on leaderboards.'),
    u.role === 'student' ? field('Grade level', h('select', { name: 'grade_level' },
      grades.map((g) => h('option', { value: g, selected: g === u.grade_level }, g)))) : null,
    field('Age (optional)', h('input', {
      type: 'number', name: 'age', min: minAge, max: maxAge,
      value: u.age === null || u.age === undefined ? '' : u.age, placeholder: 'Not set'
    }), 'Private — only you and your school administrator can see it. Never shown on leaderboards.'),
    h('label', { class: 'check' }, h('input', {
      type: 'checkbox', name: 'show_on_leaderboard', checked: u.show_on_leaderboard
    }), 'Show my name on public leaderboards'),
    h('p', { class: 'hint' },
      'If you turn this off you still see your own true rank — nobody else sees your row, and your position does not shift anyone else’s.'),
    h('button', { class: 'btn primary', type: 'submit' }, 'Save profile'));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    err.hidden = true;
    const f = new FormData(form);
    const body = {
      display_name: f.get('display_name'),
      show_on_leaderboard: form.querySelector('[name=show_on_leaderboard]').checked
    };
    if (u.role === 'student' && f.get('grade_level')) body.grade_level = f.get('grade_level');
    body.age = f.get('age') === '' ? null : f.get('age');
    try { await patch('/api/me', body); await refreshUser(); ok('Profile updated.'); }
    catch (ex) { err.textContent = ex.message; err.hidden = false; }
  });

  const pwErr = h('div', { class: 'err', hidden: true });
  const pwForm = h('form', {}, pwErr,
    field('Current password', h('input', { type: 'password', name: 'current_password', required: true, autocomplete: 'current-password' })),
    field('New password', h('input', { type: 'password', name: 'new_password', required: true, minlength: 8, autocomplete: 'new-password' })),
    h('button', { class: 'btn', type: 'submit' }, 'Change password'));
  pwForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    pwErr.hidden = true;
    try {
      await patch('/api/me', Object.fromEntries(new FormData(pwForm)));
      pwForm.reset(); ok('Password changed.');
    } catch (ex) { pwErr.textContent = ex.message; pwErr.hidden = false; }
  });

  return h('div', {},
    h('div', { class: 'page-head' }, h('div', { class: 'grow' },
      h('h1', {}, 'My profile'),
      h('p', { class: 'sub' }, `${u.name} · ${u.email} · ${ROLE_LABEL[u.role]}`))),
    u.must_change_pw ? h('div', { class: 'err' },
      'You signed in with a temporary password. Please set a new one below.') : null,
    h('div', { class: 'grid' },
      h('div', { class: 'card pad' }, h('h2', {}, 'Profile'), form),
      h('div', { class: 'card pad' }, h('h2', {}, 'Password'), pwForm)));
});
