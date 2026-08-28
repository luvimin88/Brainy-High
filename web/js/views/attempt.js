import { get, post, put } from '../api.js';
import {
  h, mount, ok, bad, loading, questionImage, choiceThumb, clock, confirmDialog
} from '../ui.js';
import { route, go } from '../app.js';
import { attachProctor, exitFullscreen } from '../proctor.js';

route('take/:id', async (quizId) => {
  const wrap = h('div', {}, loading('Preparing your attempt…'));
  const data = await post(`/api/quizzes/${quizId}/attempts`);
  if (data.attempt.status !== 'in_progress') { go(`#/result/${data.attempt.id}`); return wrap; }

  const proctor = attachProctor({
    attemptId: data.attempt.id,
    attempt: data.attempt,
    onTerminate: () => { exitFullscreen(); go(`#/result/${data.attempt.id}`); }
  });
  window.addEventListener('hashchange', () => proctor.stop(), { once: true });

  mount(wrap, data.attempt.scoring_mode === 'speed'
    ? speedRunner(data, proctor) : runner(data, proctor));
  return wrap;
});

/* ================= shared pieces ================= */

function choiceRow(q, c, selected, onPick, disabled) {
  const row = h('label', { class: 'choice' + (selected ? ' sel' : '') },
    h('input', {
      type: 'radio', name: 'q' + q.id, checked: selected, disabled,
      onchange: () => onPick(c, row)
    }),
    choiceThumb(c.image_path),
    h('span', { class: 'ctext' }, c.text || ''));
  return row;
}

/* ================= actual-points mode ================= */

function runner({ attempt, questions, saved }, proctor) {
  const answers = {};
  questions.forEach((q) => {
    const s = saved[q.id] || saved[String(q.id)];
    if (s) answers[q.id] = { choice_id: s.choice_id, text_answer: s.text_answer };
  });

  let index = 0, submitted = false;
  const root = h('div', {});
  const bar = h('i', { style: 'width:0%' });
  const counter = h('span', { class: 'sub' });
  const timerEl = h('span', { class: 'timer' });
  const body = h('div', {});
  const nav = h('div', { class: 'btn-row', style: 'margin-top:16px;align-items:center' });

  const answeredCount = () => questions.filter((q) => {
    const a = answers[q.id];
    return a && (a.choice_id || (a.text_answer || '').trim());
  }).length;

  function persist(q) {
    const a = answers[q.id] || {};
    put(`/api/attempts/${attempt.id}/answers`, {
      question_id: q.id, choice_id: a.choice_id || null, text_answer: a.text_answer || null
    }).catch(() => { /* retried on submit */ });
  }

  function questionCard(q, n) {
    const card = h('div', { class: 'card qbox' },
      h('div', { class: 'row tight', style: 'margin-bottom:6px' },
        h('span', { class: 'badge' }, `Question ${n}`),
        h('span', { class: 'badge' }, `${q.points} pt${q.points === 1 ? '' : 's'}`),
        q.qtype === 'short' ? h('span', { class: 'badge' }, 'Short answer') : null),
      h('div', { class: 'prompt' }, q.prompt || ''),
      q.image_path ? questionImage(q.image_path) : null);

    if (q.qtype === 'short') {
      const input = h('input', {
        type: 'text', placeholder: 'Type your answer', style: 'margin-top:10px',
        value: (answers[q.id] || {}).text_answer || ''
      });
      let t = null;
      input.addEventListener('input', () => {
        answers[q.id] = { text_answer: input.value };
        clearTimeout(t); t = setTimeout(() => { persist(q); paint(); }, 500);
      });
      card.append(input);
    } else {
      const list = h('div', { class: 'choices' });
      q.choices.forEach((c) => {
        const selected = (answers[q.id] || {}).choice_id === c.id;
        list.append(choiceRow(q, c, selected, (choice, row) => {
          answers[q.id] = { choice_id: choice.id };
          [...list.children].forEach((el) => el.classList.remove('sel'));
          row.classList.add('sel');
          persist(q); paint();
        }, false));
      });
      card.append(list);
    }
    return card;
  }

  async function doSubmit(auto = false) {
    if (submitted) return;
    if (!auto) {
      const missing = questions.length - answeredCount();
      const okGo = await confirmDialog('Submit your answers?',
        missing ? `${missing} question(s) are still unanswered. They will be marked as incorrect.`
                : 'Your answers will be graded right away.',
        { confirmLabel: 'Submit' });
      if (!okGo) return;
    }
    submitted = true;
    try {
      const payload = questions.map((q) => ({
        question_id: q.id, choice_id: (answers[q.id] || {}).choice_id || null,
        text_answer: (answers[q.id] || {}).text_answer || null
      }));
      await post(`/api/attempts/${attempt.id}/submit`, { answers: payload });
      if (proctor) proctor.stop();
      exitFullscreen();
      if (auto) ok('Time is up — your answers were submitted automatically.');
      go(`#/result/${attempt.id}`);
    } catch (e) { submitted = false; bad(e.message); }
  }

  function paint() {
    counter.textContent = `${answeredCount()} of ${questions.length} answered`;
    bar.style.width = `${Math.round(100 * answeredCount() / Math.max(1, questions.length))}%`;
  }

  function draw() {
    const single = attempt.one_per_page;
    const shown = single ? [questions[index]] : questions;
    mount(body, shown.map((q) => questionCard(q, single ? index + 1 : questions.indexOf(q) + 1)));
    mount(nav,
      single ? h('button', {
        class: 'btn', disabled: index === 0,
        onclick: () => { index--; draw(); window.scrollTo(0, 0); }
      }, '← Previous') : null,
      single && index < questions.length - 1 ? h('button', {
        class: 'btn primary', onclick: () => { index++; draw(); window.scrollTo(0, 0); }
      }, 'Next →') : null,
      h('span', { class: 'spacer' }),
      (!single || index === questions.length - 1)
        ? h('button', { class: 'btn primary', onclick: () => doSubmit(false) }, 'Submit quiz')
        : h('button', { class: 'btn ghost', onclick: () => doSubmit(false) }, 'Submit early'));
    paint();
  }

  mount(root,
    attempt.proctor_enabled && proctor ? proctor.badge : null,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' }, h('h1', {}, attempt.title), counter),
      attempt.deadline_epoch ? h('div', { class: 'card pad', style: 'padding:10px 14px' },
        h('div', { class: 'sub', style: 'font-size:12px' }, 'Time remaining'), timerEl) : null),
    h('div', { class: 'progress', style: 'margin-bottom:16px' }, bar),
    body, nav);

  if (attempt.deadline_epoch) {
    const skew = attempt.deadline_epoch - attempt.server_epoch;
    const started = Date.now() / 1000;
    const tick = () => {
      const left = skew - (Date.now() / 1000 - started);
      timerEl.textContent = clock(left);
      timerEl.classList.toggle('warn', left < 60);
      if (left <= 0) { clearInterval(iv); doSubmit(true); }
    };
    const iv = setInterval(tick, 1000);
    tick();
    window.addEventListener('hashchange', () => clearInterval(iv), { once: true });
  }

  draw();
  return root;
}

/* ================= speed-and-accuracy mode ================= */

function speedRunner({ attempt, questions }, proctor) {
  const top = attempt.speed_max_points;
  const floorPct = attempt.speed_floor_pct;
  const answers = {};
  let index = 0, submitted = false, locked = false, shownAt = 0, iv = null;

  const root = h('div', {});
  const body = h('div', {});
  const progressLabel = h('span', { class: 'lb-score' }, '1');

  const worth = (q, elapsedMs) => {
    const limit = q.seconds * 1000;
    const t = Math.max(0, Math.min(elapsedMs, limit));
    const floor = top * floorPct / 100;
    return Math.round(top - (top - floor) * (t / limit));
  };

  const stopTimer = () => { if (iv) { clearInterval(iv); iv = null; } };
  window.addEventListener('hashchange', stopTimer, { once: true });

  function lockIn(q, extra) {
    if (locked) return;
    locked = true;
    stopTimer();
    const ms = Math.round(performance.now() - shownAt);
    answers[q.id] = { ...(answers[q.id] || {}), ...extra, answered_ms: ms };
    put(`/api/attempts/${attempt.id}/answers`, {
      question_id: q.id,
      choice_id: answers[q.id].choice_id || null,
      text_answer: answers[q.id].text_answer || null,
      answered_ms: ms
    }).catch(() => { /* resent on submit */ });
    return ms;
  }

  function advance(delay = 850) {
    setTimeout(() => {
      if (index < questions.length - 1) { index += 1; draw(); window.scrollTo(0, 0); }
      else doSubmit(true);
    }, delay);
  }

  async function doSubmit(auto) {
    if (submitted) return;
    submitted = true;
    stopTimer();
    try {
      const payload = questions.map((q) => ({
        question_id: q.id,
        choice_id: (answers[q.id] || {}).choice_id || null,
        text_answer: (answers[q.id] || {}).text_answer || null,
        answered_ms: (answers[q.id] || {}).answered_ms ?? null
      }));
      await post(`/api/attempts/${attempt.id}/submit`, { answers: payload });
      if (proctor) proctor.stop();
      exitFullscreen();
      go(`#/result/${attempt.id}`);
    } catch (e) { submitted = false; bad(e.message); }
  }

  function draw() {
    const q = questions[index];
    locked = false;
    shownAt = performance.now();
    // Tell the server the question is on screen; it times the answer itself, so the
    // figure the browser reports is only a fallback.
    post(`/api/attempts/${attempt.id}/seen`, { question_id: q.id }).catch(() => {});

    const meter = h('i', { style: 'width:100%' });
    const secondsLeft = h('span', { class: 'timer' }, clock(q.seconds));
    const liveWorth = h('strong', {}, String(top));
    const feedback = h('div', { class: 'row tight', style: 'margin-top:12px;min-height:26px' });

    const card = h('div', { class: 'card qbox' },
      h('div', { class: 'row tight', style: 'margin-bottom:6px' },
        h('span', { class: 'badge' }, `Question ${index + 1} of ${questions.length}`),
        h('span', { class: 'badge live' }, '⚡ Worth ', liveWorth, ' now'),
        q.qtype === 'short' ? h('span', { class: 'badge' }, 'Short answer') : null),
      h('div', { class: 'prompt' }, q.prompt || ''),
      q.image_path ? questionImage(q.image_path) : null);

    if (q.qtype === 'short') {
      const input = h('input', {
        type: 'text', placeholder: 'Type your answer, then lock it in',
        style: 'margin-top:10px',
        oninput: () => { answers[q.id] = { ...(answers[q.id] || {}), text_answer: input.value }; }
      });
      const lockBtn = h('button', {
        class: 'btn primary', style: 'margin-top:10px',
        onclick: () => {
          const ms = lockIn(q, { text_answer: input.value });
          input.disabled = true; lockBtn.disabled = true;
          mount(feedback, h('span', { class: 'badge ok' },
            `Locked in at ${(ms / 1000).toFixed(1)}s · worth ${worth(q, ms)} points if correct`));
          advance();
        }
      }, 'Lock in answer');
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') lockBtn.click(); });
      card.append(input, lockBtn);
    } else {
      const list = h('div', { class: 'choices' });
      q.choices.forEach((c) => {
        list.append(choiceRow(q, c, false, (choice, row) => {
          const ms = lockIn(q, { choice_id: choice.id });
          [...list.children].forEach((el) => {
            el.classList.remove('sel');
            const input = el.querySelector('input');
            if (input) input.disabled = true;
          });
          row.classList.add('sel');
          mount(feedback, h('span', { class: 'badge ok' },
            `Answered in ${(ms / 1000).toFixed(1)}s · worth ${worth(q, ms)} points if correct`));
          advance();
        }, false));
      });
      card.append(list);
    }
    card.append(feedback);

    mount(body,
      h('div', { class: 'card pad', style: 'margin-bottom:14px;padding:12px 16px' },
        h('div', { class: 'row' },
          h('div', { style: 'flex:1;min-width:150px' },
            h('div', { class: 'sub', style: 'font-size:12px' }, 'Time on this question'),
            secondsLeft),
          h('div', { style: 'text-align:right' },
            h('div', { class: 'sub', style: 'font-size:12px' }, 'Question'), progressLabel)),
        h('div', { class: 'progress', style: 'margin-top:9px' }, meter)),
      card);

    const limitMs = q.seconds * 1000;
    iv = setInterval(() => {
      const elapsed = performance.now() - shownAt;
      const left = Math.max(0, limitMs - elapsed);
      meter.style.width = `${(left / limitMs) * 100}%`;
      meter.style.background = left / limitMs < 0.34 ? 'var(--danger)' : 'var(--brand)';
      secondsLeft.textContent = clock(left / 1000);
      secondsLeft.classList.toggle('warn', left < 5000);
      if (!locked) liveWorth.textContent = String(worth(q, elapsed));
      if (left <= 0) {
        stopTimer();
        if (!locked) {
          lockIn(q, {});
          mount(feedback, h('span', { class: 'badge bad' }, 'Time is up on this question.'));
          advance(600);
        }
      }
    }, 100);

    progressLabel.textContent = `${index + 1} / ${questions.length}`;
  }

  mount(root,
    attempt.proctor_enabled && proctor ? proctor.badge : null,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' }, h('h1', {}, attempt.title),
        h('p', { class: 'sub' },
          `Speed and accuracy — up to ${top} points a question, falling to `
          + `${Math.round(top * floorPct / 100)} by the buzzer. You cannot go back.`)),
      h('span', { class: 'badge live' }, '⚡ Speed mode')),
    body);

  draw();
  return root;
}
