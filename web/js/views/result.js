import { get } from '../api.js';
import { h, mount, loading, empty, questionImage, choiceThumb, pct, duration, when } from '../ui.js';
import { route } from '../app.js';
import { eventList } from './proctorlog.js';

route('result/:id', async (id) => {
  const wrap = h('div', {}, loading());
  const { result, questions, events } = await get(`/api/attempts/${id}/result`);
  const pending = result.status === 'pending_review';
  const speed = result.scoring_mode === 'speed';

  mount(wrap,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' },
        h('h1', {}, result.title),
        h('p', { class: 'sub' }, `Submitted ${when(result.submitted_at)} · took ${duration(result.duration_sec)}`)),
      h('div', { class: 'btn-row' },
        h('a', { class: 'btn', href: `#/board/quiz/${result.quiz_id}` }, '🏆 Leaderboard'),
        h('a', { class: 'btn', href: '#/quizzes' }, 'All quizzes'))),

    h('div', { class: 'card pad', style: 'margin-bottom:18px' },
      h('div', { class: 'score' },
        speed
          ? h('div', { class: 'big ' + (result.passed ? 'pass' : 'fail') },
              Math.round(result.score_points).toLocaleString(), h('span',
                { style: 'font-size:1rem;font-weight:600;margin-left:6px' }, 'pts'))
          : h('div', { class: 'big ' + (result.passed ? 'pass' : 'fail') }, pct(result.score_pct)),
        h('div', {},
          h('div', {}, h('strong', {}, speed
            ? `${pct(result.score_pct)} of a possible ${Math.round(result.max_points).toLocaleString()}`
            : `${result.score_points} / ${result.max_points} points`)),
          h('div', { class: 'sub' }, `Pass mark ${result.pass_mark}%`),
          h('div', { style: 'margin-top:6px' },
            pending ? h('span', { class: 'badge pend' }, '⏳ Pending review')
                    : h('span', { class: 'badge ' + (result.passed ? 'ok' : 'bad') },
                        result.passed ? 'Passed' : 'Did not pass')))),
      pending ? h('p', { class: 'sub', style: 'margin:12px 0 0' },
        'One or more short answers need the quiz maker to check them. This score is provisional and does not count on the leaderboards yet — you will be notified when it is final.') : null),

    result.proctor_enabled && result.violations
      ? h('div', { class: 'card pad', style: 'margin-bottom:16px;border-left:4px solid var(--warn)' },
          h('div', { class: 'row tight' },
            h('span', { class: 'badge bad' },
              `👁 ${result.violations} of ${result.proctor_max_warnings || '—'} warnings used`),
            result.auto_submitted
              ? h('span', { class: 'badge bad' }, 'Submitted automatically at the limit') : null),
          h('p', { class: 'sub', style: 'margin:8px 0 0' }, result.auto_submitted
            ? 'You left the exam screen more times than this quiz allows, so it was submitted and graded as it stood.'
            : 'Leaving the exam screen was recorded and your teacher can see it.'))
      : null,

    events ? h('details', { class: 'card pad', style: 'margin-bottom:16px' },
      h('summary', { style: 'cursor:pointer;font-weight:600' },
        `Screen log — ${events.length} event${events.length === 1 ? '' : 's'}`),
      h('div', { style: 'margin-top:10px' }, eventList(events))) : null,

    speed ? h('p', { class: 'hint', style: 'margin:-6px 0 16px' },
      `⚡ Speed and accuracy: each question was worth up to ${Math.round(result.speed_max_points).toLocaleString()} points, falling to ${Math.round(result.speed_max_points * result.speed_floor_pct / 100).toLocaleString()} by the buzzer.`) : null,

    result.show_answers
      ? h('div', { class: 'stack' }, questions.map((q, i) => reviewCard(q, i + 1, speed)))
      : h('div', { class: 'card pad' }, h('p', { class: 'sub', style: 'margin:0' },
          'The quiz maker has chosen not to show the correct answers for this quiz.')));
  return wrap;
});

function reviewCard(q, n, speed) {
  const status = q.is_correct === null ? 'pend' : (q.is_correct ? 'ok' : 'bad');
  const label = q.is_correct === null ? 'Awaiting review' : (q.is_correct ? 'Correct' : 'Incorrect');
  const took = q.answered_ms === null || q.answered_ms === undefined
    ? null : (q.answered_ms / 1000).toFixed(1);
  return h('div', { class: 'card qbox' },
    h('div', { class: 'row tight', style: 'margin-bottom:6px' },
      h('span', { class: 'badge' }, `Question ${n}`),
      h('span', { class: 'badge ' + status }, label),
      h('span', { class: 'badge' },
        `${Math.round(q.awarded)} / ${Math.round(q.points)} pts`),
      speed && took !== null ? h('span', { class: 'badge' }, `answered in ${took}s`) : null),
    h('div', { class: 'prompt' }, q.prompt || ''),
    q.image_path ? questionImage(q.image_path) : null,
    q.qtype === 'short'
      ? h('div', { style: 'margin-top:10px' },
          h('div', { class: 'sub' }, 'Your answer'),
          h('div', { class: 'instructions' }, q.your_text || '(blank)'),
          (q.accepted_answers || []).length
            ? h('div', { class: 'hint' }, 'Accepted: ' + q.accepted_answers.join(' · ')) : null)
      : h('div', { class: 'choices' }, (q.choices || []).map((c) => {
          const mine = c.id === q.your_choice_id;
          const cls = c.is_correct ? ' correct' : (mine ? ' wrong' : '');
          return h('div', { class: 'choice' + cls },
            h('span', { style: 'width:17px;text-align:center' }, mine ? '●' : ''),
            choiceThumb(c.image_path),
            h('span', { class: 'ctext' }, c.text || ''),
            c.is_correct ? h('span', { class: 'badge ok' }, 'Correct answer') : null);
        })),
    q.explanation ? h('p', { class: 'hint', style: 'margin-top:10px' }, '💡 ' + q.explanation) : null);
}

route('results', async () => {
  const wrap = h('div', {}, loading());
  const { results } = await get('/api/my/results');
  mount(wrap,
    h('div', { class: 'page-head' }, h('div', { class: 'grow' },
      h('h1', {}, 'My results'),
      h('p', { class: 'sub' }, 'Every quiz you have submitted.'))),
    results.length ? h('div', { class: 'table-wrap' },
      h('table', {}, h('thead', {}, h('tr', {},
        h('th', {}, 'Quiz'), h('th', {}, 'Score'), h('th', {}, 'Result'),
        h('th', {}, 'Time'), h('th', {}, 'Submitted'), h('th', {}, ''))),
        h('tbody', {}, results.map((r) => h('tr', {},
          h('td', {}, r.title),
          h('td', {}, h('strong', {}, r.scoring_mode === 'speed'
            ? `${Math.round(r.score_points).toLocaleString()} pts`
            : pct(r.score_pct)),
            r.scoring_mode === 'speed'
              ? h('div', { class: 'lb-sub' }, pct(r.score_pct)) : null),
          h('td', {}, r.proctor_enabled && r.violations
            ? h('span', { class: 'badge bad', title: 'Screen warnings recorded' },
                `👁 ${r.violations}`) : null,
            r.status === 'pending_review'
            ? h('span', { class: 'badge pend' }, 'Pending review')
            : h('span', { class: 'badge ' + (r.score_pct >= r.pass_mark ? 'ok' : 'bad') },
                r.score_pct >= r.pass_mark ? 'Passed' : 'Did not pass')),
          h('td', {}, duration(r.duration_sec)),
          h('td', {}, when(r.submitted_at)),
          h('td', {}, h('a', { class: 'btn sm', href: `#/result/${r.id}` }, 'Review')))))))
      : empty('📄', 'No results yet', 'Take a quiz and your scores will show up here.',
          h('a', { class: 'btn primary', href: '#/quizzes' }, 'Browse quizzes')));
  return wrap;
});
