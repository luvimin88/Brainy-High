import { get, post } from '../api.js';
import { h, mount, ok, bad, loading, empty } from '../ui.js';
import { route } from '../app.js';

route('grading', async () => {
  const root = h('div', {});
  const box = h('div', {}, loading());

  async function load() {
    const { queue } = await get('/api/grading');
    if (!queue.length) {
      mount(box, empty('✅', 'Nothing to grade',
        'Short answers that do not match your accepted answers appear here.'));
      return;
    }
    const groups = {};
    queue.forEach((a) => {
      const key = a.quiz_id + '::' + a.question_id;
      (groups[key] = groups[key] || { meta: a, items: [] }).items.push(a);
    });
    mount(box, Object.values(groups).map(({ meta, items }) =>
      h('div', { class: 'card pad', style: 'margin-bottom:14px' },
        h('div', { class: 'row tight' },
          h('span', { class: 'badge' }, meta.quiz_title),
          h('span', { class: 'badge pend' }, `${items.length} to review`)),
        h('div', { class: 'prompt', style: 'margin:8px 0 4px' }, meta.prompt || '(image question)'),
        meta.accepted_answers.length
          ? h('div', { class: 'hint' }, 'Currently accepted: ' + meta.accepted_answers.join(' · '))
          : h('div', { class: 'hint' }, 'No accepted answers are set for this question yet.'),
        h('div', { class: 'stack', style: 'margin-top:12px' }, items.map(answerRow)))));
  }

  function answerRow(a) {
    const addChk = h('input', { type: 'checkbox', checked: true });
    const row = h('div', { class: 'card pad', style: 'padding:12px' },
      h('div', { class: 'row' },
        h('div', { style: 'flex:1;min-width:180px' },
          h('div', { class: 'sub', style: 'font-size:12.5px' },
            `${a.display_name || 'Deleted student'}${a.grade_level ? ' · ' + a.grade_level : ''}`),
          h('div', { style: 'font-size:16px;font-weight:600;overflow-wrap:anywhere' },
            a.text_answer || '(blank)')),
        h('div', { class: 'btn-row' },
          h('button', {
            class: 'btn primary sm', onclick: () => grade(a, true, addChk.checked, row)
          }, '✓ Correct'),
          h('button', {
            class: 'btn danger sm', onclick: () => grade(a, false, false, row)
          }, '✕ Incorrect'))),
      h('label', { class: 'check', style: 'margin-top:8px' }, addChk,
        h('span', { class: 'sub' }, 'If correct, add this wording to the accepted answers so it grades itself next time')));
    return row;
  }

  async function grade(a, correct, addAccepted, row) {
    try {
      await post(`/api/answers/${a.id}/grade`, { is_correct: correct, add_to_accepted: addAccepted });
      row.style.opacity = '.4';
      ok(correct ? 'Marked correct.' : 'Marked incorrect.');
      setTimeout(load, 350);
    } catch (e) { bad(e.message); }
  }

  mount(root,
    h('div', { class: 'page-head' }, h('div', { class: 'grow' },
      h('h1', {}, 'Grading'),
      h('p', { class: 'sub' },
        'Short answers that did not match an accepted answer. Students see a provisional score until you rule on these, and the attempt stays off the leaderboards.'))),
    box);
  load().catch((e) => mount(root, h('div', { class: 'card pad' }, e.message)));
  return root;
}, { maker: true });
