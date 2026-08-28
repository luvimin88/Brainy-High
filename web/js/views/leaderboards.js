import { get, state } from '../api.js';
import { h, mount, loading, empty, pct, duration } from '../ui.js';
import { route } from '../app.js';

/* Shared row renderer. `me` rows are highlighted and pinned when out of the visible range. */
function lbRow(r, { viewerId, subtitle, score }) {
  const isMe = r.user_id === viewerId;
  const rankCls = r.rank === 1 ? 'r1' : r.rank === 2 ? 'r2' : r.rank === 3 ? 'r3' : '';
  const medal = { 1: '🥇', 2: '🥈', 3: '🥉' }[r.rank];
  return h('div', { class: 'lb-row' + (isMe ? ' me' : '') },
    h('div', { class: 'lb-rank ' + rankCls }, r.rank ? (medal || r.rank) : '—'),
    h('div', { class: 'lb-name' }, r.display_name + (isMe ? ' (you)' : ''),
      h('div', { class: 'lb-sub' }, subtitle(r))),
    h('div', { class: 'lb-score' }, score(r)));
}

function board(data, opts) {
  const viewerId = state.user.id;
  const rows = data.rows || [];
  const me = data.me;
  const inList = me && rows.some((r) => r.user_id === viewerId);
  return h('div', {},
    rows.length
      ? h('div', { class: 'card' }, rows.map((r) => lbRow(r, { viewerId, ...opts })),
          me && !inList ? h('div', { class: 'pinned' },
            lbRow(me, { viewerId, ...opts })) : null)
      : empty('🏆', 'No ranked results yet', opts.emptyHint),
    h('div', { class: 'row', style: 'margin-top:10px' },
      h('span', { class: 'sub' },
        `${data.total} student${data.total === 1 ? '' : 's'} ranked`,
        data.hidden_count ? ` · ${data.hidden_count} hidden by choice` : ''),
      h('span', { class: 'spacer' }),
      me && me.provisional
        ? h('span', { class: 'badge pend' },
            `Complete ${me.needed} more quiz${me.needed === 1 ? '' : 'zes'} to be ranked`) : null,
      me && me.hidden ? h('span', { class: 'badge' }, 'You are hidden — only you see your row') : null));
}

/* ---------------- tabbed leaderboards page ---------------- */
route('leaderboards', async () => {
  const root = h('div', {});
  const panel = h('div', {}, loading());
  let tab = 'global';
  let grade = state.user.grade_level || null;

  const tabs = h('div', { class: 'tabs' },
    tabBtn('global', '🌍 Global'),
    tabBtn('grade', '🎓 By grade level'));

  function setTab(key) {
    tab = key;
    [...tabs.children].forEach((b) => b.classList.toggle('active', b.dataset.k === key));
    load();
  }

  function tabBtn(key, label) {
    return h('button', {
      class: tab === key ? 'active' : '', dataset: { k: key }, onclick: () => setTab(key)
    }, label);
  }

  async function load() {
    mount(panel, loading());
    if (tab === 'global') {
      const data = await get('/api/leaderboards/global');
      mount(panel, board(data, {
        subtitle: (r) => `${r.grade_level || '—'} · ${r.quizzes_completed} quizzes`,
        score: (r) => pct(r.avg_pct),
        emptyHint: `Students appear here after completing ${data.min_quizzes} quizzes.`
      }));
    } else {
      const data = await get('/api/leaderboards/grade' + (grade ? `?grade=${encodeURIComponent(grade)}` : ''));
      grade = data.grade;
      const picker = h('select', {
        style: 'max-width:220px;margin-bottom:12px',
        onchange: (e) => { grade = e.target.value; load(); }
      }, data.grade_levels.map((g) => h('option', { value: g, selected: g === grade }, g)));
      mount(panel, picker, board(data, {
        subtitle: (r) => `${r.quizzes_completed} quizzes · ${r.total_points} pts`,
        score: (r) => pct(r.avg_pct),
        emptyHint: `No student in ${grade} has completed ${data.min_quizzes} quizzes yet.`
      }));
    }
  }

  mount(root,
    h('div', { class: 'page-head' }, h('div', { class: 'grow' },
      h('h1', {}, 'Leaderboards'),
      h('p', { class: 'sub' },
        'Ranked on the average of each student’s best attempt across the quizzes they have completed. Everyone can see these boards; only students are ranked.'))),
    tabs, panel);
  load().catch((e) => mount(root, h('div', { class: 'card pad' }, e.message)));
  return root;
});

/* ---------------- per-quiz board ---------------- */
route('board/quiz/:id', async (id) => {
  const wrap = h('div', {}, loading());
  const data = await get(`/api/leaderboards/quiz/${id}`);
  mount(wrap,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' },
        h('h1', {}, 'Leaderboard'),
        h('p', { class: 'sub' }, data.quiz.title + (data.quiz.scoring_mode === 'speed'
          ? ' · ⚡ speed and accuracy — ranked on points from each student’s best attempt'
          : ' · ranked on each student’s best attempt'))),
      h('div', { class: 'btn-row' },
        h('a', { class: 'btn', href: `#/quiz/${id}` }, 'Back to quiz'),
        h('a', { class: 'btn', href: '#/leaderboards' }, 'All leaderboards'))),
    data.pending ? h('div', { class: 'card pad', style: 'margin-bottom:12px' },
      h('span', { class: 'badge pend' }, '⏳ Pending review'),
      h('span', { class: 'sub' }, ' Your latest attempt is waiting on manual grading, so it is not counted here yet.')) : null,
    board(data, {
      subtitle: (r) => data.quiz.scoring_mode === 'speed'
        ? `${r.grade_level || '—'} · ${pct(r.best_pct)}`
        : `${r.grade_level || '—'} · ${duration(r.duration_sec)}`,
      score: (r) => data.quiz.scoring_mode === 'speed'
        ? `${Math.round(r.points || 0).toLocaleString()} pts`
        : pct(r.best_pct),
      emptyHint: 'Be the first to take this quiz.'
    }));
  return wrap;
});
