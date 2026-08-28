import { get, put, del, post, state } from '../api.js';
import {
  h, mount, field, ok, bad, modal, confirmDialog, loading, pickImage, imgSrc,
  questionImage, choiceThumb, empty, pct
} from '../ui.js';
import { route, go } from '../app.js';
import { exportQuizzes } from './catalog.js';

const TYPE_LABEL = { mcq: 'Multiple choice', tf: 'True / False', short: 'Short answer' };

route('edit/:id', async (id) => {
  const wrap = h('div', {}, loading('Opening editor…'));
  const { quiz } = await get(`/api/quizzes/${id}`);
  if (!quiz.editable) { bad('You cannot edit that quiz.'); go('#/quizzes'); return wrap; }
  const model = normalise(quiz);
  mount(wrap, editorView(model));
  return wrap;
});

function normalise(quiz) {
  return {
    id: quiz.id, title: quiz.title, description: quiz.description || '',
    cover_path: quiz.cover_path, status: quiz.status, access: quiz.access,
    price: quiz.price || 0, currency: quiz.currency || 'PHP',
    time_limit_min: quiz.time_limit_min, attempts_allowed: quiz.attempts_allowed,
    shuffle_questions: !!quiz.shuffle_questions, shuffle_choices: !!quiz.shuffle_choices,
    show_answers: !!quiz.show_answers, one_per_page: !!quiz.one_per_page,
    pass_mark: quiz.pass_mark,
    scoring_mode: quiz.scoring_mode || 'points',
    speed_max_points: quiz.speed_max_points || 1000,
    speed_floor_pct: quiz.speed_floor_pct === undefined ? 50 : quiz.speed_floor_pct,
    question_seconds: quiz.question_seconds || 20,
    proctor_enabled: !!quiz.proctor_enabled,
    proctor_max_warnings: quiz.proctor_max_warnings === undefined ? 3 : quiz.proctor_max_warnings,
    proctor_require_fullscreen: quiz.proctor_require_fullscreen !== false,
    platform_attempt_cap: quiz.platform_attempt_cap || 0,
    attempts_effective: quiz.attempts_effective || 0,
    questions: (quiz.questions || []).map((q) => ({
      id: q.id, qtype: q.qtype, prompt: q.prompt || '', image_path: q.image_path,
      points: q.points || 1, explanation: q.explanation || '',
      case_sensitive: !!q.case_sensitive, ignore_ws: q.ignore_ws !== false,
      accepted_answers: q.accepted_answers || [],
      seconds: q.seconds || null,
      choices: (q.choices || []).map((c) => ({
        id: c.id, text: c.text || '', image_path: c.image_path, is_correct: !!c.is_correct
      }))
    }))
  };
}

function blankQuestion(qtype) {
  const base = { qtype, prompt: '', image_path: null, points: 1, explanation: '',
    case_sensitive: false, ignore_ws: true, accepted_answers: [], seconds: null, choices: [] };
  if (qtype === 'mcq') {
    base.choices = [{ text: '', image_path: null, is_correct: true },
                    { text: '', image_path: null, is_correct: false }];
  } else if (qtype === 'tf') {
    base.choices = [{ text: 'True', image_path: null, is_correct: true },
                    { text: 'False', image_path: null, is_correct: false }];
  }
  return base;
}

function editorView(model) {
  const root = h('div', {});
  const flag = h('span', { class: 'saveflag' }, 'All changes saved');
  let dirty = false, saving = false, debounce = null;

  const markDirty = () => {
    dirty = true;
    flag.textContent = 'Unsaved changes…';
    clearTimeout(debounce);
    debounce = setTimeout(() => save({ silent: true }), 1500);
  };

  async function save({ silent = false, status } = {}) {
    if (saving) return;
    saving = true;
    flag.textContent = 'Saving…';
    try {
      const payload = { ...model, questions: model.questions };
      if (status) payload.status = status;
      const res = await put(`/api/quizzes/${model.id}`, payload);
      // adopt server-assigned ids so the next save updates instead of duplicating
      res.quiz.questions.forEach((sq, i) => {
        if (!model.questions[i]) return;
        model.questions[i].id = sq.id;
        model.questions[i].image_path = sq.image_path;
        (sq.choices || []).forEach((sc, j) => {
          if (model.questions[i].choices[j]) {
            model.questions[i].choices[j].id = sc.id;
            model.questions[i].choices[j].image_path = sc.image_path;
          }
        });
      });
      model.cover_path = res.quiz.cover_path;
      if (status) { model.status = status; ok(status === 'published' ? 'Quiz published.' : 'Moved back to draft.'); }
      dirty = false;
      flag.textContent = 'All changes saved';
      if (!silent && !status) ok('Saved.');
      if (status) redraw();
    } catch (e) {
      flag.textContent = 'Not saved';
      bad(e.message);
      throw e;
    } finally { saving = false; }
  }

  const timer = setInterval(() => { if (dirty) save({ silent: true }); }, 20000);
  window.addEventListener('hashchange', () => clearInterval(timer), { once: true });
  window.addEventListener('beforeunload', (e) => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });

  function redraw() { mount(root, head(), settings(), questionList(), tail()); }

  /* ---------- header ---------- */
  function head() {
    return h('div', { class: 'page-head' },
      h('div', { class: 'grow' },
        h('input', {
          type: 'text', value: model.title, 'aria-label': 'Quiz title',
          style: 'font-size:1.35rem;font-weight:700;border:none;background:transparent;padding:4px 0',
          oninput: (e) => { model.title = e.target.value; markDirty(); }
        }),
        h('div', { class: 'row tight' },
          h('span', { class: 'badge ' + (model.status === 'published' ? 'live' : 'draft') },
            model.status === 'published' ? 'Published' : 'Draft'),
          flag)),
      h('div', { class: 'btn-row' },
        h('button', { class: 'btn', onclick: () => previewQuiz(model) }, 'Preview'),
        h('button', {
          class: 'btn', title: 'Download this quiz as a JSON file, images included',
          onclick: async () => {
            if (dirty) await save({ silent: true });
            exportQuizzes(`/api/quizzes/${model.id}/export`, model.title);
          }
        }, '⬇ Export'),
        h('a', { class: 'btn', href: `#/analytics/${model.id}` }, 'Analytics'),
        h('button', { class: 'btn', onclick: () => save({}) }, 'Save'),
        model.status === 'published'
          ? h('button', { class: 'btn', onclick: () => save({ status: 'draft' }) }, 'Unpublish')
          : h('button', { class: 'btn primary', onclick: () => save({ status: 'published' }) }, 'Publish'),
        h('button', {
          class: 'btn danger', onclick: async () => {
            if (await confirmDialog('Delete this quiz?',
              'Every question, image, attempt and result for this quiz will be permanently removed.',
              { danger: true, confirmLabel: 'Delete quiz' })) {
              await del(`/api/quizzes/${model.id}`); ok('Quiz deleted.'); go('#/manage');
            }
          }
        }, 'Delete')));
  }

  /* ---------- settings ---------- */
  function settings() {
    const speed = model.scoring_mode === 'speed';
    const coverBox = h('div', { class: 'row tight' });
    const drawCover = () => mount(coverBox,
      model.cover_path ? h('img', { src: imgSrc(model.cover_path), alt: '',
        style: 'width:120px;height:68px;object-fit:cover;border-radius:8px;border:1px solid var(--border)' }) : null,
      h('button', {
        class: 'btn sm', onclick: async () => {
          const d = await pickImage(); if (d) { model.cover_path = d; markDirty(); drawCover(); }
        }
      }, model.cover_path ? 'Replace cover' : 'Add cover image'),
      model.cover_path ? h('button', {
        class: 'btn sm ghost', onclick: () => { model.cover_path = null; markDirty(); drawCover(); }
      }, 'Remove') : null);
    drawCover();

    const priceRow = h('div', { hidden: model.access !== 'paid' },
      field('Price', h('input', {
        type: 'number', step: '0.01', value: model.price,
        oninput: (e) => { model.price = parseFloat(e.target.value || 0); markDirty(); }
      })),
      h('button', { class: 'btn sm', onclick: () => paymentModal(model) }, 'Edit payment instructions'));

    return h('details', { class: 'card pad', style: 'margin-bottom:16px' },
      h('summary', { style: 'cursor:pointer;font-weight:600' }, 'Quiz settings'),
      h('div', { style: 'margin-top:14px;display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(220px,1fr))' },
        h('div', {},
          field('Description', h('textarea', {
            rows: 3, value: model.description,
            oninput: (e) => { model.description = e.target.value; markDirty(); }
          })),
          h('label', { class: 'field' }, h('span', {}, 'Cover image'), coverBox)),
        h('div', {},
          field('Access', h('select', {
            onchange: (e) => { model.access = e.target.value; priceRow.hidden = e.target.value !== 'paid'; markDirty(); }
          }, h('option', { value: 'free', selected: model.access === 'free' }, 'Free for everyone'),
             h('option', { value: 'paid', selected: model.access === 'paid' }, 'Paid — students must be approved'))),
          priceRow,
          speed ? null : field('Time limit (minutes, blank for none)', h('input', {
            type: 'number', min: 1, value: model.time_limit_min || '',
            oninput: (e) => { model.time_limit_min = e.target.value ? parseInt(e.target.value) : null; markDirty(); }
          })),
          field('Attempts allowed (0 = unlimited)', h('input', {
            type: 'number', min: 0, value: model.attempts_allowed,
            oninput: (e) => { model.attempts_allowed = parseInt(e.target.value || 0); markDirty(); }
          }), model.platform_attempt_cap
            ? `Your administrator caps every quiz at ${model.platform_attempt_cap} attempts. A lower number here still applies; a higher one has no effect.`
            : null)),
        h('div', {},
          field('Pass mark %', h('input', {
            type: 'number', min: 0, max: 100, value: model.pass_mark,
            oninput: (e) => { model.pass_mark = parseInt(e.target.value || 0); markDirty(); }
          })),
          toggle('Shuffle questions', 'shuffle_questions'),
          toggle('Shuffle choices', 'shuffle_choices'),
          toggle('Show correct answers after submitting', 'show_answers'),
          speed ? null : toggle('One question per page', 'one_per_page')),
        scoringPanel(), proctorPanel()));

    function toggle(label, key) {
      return h('label', { class: 'check' },
        h('input', {
          type: 'checkbox', checked: model[key],
          onchange: (e) => { model[key] = e.target.checked; markDirty(); }
        }), label);
    }

    function proctorPanel() {
      const on = model.proctor_enabled;
      const limit = model.proctor_max_warnings;
      return h('div', { style: 'grid-column:1/-1' },
        h('fieldset', {},
          h('legend', {}, 'Screen monitoring'),
          h('label', { class: 'check' }, h('input', {
            type: 'checkbox', checked: on,
            onchange: (e) => { model.proctor_enabled = e.target.checked; markDirty(); redraw(); }
          }), h('span', {}, h('strong', {}, 'Monitor this exam'),
            h('div', { class: 'hint' },
              'Records when a student switches tab, window or app, and warns them. Students are told before they start.'))),
          on ? h('div', { class: 'row', style: 'align-items:flex-start;gap:18px;margin-top:10px' },
            h('div', { style: 'flex:1;min-width:220px' },
              field('Times they may leave the screen', h('input', {
                type: 'number', min: 0, max: 50, value: limit,
                oninput: (e) => {
                  model.proctor_max_warnings = Math.max(0, parseInt(e.target.value || 0));
                  markDirty(); redraw();
                }
              }), limit
                ? `${Math.max(0, limit - 1)} warning${limit - 1 === 1 ? '' : 's'}, then the exam submits itself on leave number ${limit}.`
                : 'Set 0 to log everything without ever ending an exam.'),
              h('label', { class: 'check' }, h('input', {
                type: 'checkbox', checked: model.proctor_require_fullscreen,
                onchange: (e) => {
                  model.proctor_require_fullscreen = e.target.checked; markDirty(); redraw();
                }
              }), 'Require fullscreen (leaving it counts)')),
            h('div', { style: 'flex:1;min-width:230px' },
              h('div', { class: 'instructions', style: 'font-size:13px' },
                h('strong', {}, 'What this can and cannot see'),
                h('div', { style: 'margin-top:6px' },
                  'It sees this tab losing focus, being hidden, and leaving fullscreen. '
                  + 'It cannot see a second monitor’s contents, a phone, or another app that never takes focus. '
                  + 'Treat the log as evidence, not proof.')),
              h('a', { class: 'btn sm', style: 'margin-top:10px',
                       href: `#/proctor/${model.id}` }, '📋 View the screen log'))) : null));
    }

    function scoringPanel() {
      const top = model.speed_max_points, floor = Math.round(top * model.speed_floor_pct / 100);
      return h('div', { style: 'grid-column:1/-1' },
        h('fieldset', {},
          h('legend', {}, 'Scoring mode'),
          h('div', { class: 'row', style: 'align-items:flex-start;gap:18px' },
            h('div', { style: 'flex:1;min-width:230px' },
              h('label', { class: 'check' }, h('input', {
                type: 'radio', name: 'scoring', checked: !speed,
                onchange: () => { model.scoring_mode = 'points'; markDirty(); redraw(); }
              }), h('span', {}, h('strong', {}, 'Actual points'),
                h('div', { class: 'hint' },
                  'Each question is worth the points you set on it. Time does not affect the score.'))),
              h('label', { class: 'check' }, h('input', {
                type: 'radio', name: 'scoring', checked: speed,
                onchange: () => { model.scoring_mode = 'speed'; markDirty(); redraw(); }
              }), h('span', {}, h('strong', {}, 'Speed and accuracy'),
                h('div', { class: 'hint' },
                  'Every question is worth the same maximum, and the value falls the longer a student takes. Wrong answers score nothing.')))),
            speed ? h('div', { style: 'flex:1;min-width:230px' },
              field('Points for an instant answer', h('input', {
                type: 'number', min: 1, max: 100000, value: model.speed_max_points,
                oninput: (e) => {
                  model.speed_max_points = Math.max(1, parseInt(e.target.value || 1000));
                  markDirty(); redraw();
                }
              })),
              field('Points still earned at the buzzer (%)', h('input', {
                type: 'number', min: 0, max: 100, value: model.speed_floor_pct,
                oninput: (e) => {
                  model.speed_floor_pct = Math.max(0, Math.min(100, parseInt(e.target.value || 0)));
                  markDirty(); redraw();
                }
              })),
              field('Seconds per question', h('input', {
                type: 'number', min: 3, max: 600, value: model.question_seconds,
                oninput: (e) => {
                  model.question_seconds = Math.max(3, parseInt(e.target.value || 20));
                  markDirty(); redraw();
                }
              }), 'Any question can override this individually.'),
              h('div', { class: 'instructions', style: 'font-size:13px' },
                `Answer instantly: ${top} points. `,
                `Answer at ${model.question_seconds}s: ${floor} points. `,
                'In between it falls in a straight line.'),
              h('p', { class: 'hint' },
                'Speed mode runs one question at a time with its own countdown, so the overall time limit does not apply.')) : null)));
    }
  }

  /* ---------- questions ---------- */
  function questionList() {
    const list = h('div', {});
    const draw = () => {
      mount(list, model.questions.length
        ? model.questions.map((q, i) => questionEditor(q, i))
        : empty('❓', 'No questions yet', 'Add your first question below.'));
    };
    function questionEditor(q, index) {
      const body = h('div', { class: 'body' });
      const card = h('div', { class: 'editor-q', draggable: 'true' },
        h('div', { class: 'head' },
          h('span', { class: 'handle', title: 'Drag to reorder' }, '⠿'),
          h('strong', {}, `Q${index + 1}`),
          h('span', { class: 'badge' }, TYPE_LABEL[q.qtype]),
          h('span', { class: 'spacer' }),
          h('button', { class: 'btn ghost sm', title: 'Move up', disabled: index === 0,
            onclick: () => { move(index, -1); } }, '↑'),
          h('button', { class: 'btn ghost sm', title: 'Move down', disabled: index === model.questions.length - 1,
            onclick: () => { move(index, 1); } }, '↓'),
          h('button', { class: 'btn ghost sm', title: 'Duplicate',
            onclick: () => {
              const copy = JSON.parse(JSON.stringify(q));
              delete copy.id; (copy.choices || []).forEach((c) => delete c.id);
              model.questions.splice(index + 1, 0, copy); markDirty(); draw();
            } }, '⧉'),
          h('button', { class: 'btn ghost sm', title: 'Delete',
            onclick: async () => {
              if (await confirmDialog('Delete this question?',
                'Any past answers to it are removed too.', { danger: true, confirmLabel: 'Delete' })) {
                model.questions.splice(index, 1); markDirty(); draw();
              }
            } }, '🗑'),
        ), body);

      card.addEventListener('dragstart', (e) => {
        e.dataTransfer.setData('text/plain', String(index)); card.classList.add('drag');
      });
      card.addEventListener('dragend', () => card.classList.remove('drag'));
      card.addEventListener('dragover', (e) => e.preventDefault());
      card.addEventListener('drop', (e) => {
        e.preventDefault();
        const from = parseInt(e.dataTransfer.getData('text/plain'));
        if (isNaN(from) || from === index) return;
        const [item] = model.questions.splice(from, 1);
        model.questions.splice(index, 0, item);
        markDirty(); draw();
      });

      const imageRow = h('div', { class: 'row tight' });
      const drawImage = () => mount(imageRow,
        q.image_path ? questionImage(q.image_path) : null,
        h('button', {
          class: 'btn sm', onclick: async () => {
            const d = await pickImage(); if (d) { q.image_path = d; markDirty(); drawImage(); }
          }
        }, q.image_path ? 'Replace image' : '🖼 Add image'),
        q.image_path ? h('button', {
          class: 'btn sm ghost', onclick: () => { q.image_path = null; markDirty(); drawImage(); }
        }, 'Remove') : null);
      drawImage();

      mount(body,
        field('Question', h('textarea', {
          rows: 2, value: q.prompt, placeholder: 'Type the question…',
          oninput: (e) => { q.prompt = e.target.value; markDirty(); }
        })),
        imageRow,
        q.qtype === 'short' ? shortEditor(q) : choicesEditor(q),
        h('div', { class: 'row', style: 'margin-top:12px' },
          model.scoring_mode === 'speed'
            ? h('label', { class: 'field', style: 'width:150px;margin:0' },
                h('span', {}, 'Seconds'),
                h('input', {
                  type: 'number', min: 3, max: 600, value: q.seconds || '',
                  placeholder: model.question_seconds,
                  oninput: (e) => {
                    q.seconds = e.target.value ? Math.max(3, parseInt(e.target.value)) : null;
                    markDirty();
                  }
                }))
            : h('label', { class: 'field', style: 'width:110px;margin:0' }, h('span', {}, 'Points'),
                h('input', {
                  type: 'number', min: 0, step: '0.5', value: q.points,
                  oninput: (e) => { q.points = parseFloat(e.target.value || 1); markDirty(); }
                })),
          h('label', { class: 'field', style: 'flex:1;margin:0' }, h('span', {}, 'Explanation shown after grading (optional)'),
            h('input', {
              type: 'text', value: q.explanation,
              oninput: (e) => { q.explanation = e.target.value; markDirty(); }
            }))));
      return card;
    }

    function move(i, delta) {
      const j = i + delta;
      if (j < 0 || j >= model.questions.length) return;
      const [item] = model.questions.splice(i, 1);
      model.questions.splice(j, 0, item);
      markDirty(); draw();
    }

    function choicesEditor(q) {
      const box = h('div', {});
      const draw2 = () => {
        mount(box, h('span', { class: 'sub', style: 'font-size:13px;font-weight:600' },
          'Choices — select the correct one'),
          q.choices.map((c, ci) => {
            const thumbRow = h('div', { class: 'row tight' });
            const drawThumb = () => mount(thumbRow,
              c.image_path ? choiceThumb(c.image_path) : null,
              h('button', {
                class: 'btn sm ghost', title: 'Image for this choice',
                onclick: async () => { const d = await pickImage(); if (d) { c.image_path = d; markDirty(); drawThumb(); } }
              }, c.image_path ? 'Replace' : '🖼'),
              c.image_path ? h('button', {
                class: 'btn sm ghost', title: 'Remove this image',
                onclick: () => { c.image_path = null; markDirty(); drawThumb(); }
              }, '✕ image') : null);
            drawThumb();
            return h('div', { class: 'row', style: 'margin:9px 0;align-items:center' },
              h('input', {
                type: 'radio', name: 'correct-' + (q.id || Math.random()), checked: c.is_correct,
                title: 'Mark as the correct answer', style: 'accent-color:var(--brand);width:17px;height:17px',
                onchange: () => { q.choices.forEach((x) => { x.is_correct = false; }); c.is_correct = true; markDirty(); }
              }),
              h('input', {
                type: 'text', value: c.text, placeholder: `Choice ${ci + 1}`, style: 'flex:1;min-width:140px',
                disabled: q.qtype === 'tf',
                oninput: (e) => { c.text = e.target.value; markDirty(); }
              }),
              q.qtype === 'mcq' ? thumbRow : null,
              q.qtype === 'mcq' && q.choices.length > 2 ? h('button', {
                class: 'btn sm ghost', title: 'Remove this choice',
                onclick: () => { q.choices.splice(ci, 1); markDirty(); draw2(); }
              }, '🗑') : null);
          }),
          q.qtype === 'mcq' && q.choices.length < 8 ? h('button', {
            class: 'btn sm', onclick: () => {
              q.choices.push({ text: '', image_path: null, is_correct: false }); markDirty(); draw2();
            }
          }, '+ Add choice') : null);
      };
      draw2();
      return box;
    }

    function shortEditor(q) {
      const chips = h('div', { class: 'row tight', style: 'margin:6px 0' });
      const drawChips = () => mount(chips, q.accepted_answers.length
        ? q.accepted_answers.map((a, ai) => h('span', { class: 'chip' }, a,
            h('button', { title: 'Remove', onclick: () => { q.accepted_answers.splice(ai, 1); markDirty(); drawChips(); } }, '✕')))
        : h('span', { class: 'sub' }, 'No accepted answers yet — anything a student types will go to your review queue.'));
      drawChips();
      const input = h('input', { type: 'text', placeholder: 'Type an accepted answer and press Enter' });
      input.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        const v = input.value.trim();
        if (v && !q.accepted_answers.includes(v)) { q.accepted_answers.push(v); markDirty(); drawChips(); }
        input.value = '';
      });
      return h('fieldset', {}, h('legend', {}, 'Accepted answers'), chips, input,
        h('div', { class: 'hint' }, 'Anything that does not match goes to Grading for you to mark by hand.'),
        h('div', { class: 'row tight', style: 'margin-top:8px' },
          h('label', { class: 'check' }, h('input', {
            type: 'checkbox', checked: q.case_sensitive,
            onchange: (e) => { q.case_sensitive = e.target.checked; markDirty(); }
          }), 'Case sensitive'),
          h('label', { class: 'check' }, h('input', {
            type: 'checkbox', checked: q.ignore_ws,
            onchange: (e) => { q.ignore_ws = e.target.checked; markDirty(); }
          }), 'Ignore extra spacing')));
    }

    draw();
    return list;
  }

  function tail() {
    return h('div', { class: 'card pad', style: 'margin-top:6px' },
      h('strong', {}, 'Add a question'),
      h('div', { class: 'btn-row', style: 'margin-top:9px' },
        ['mcq', 'tf', 'short'].map((t) => h('button', {
          class: 'btn', onclick: () => {
            model.questions.push(blankQuestion(t)); markDirty(); redraw();
            setTimeout(() => window.scrollTo(0, document.body.scrollHeight), 30);
          }
        }, '+ ' + TYPE_LABEL[t]))));
  }

  redraw();
  return root;
}

/* ---------------- student-eye preview ---------------- */
function previewQuiz(model) {
  const body = h('div', {}, model.questions.length ? model.questions.map((q, i) =>
    h('div', { class: 'card pad', style: 'margin-bottom:12px' },
      h('div', { class: 'prompt' }, `${i + 1}. ${q.prompt || '(no text)'}`),
      q.image_path ? questionImage(q.image_path) : null,
      q.qtype === 'short'
        ? h('input', { type: 'text', placeholder: 'Student types their answer here', disabled: true })
        : h('div', { class: 'choices' }, q.choices.map((c) =>
            h('div', { class: 'choice' }, h('input', { type: 'radio', disabled: true }),
              choiceThumb(c.image_path), h('span', { class: 'ctext' }, c.text || '(no text)'))))))
    : h('p', { class: 'sub' }, 'Add a question to see the preview.'));
  modal({ title: 'Preview — this is what students see', body, wide: true, actions: [{ label: 'Close' }] });
}

/* ---------------- payment instructions ---------------- */
export async function paymentModal(model) {
  const scoped = model && model.id ? `?quiz_id=${model.id}` : '';
  const { settings } = await get('/api/payments/settings' + scoped);
  let qr = settings.qr_path;
  const qrBox = h('div', { class: 'row tight' });
  const drawQr = () => mount(qrBox,
    qr ? h('img', { src: imgSrc(qr), alt: '', style: 'width:110px;height:110px;object-fit:contain;border:1px solid var(--border);border-radius:8px' }) : null,
    h('button', {
      class: 'btn sm', type: 'button', onclick: async () => {
        const d = await pickImage(); if (d) { qr = d; drawQr(); }
      }
    }, qr ? 'Replace QR / screenshot' : 'Add QR / screenshot'),
    qr ? h('button', { class: 'btn sm ghost', type: 'button', onclick: () => { qr = null; drawQr(); } }, 'Remove') : null);
  drawQr();
  const ta = h('textarea', {
    rows: 7, value: settings.instructions || '',
    placeholder: 'GCash: 0917 123 4567 (Juan D.)\nBank: BPI 1234-5678-90\n\nSend the reference number after paying.'
  });
  modal({
    title: 'Payment instructions', wide: true,
    body: h('div', {},
      h('p', { class: 'sub' }, model && model.id
        ? 'Students see this exactly as you type it when they tap the lock on this quiz.'
        : 'Your account default — used by any paid quiz that has no instructions of its own.'),
      field('Instructions', ta),
      h('label', { class: 'field' }, h('span', {}, 'QR code or screenshot (optional)'), qrBox)),
    actions: [{ label: 'Cancel' }, {
      label: 'Save instructions', kind: 'primary', onClick: async () => {
        await put('/api/payments/settings',
          { quiz_id: (model && model.id) || null, instructions: ta.value, qr_path: qr });
        ok('Payment instructions saved.');
      }
    }]
  });
}

/* ---------------- analytics ---------------- */
route('analytics/:id', async (id) => {
  const wrap = h('div', {}, loading());
  const [{ quiz }, a] = await Promise.all([get(`/api/quizzes/${id}`), get(`/api/quizzes/${id}/analytics`)]);
  mount(wrap,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' }, h('h1', {}, 'Analytics'), h('p', { class: 'sub' }, quiz.title)),
      h('div', { class: 'btn-row' },
        quiz.proctor_enabled ? h('a', { class: 'btn', href: `#/proctor/${id}` }, '👁 Screen log') : null,
        h('a', { class: 'btn', href: `#/edit/${id}` }, 'Back to editor'))),
    h('div', { class: 'grid', style: 'margin-bottom:16px' },
      stat('Attempts', a.attempts), stat('Average score', pct(a.avg_pct)),
      stat('Pass rate', a.pass_rate === null ? '—' : pct(a.pass_rate))),
    a.questions.length ? h('div', { class: 'table-wrap' },
      h('table', {}, h('thead', {}, h('tr', {},
        h('th', {}, '#'), h('th', {}, 'Question'), h('th', {}, 'Type'),
        h('th', {}, 'Answered'), h('th', {}, 'Correct'))),
        h('tbody', {}, a.questions.map((q, i) => h('tr', {},
          h('td', {}, i + 1), h('td', {}, q.prompt), h('td', {}, TYPE_LABEL[q.qtype]),
          h('td', {}, q.answered),
          h('td', {}, q.correct_pct === null ? '—' : pct(q.correct_pct)))))))
      : empty('📊', 'No attempts yet', 'Analytics appear once students start taking this quiz.'));
  return wrap;
}, { maker: true });

function stat(label, value) {
  return h('div', { class: 'card pad' },
    h('div', { class: 'sub' }, label),
    h('div', { style: 'font-size:1.8rem;font-weight:800;letter-spacing:-.02em' }, value));
}
