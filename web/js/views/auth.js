import { post, state } from '../api.js';
import { h, mount, field, ok, toast, ROLE_LABEL } from '../ui.js';
import { route, go, renderShell } from '../app.js';

function shellCard(title, subtitle, form, footer) {
  return h('div', { class: 'center-narrow' },
    h('div', { class: 'row', style: 'justify-content:center;margin-bottom:18px' },
      h('span', { class: 'dot', style: 'width:34px;height:34px;border-radius:10px;background:var(--brand);color:#fff;display:grid;place-items:center;font-weight:800' }, 'Q'),
      h('strong', { style: 'font-size:18px' }, 'Quiz App')),
    h('div', { class: 'card pad' },
      h('h1', { style: 'font-size:1.3rem' }, title),
      subtitle ? h('p', { class: 'sub', style: 'margin-bottom:16px' }, subtitle) : null,
      form),
    footer ? h('p', { class: 'sub', style: 'text-align:center;margin-top:14px' }, footer) : null);
}

function errorBox() { return h('div', { class: 'err', hidden: true }); }

function wireSubmit(form, err, fn, btn) {
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    err.hidden = true;
    btn.disabled = true;
    const label = btn.textContent;
    btn.textContent = 'Please wait…';
    try { await fn(); } catch (ex) { err.textContent = ex.message; err.hidden = false; }
    finally { btn.disabled = false; btn.textContent = label; }
  });
}

/* ---------------- first-run setup ---------------- */
route('setup', async () => {
  if (state.boot && !state.boot.needs_setup) { go('#/login'); return h('div'); }
  const err = errorBox();
  const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Create superuser');
  const form = h('form', {}, err,
    field('Your name', h('input', { type: 'text', name: 'name', required: true, autocomplete: 'name' })),
    field('Email address', h('input', { type: 'email', name: 'email', required: true, autocomplete: 'email' })),
    field('Password', h('input', { type: 'password', name: 'password', required: true, minlength: 8, autocomplete: 'new-password' }),
      'At least 8 characters. Write it down — there is no email recovery.'),
    btn);
  wireSubmit(form, err, async () => {
    const f = new FormData(form);
    const r = await post('/api/setup', Object.fromEntries(f));
    state.user = r.user; state.boot.needs_setup = false;
    const b = await (await fetch('/api/bootstrap')).json();
    state.csrf = b.csrf;
    renderShell();
    ok('Superuser created. Welcome!');
    go('#/quizzes');
  }, btn);
  return shellCard('Set up your Quiz App',
    'This is the first run. The account you create now is the superuser — the only role that can assign roles to everyone else.',
    form);
});

/* ---------------- login ---------------- */
const FAILS_BEFORE_HELP = 3;

route('login', async () => {
  const err = errorBox();
  const help = h('div', {});
  let fails = 0;
  const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Sign in');
  const emailInput = h('input', { type: 'email', name: 'email', required: true, autocomplete: 'email' });
  const form = h('form', {}, err,
    field('Email address', emailInput),
    field('Password', h('input', { type: 'password', name: 'password', required: true, autocomplete: 'current-password' })),
    btn);

  wireSubmit(form, err, async () => {
    try {
      const r = await post('/api/login', Object.fromEntries(new FormData(form)));
      state.user = r.user;
      const b = await (await fetch('/api/bootstrap')).json();
      state.csrf = b.csrf; state.boot = b;
      renderShell();
      go('#/quizzes');
    } catch (ex) {
      fails += 1;
      if (fails >= FAILS_BEFORE_HELP) mount(help, helpPanel(emailInput.value));
      throw ex;
    }
  }, btn);

  return shellCard('Welcome back', 'Sign in to take quizzes and see the leaderboards.',
    h('div', {}, form, help),
    h('span', {}, 'No account yet? ', h('a', { href: '#/signup' }, 'Create one')));
});

/** Shown after repeated failures: who to write to, and a ready-made email. */
function helpPanel(typedEmail) {
  const address = (state.boot && state.boot.support_email) || '';
  const note = (state.boot && state.boot.support_note) || '';
  if (!address) {
    return h('div', { class: 'card pad', style: 'margin-top:16px' },
      h('h3', {}, 'Trouble signing in?'),
      h('p', { class: 'sub', style: 'margin:0' },
        'Ask your teacher or school administrator to reset your account. They can issue you a new temporary password.'));
  }

  const subject = 'Quiz App - cannot sign in';
  const body = [
    'Hello,',
    '',
    'I cannot sign in to the Quiz App and would like my account checked.',
    '',
    `Email I registered with: ${typedEmail || '(type it here)'}`,
    'My full name: ',
    'My grade level / section: ',
    '',
    'Thank you.'
  ].join('\n');
  const mailto = `mailto:${encodeURIComponent(address)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;

  const copyBtn = h('button', {
    type: 'button', class: 'btn sm',
    onclick: async () => {
      try {
        await navigator.clipboard.writeText(address);
        copyBtn.textContent = 'Copied ✓';
        setTimeout(() => { copyBtn.textContent = 'Copy address'; }, 1800);
      } catch {
        // Clipboard is blocked outside a secure context - select it instead so
        // the person can copy it by hand.
        const r = document.createRange();
        r.selectNodeContents(addressEl);
        const sel = window.getSelection();
        sel.removeAllRanges(); sel.addRange(r);
        toast('Address selected — press Ctrl/Cmd + C to copy.');
      }
    }
  }, 'Copy address');

  const addressEl = h('code', { style: 'font-size:14px;overflow-wrap:anywhere' }, address);

  return h('div', { class: 'card pad', style: 'margin-top:16px;border-color:var(--brand)' },
    h('h3', {}, '🔑 Trouble signing in?'),
    h('p', { class: 'sub' },
      'Send a request from the email account you registered with, so the administrator can confirm it is you.'),
    h('div', { class: 'instructions', style: 'margin-bottom:10px' }, addressEl),
    note ? h('p', { class: 'hint', style: 'margin-top:-4px' }, note) : null,
    h('div', { class: 'btn-row' },
      h('a', { class: 'btn primary sm', href: mailto }, '✉️ Open email draft'),
      copyBtn),
    h('p', { class: 'hint', style: 'margin:10px 0 0' },
      'The draft opens in your own email app with the details already written — add your name and send.'));
}

/* ---------------- sign-up ---------------- */
route('signup', async () => {
  const err = errorBox();
  const grades = (state.boot && state.boot.grade_levels) || [];
  const gradeWrap = h('div', {});
  const gradeSelect = h('select', { name: 'grade_level' },
    h('option', { value: '' }, 'Select your grade level…'),
    grades.map((g) => h('option', { value: g }, g)));
  gradeWrap.append(field('Grade level', gradeSelect, 'Used for the per-grade leaderboard.'));

  const roleSelect = h('select', {
    name: 'role', required: true,
    onchange: (e) => { gradeWrap.hidden = e.target.value !== 'student'; }
  }, h('option', { value: 'student' }, 'Student — take quizzes'),
     h('option', { value: 'maker' }, 'Quiz Maker — create quizzes'));

  const [minAge, maxAge] = (state.boot && state.boot.age_range) || [3, 120];
  const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Create account');
  const form = h('form', {}, err,
    field('I am a…', roleSelect),
    field('Full name', h('input', { type: 'text', name: 'name', required: true, autocomplete: 'name' })),
    gradeWrap,
    field('Age (optional)', h('input', {
      type: 'number', name: 'age', min: minAge, max: maxAge, placeholder: 'Leave blank if you prefer'
    }), 'Only you and your school administrator can see this.'),
    field('Email address', h('input', { type: 'email', name: 'email', required: true, autocomplete: 'email' })),
    field('Password', h('input', { type: 'password', name: 'password', required: true, minlength: 8, autocomplete: 'new-password' })),
    field('Confirm password', h('input', { type: 'password', name: 'confirm', required: true, minlength: 8, autocomplete: 'new-password' })),
    btn);
  wireSubmit(form, err, async () => {
    const data = Object.fromEntries(new FormData(form));
    const r = await post('/api/signup', data);
    state.user = r.user;
    const b = await (await fetch('/api/bootstrap')).json();
    state.csrf = b.csrf; state.boot = b;
    renderShell();
    ok(`Account created. You are signed in as a ${ROLE_LABEL[r.user.role]}.`);
    go('#/quizzes');
  }, btn);
  return shellCard('Create your account', 'Students and Quiz Makers can sign up here.', form,
    h('span', {}, 'Already registered? ', h('a', { href: '#/login' }, 'Sign in')));
});
