import { get } from '../api.js';
import { h, mount, modal, loading, empty, pct, duration, when } from '../ui.js';
import { route } from '../app.js';

function timeOf(iso) {
  const d = new Date((iso || '').replace(' ', 'T'));
  return isNaN(d) ? '—' : d.toLocaleTimeString(undefined, { hour12: false });
}

export function eventList(events) {
  if (!events || !events.length) {
    return h('p', { class: 'sub', style: 'padding:12px' }, 'Nothing was recorded for this attempt.');
  }
  return h('div', {}, events.map((e) => h('div', { class: 'log-row' + (e.counted ? ' counted' : '') },
    h('span', { class: 'log-time' }, timeOf(e.created_at)),
    h('span', { class: 'log-what' }, e.label,
      e.detail || e.away_ms
        ? h('div', { class: 'log-detail' },
            [e.detail, e.away_ms ? `away ${(e.away_ms / 1000).toFixed(1)}s` : null]
              .filter(Boolean).join(' · '))
        : null),
    e.counted ? h('span', { class: 'badge bad' }, 'Warning') : h('span', { class: 'sub' }, 'logged'))));
}

/* ---------------- index of monitored quizzes ---------------- */
route('screenlogs', async () => {
  const wrap = h('div', {}, loading());
  const data = await get('/api/proctor');
  const totalFlagged = data.quizzes.reduce((n, q) => n + q.flagged, 0);

  mount(wrap,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' },
        h('h1', {}, 'Screen logs'),
        h('p', { class: 'sub' }, data.can_see_all
          ? 'Every monitored quiz on this site.'
          : 'Your monitored quizzes.'))),

    data.quizzes.length ? h('div', {},
      totalFlagged
        ? h('div', { class: 'card pad', style: 'margin-bottom:14px;border-left:4px solid var(--warn)' },
            h('strong', {}, `${totalFlagged} attempt${totalFlagged === 1 ? '' : 's'} with at least one warning.`),
            h('p', { class: 'sub', style: 'margin:6px 0 0' },
              'A warning means the exam window lost focus, was hidden, or left fullscreen. '
              + 'It is not proof of cheating — open a log to see how long they were away, then decide.'))
        : h('div', { class: 'card pad', style: 'margin-bottom:14px' },
            h('p', { class: 'sub', style: 'margin:0' },
              'No attempt has triggered a warning yet.')),
      h('div', { class: 'table-wrap' },
        h('table', {}, h('thead', {}, h('tr', {},
          h('th', {}, 'Quiz'), h('th', {}, 'Limit'), h('th', {}, 'Attempts'),
          h('th', {}, 'Flagged'), h('th', {}, 'Auto-submitted'), h('th', {}, ''))),
          h('tbody', {}, data.quizzes.map((q) => h('tr', {},
            h('td', {}, h('strong', {}, q.title),
              h('div', { class: 'lb-sub' },
                (data.can_see_all ? `${q.owner_name || '—'} · ` : '')
                + (q.status === 'published' ? 'Published' : 'Draft'))),
            h('td', {}, q.proctor_max_warnings || 'log only'),
            h('td', {}, q.attempts),
            h('td', {}, q.flagged
              ? h('span', { class: 'badge bad' }, q.flagged)
              : h('span', { class: 'badge ok' }, '0')),
            h('td', {}, q.auto_submitted || '—'),
            h('td', {}, h('a', { class: 'btn sm', href: `#/proctor/${q.id}` }, 'Open log'))))))))
      : empty('👁', 'No monitored quizzes yet',
          'Turn on “Monitor this exam” in a quiz’s settings, and its screen log appears here.'));
  return wrap;
}, { maker: true });

/* ---------------- per-quiz report ---------------- */
route('proctor/:id', async (id) => {
  const wrap = h('div', {}, loading());
  const data = await get(`/api/quizzes/${id}/proctor`);
  const flagged = data.attempts.filter((a) => a.violations > 0).length;

  mount(wrap,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' },
        h('h1', {}, 'Screen log'),
        h('p', { class: 'sub' }, data.quiz.title,
          data.quiz.proctor_enabled
            ? ` · limit ${data.quiz.proctor_max_warnings || '—'}`
            : ' · monitoring is currently off for this quiz')),
      h('div', { class: 'btn-row' },
        h('a', { class: 'btn', href: '#/screenlogs' }, 'All screen logs'),
        h('a', { class: 'btn', href: `#/analytics/${id}` }, 'Analytics'))),

    h('div', { class: 'card pad', style: 'margin-bottom:14px' },
      h('p', { class: 'sub', style: 'margin:0' },
        `${data.attempts.length} attempt${data.attempts.length === 1 ? '' : 's'}, `
        + `${flagged} with at least one warning. `
        + 'A warning means the exam window lost focus, was hidden, or left fullscreen — '
        + 'it is not proof of cheating, and a student on a phone or second device leaves no trace at all.')),

    data.attempts.length ? h('div', { class: 'table-wrap' },
      h('table', {}, h('thead', {}, h('tr', {},
        h('th', {}, 'Student'), h('th', {}, 'Warnings'), h('th', {}, 'Outcome'),
        h('th', {}, 'Score'), h('th', {}, 'Took'), h('th', {}, 'Submitted'), h('th', {}, ''))),
        h('tbody', {}, data.attempts.map((a) => h('tr', {},
          h('td', {}, h('strong', {}, a.display_name || 'Deleted student'),
            a.grade_level ? h('div', { class: 'lb-sub' }, a.grade_level) : null),
          h('td', {}, a.violations
            ? h('span', { class: 'badge bad' }, `${a.violations}`)
            : h('span', { class: 'badge ok' }, '0')),
          h('td', {}, a.auto_submitted
            ? h('span', { class: 'badge bad' }, 'Auto-submitted')
            : h('span', { class: 'sub' }, 'Finished normally')),
          h('td', {}, pct(a.score_pct)),
          h('td', {}, duration(a.duration_sec)),
          h('td', {}, when(a.submitted_at)),
          h('td', {}, h('button', {
            class: 'btn sm', onclick: () => showLog(a.id)
          }, `View log (${a.events})`)))))))
      : empty('👁', 'No attempts yet', 'Once students take this quiz their screen logs appear here.'));
  return wrap;
}, { maker: true });

export async function showLog(attemptId) {
  const data = await get(`/api/attempts/${attemptId}/log`);
  const a = data.attempt;
  modal({
    title: `Screen log — ${a.student}`, wide: true,
    body: h('div', {},
      h('div', { class: 'row tight', style: 'margin-bottom:12px' },
        h('span', { class: 'badge' }, a.quiz_title),
        a.violations
          ? h('span', { class: 'badge bad' }, `${a.violations} of ${a.limit || '—'} warnings`)
          : h('span', { class: 'badge ok' }, 'No warnings'),
        a.auto_submitted ? h('span', { class: 'badge bad' }, 'Auto-submitted at the limit') : null),
      h('div', { class: 'card' }, eventList(data.events))),
    actions: [{ label: 'Close' }]
  });
}
