import { get, post, put, del, state } from '../api.js';
import {
  h, mount, field, ok, bad, modal, confirmDialog, empty, loading, imgSrc, questionImage,
  money, pct, when, downloadJson, pickJsonFile, slug
} from '../ui.js';
import { route, go, isMaker } from '../app.js';
import { monitoringNotice, enterFullscreen } from '../proctor.js';

/* ---------------- cards ---------------- */
function accessBadge(q) {
  return q.access === 'paid'
    ? h('span', { class: 'badge paid' }, '🔒 ', money(q.price, q.currency))
    : h('span', { class: 'badge free' }, 'Free');
}

function quizCard(q, { manage = false } = {}) {
  const cover = h('div', { class: 'cover' },
    q.cover_path ? h('img', { src: imgSrc(q.cover_path), alt: '' })
                 : h('span', { class: 'ph' }, '📝'));
  return h('div', {
    class: 'card qcard', tabindex: '0', role: 'link',
    onclick: () => go(manage ? `#/edit/${q.id}` : `#/quiz/${q.id}`),
    onkeydown: (e) => { if (e.key === 'Enter') go(manage ? `#/edit/${q.id}` : `#/quiz/${q.id}`); }
  }, cover,
    h('div', { class: 'body' },
      h('h3', {}, q.title),
      h('div', { class: 'row tight' }, accessBadge(q),
        q.scoring_mode === 'speed' ? h('span', { class: 'badge live' }, '⚡ Speed') : null,
        q.proctor_enabled ? h('span', { class: 'badge pend' }, '👁 Monitored') : null,
        manage ? h('span', { class: 'badge ' + (q.status === 'published' ? 'live' : 'draft') },
          q.status === 'published' ? 'Published' : 'Draft') : null,
        q.has_access === false ? h('span', { class: 'badge pend' }, 'Locked') : null,
        q.payment_status === 'pending' ? h('span', { class: 'badge pend' }, 'Payment under review') : null),
      h('div', { class: 'meta' },
        `${q.question_count} question${q.question_count === 1 ? '' : 's'}`,
        q.time_limit_min ? ` · ${q.time_limit_min} min` : '',
        manage ? '' : ` · by ${q.owner_name}`),
      h('div', { class: 'meta' }, attemptsLine(q, manage)),
      q.best_pct !== null && q.best_pct !== undefined
        ? h('div', { class: 'meta' }, 'Your best: ', h('strong', {}, pct(q.best_pct))) : null));
}

/** "Attempts: 1 of 3 used" for a student, or the effective cap for a maker. */
function attemptsLine(q, manage) {
  if (!q.attempts_effective) return manage ? 'Unlimited attempts' : 'Unlimited attempts';
  if (manage) {
    const capped = q.platform_attempt_cap
      && q.attempts_effective < (q.attempts_allowed || Infinity);
    return `${q.attempts_effective} attempt${q.attempts_effective === 1 ? '' : 's'} allowed`
      + (capped ? ' (admin cap)' : '');
  }
  const used = q.attempts_used || 0;
  return `Attempts: ${Math.min(used, q.attempts_effective)} of ${q.attempts_effective} used`;
}

/* ---------------- catalogue ---------------- */
route('quizzes', async () => {
  const wrap = h('div', {}, loading('Loading quizzes…'));
  (async () => {
    const { quizzes } = await get('/api/quizzes');
    mount(wrap,
      h('div', { class: 'page-head' },
        h('div', { class: 'grow' }, h('h1', {}, 'Quizzes'),
          h('p', { class: 'sub' }, 'Published quizzes you can take right now.')),
        isMaker() ? h('a', { class: 'btn primary', href: '#/manage' }, 'My quizzes') : null),
      quizzes.length
        ? h('div', { class: 'grid' }, quizzes.map((q) => quizCard(q)))
        : empty('📭', 'No quizzes published yet',
            isMaker() ? 'Create one from “My quizzes”.' : 'Check back soon — your teachers will publish quizzes here.',
            isMaker() ? h('a', { class: 'btn primary', href: '#/manage' }, 'Go to my quizzes') : null));
  })().catch((e) => mount(wrap, empty('⚠️', 'Could not load quizzes', e.message)));
  return wrap;
});

/* ---------------- maker's own quizzes ---------------- */
route('manage', async () => {
  const wrap = h('div', {}, loading());
  const isCapped = state.user.role === 'maker';

  const load = async () => {
    const [{ quizzes }, quota] = await Promise.all([
      get('/api/quizzes?mine=1'),
      isCapped ? get('/api/quota') : Promise.resolve(null)
    ]);

    const newQuiz = async () => {
      if (quota && quota.at_limit) return slotsModal(quota, load);
      try {
        const r = await post('/api/quizzes', { title: 'Untitled quiz' });
        go(`#/edit/${r.id}`);
      } catch (e) {
        if (e.status === 402) slotsModal(await get('/api/quota'), load);
        else bad(e.message);
      }
    };

    mount(wrap,
      h('div', { class: 'page-head' },
        h('div', { class: 'grow' }, h('h1', {}, 'My quizzes'),
          h('p', { class: 'sub' }, 'Drafts are visible only to you until you publish them.')),
        h('div', { class: 'btn-row' },
          h('button', { class: 'btn', onclick: () => importQuizzes(load) }, '⬆ Import'),
          quizzes.length ? h('button', {
            class: 'btn',
            onclick: () => exportQuizzes('/api/quizzes/export?all=1', 'my-quizzes')
          }, '⬇ Export all') : null,
          h('button', { class: 'btn primary', onclick: newQuiz }, '+ New quiz'))),
      quota ? quotaStrip(quota, load) : null,
      quizzes.length
        ? h('div', { class: 'grid' }, quizzes.map((q) => quizCard(q, { manage: true })))
        : empty('✏️', 'No quizzes yet', 'Create your first quiz and add questions to it.'));
  };
  load().catch((e) => mount(wrap, empty('⚠️', 'Could not load your quizzes', e.message)));
  return wrap;
}, { maker: true });

/* ---------------- quiz slot allowance ---------------- */
function quotaStrip(quota, onDone) {
  if (!quota.limit) return null;                       // unlimited: say nothing
  const usedPct = Math.min(100, Math.round(100 * quota.used / quota.limit));
  const pending = quota.has_pending;
  return h('div', { class: 'card pad', style: 'margin-bottom:16px' },
    h('div', { class: 'row' },
      h('div', { style: 'flex:1;min-width:200px' },
        h('div', { class: 'row tight' },
          h('strong', {}, `${quota.used} of ${quota.limit} quiz slots used`),
          quota.at_limit ? h('span', { class: 'badge pend' }, 'Limit reached') : null,
          pending ? h('span', { class: 'badge pend' }, '⏳ Request under review') : null),
        h('div', { class: 'progress', style: 'margin-top:8px' },
          h('i', { style: `width:${usedPct}%;${quota.at_limit ? 'background:var(--warn)' : ''}` })),
        h('div', { class: 'hint' }, quota.at_limit
          ? 'Delete a quiz to free a slot, or buy more slots to keep creating.'
          : `Deleting a quiz frees its slot again.`)),
      pending ? null : h('button', {
        class: 'btn' + (quota.at_limit ? ' primary' : ''),
        onclick: () => slotsModal(quota, onDone)
      }, quota.at_limit ? 'Get more slots' : 'Buy more slots')));
}

export function slotsModal(quota, onDone) {
  const err = h('div', { class: 'err', hidden: true });
  const pending = quota.has_pending;
  const rejected = quota.last_request && quota.last_request.status === 'rejected';
  let receipt = null;
  const receiptName = h('span', { class: 'sub' }, 'No receipt attached');

  const packs = h('input', { type: 'number', name: 'packs', min: 1, max: 20, value: 1 });
  const total = h('strong', {}, money(quota.pack_price, quota.currency));
  packs.addEventListener('input', () => {
    const n = Math.max(1, Math.min(20, parseInt(packs.value || 1)));
    total.textContent = `${money(quota.pack_price * n, quota.currency)} for ${n * quota.pack_size} slots`;
  });

  const form = h('form', {}, err,
    field(`Packs (${quota.pack_size} quiz slots each)`, packs),
    h('p', { class: 'hint', style: 'margin-top:-6px' }, 'You pay ', total),
    field('Reference number', h('input', {
      type: 'text', name: 'reference_no', required: true, placeholder: 'e.g. 0123 4567 8910'
    }), 'The confirmation number from your transfer.'),
    h('label', { class: 'field' }, h('span', {}, 'Receipt screenshot (optional)'),
      h('div', { class: 'row tight' },
        h('button', {
          type: 'button', class: 'btn sm', onclick: async () => {
            const { pickImage } = await import('../ui.js');
            const d = await pickImage();
            if (d) { receipt = d; receiptName.textContent = 'Receipt attached ✓'; }
          }
        }, 'Choose image'), receiptName)),
    field('Note to the admin (optional)', h('textarea', { name: 'note', rows: 2 })));

  modal({
    title: 'More quiz slots', wide: true,
    body: h('div', {},
      h('p', { class: 'sub' },
        `You are using ${quota.used} of your ${quota.limit} slots. Each pack adds ${quota.pack_size} more for ${money(quota.pack_price, quota.currency)}. An admin approves your payment manually.`),
      rejected ? h('div', { class: 'err' },
        `Your last request was rejected: ${quota.last_request.reject_reason}`) : null,
      h('h3', {}, 'How to pay'),
      quota.instructions
        ? h('div', { class: 'instructions' }, quota.instructions)
        : h('div', { class: 'instructions' },
            'Your administrator has not added payment instructions yet. Please contact them directly.'),
      quota.qr_path ? questionImage(quota.qr_path, 'Payment QR code') : null,
      pending
        ? h('div', { class: 'instructions', style: 'margin-top:12px' },
            '⏳ You already have a request awaiting review. You will be notified when it is decided.')
        : h('div', { style: 'margin-top:16px' }, h('h3', {}, 'Then confirm your payment'), form)),
    actions: pending ? [{ label: 'Close' }] : [
      { label: 'Cancel' },
      {
        label: 'Submit for review', kind: 'primary', onClick: async () => {
          const data = Object.fromEntries(new FormData(form));
          if (!(data.reference_no || '').trim()) {
            err.textContent = 'Please enter your payment reference number.'; err.hidden = false;
            return false;
          }
          try {
            await post('/api/quota/requests', { ...data, receipt_path: receipt });
            ok('Submitted. You will be notified once an admin approves it.');
            if (onDone) onDone();
          } catch (e) { err.textContent = e.message; err.hidden = false; return false; }
        }
      }]
  });
}

/* ---------------- quiz detail ---------------- */
route('quiz/:id', async (id) => {
  const wrap = h('div', {}, loading());
  const load = async () => {
    const { quiz } = await get(`/api/quizzes/${id}`);
    const locked = !quiz.has_access;
    const attemptsLeft = quiz.attempts_left;          // null when unlimited
    const begin = async (consented = false) => {
      try {
        const started = await post(`/api/quizzes/${id}/attempts`);
        if (consented && started.attempt) {
          // record the acceptance against the attempt it belongs to
          await post(`/api/attempts/${started.attempt.id}/event`, { kind: 'consent' })
            .catch(() => {});
        }
        go(`#/take/${id}`);
      } catch (e) { bad(e.message); }
    };
    const startBtn = h('button', {
      class: 'btn primary', disabled: locked || attemptsLeft === 0,
      onclick: () => {
        if (!quiz.proctor_enabled) return begin();
        modal({
          title: '👁 This exam is monitored', wide: true,
          body: monitoringNotice(quiz),
          actions: [{ label: 'Not now' }, {
            label: 'I understand — start the exam', kind: 'primary',
            onClick: async () => {
              // must happen inside the click, or the browser refuses fullscreen
              if (quiz.proctor_require_fullscreen) await enterFullscreen();
              await begin(true);
            }
          }]
        });
      }
    }, attemptsLeft === 0 ? 'No attempts left' : 'Start quiz');

    mount(wrap,
      h('div', { class: 'page-head' },
        h('div', { class: 'grow' },
          h('h1', {}, quiz.title),
          h('div', { class: 'row tight' }, accessBadge(quiz),
            quiz.scoring_mode === 'speed'
              ? h('span', { class: 'badge live' },
                  `⚡ Speed · up to ${quiz.speed_max_points} pts a question`) : null,
            h('span', { class: 'badge' }, `${quiz.question_count} questions`),
            quiz.time_limit_min ? h('span', { class: 'badge' }, `${quiz.time_limit_min} min`) : null,
            quiz.scoring_mode === 'speed'
              ? h('span', { class: 'badge' }, `${quiz.question_seconds}s per question`) : null,
            quiz.proctor_enabled
              ? h('span', { class: 'badge pend' }, quiz.proctor_max_warnings
                  ? `👁 Monitored · ${quiz.proctor_max_warnings} warnings`
                  : '👁 Monitored') : null,
            h('span', { class: 'badge' }, `Pass mark ${quiz.pass_mark}%`),
            h('span', { class: 'badge' }, quiz.attempts_effective
              ? `Attempts: ${Math.min(quiz.attempts_used || 0, quiz.attempts_effective)} of ${quiz.attempts_effective} used`
              : 'Unlimited attempts')),
          h('p', { class: 'sub', style: 'margin-top:8px' }, `Created by ${quiz.owner_name}`)),
        h('div', { class: 'btn-row' },
          h('a', { class: 'btn', href: `#/board/quiz/${id}` }, '🏆 Leaderboard'),
          isMaker() ? h('a', { class: 'btn', href: `#/analytics/${id}` }, '📊 Analytics') : null,
          isMaker() && quiz.proctor_enabled
            ? h('a', { class: 'btn', href: `#/proctor/${id}` }, '👁 Screen log') : null,
          quiz.editable ? h('a', { class: 'btn', href: `#/edit/${id}` }, 'Edit') : null,
          locked ? h('button', { class: 'btn primary', onclick: () => checkout(quiz, load) }, '🔒 Unlock this quiz')
                 : startBtn)),
      quiz.cover_path ? questionImage(quiz.cover_path, 'Quiz cover') : null,
      quiz.description ? h('div', { class: 'card pad' }, h('p', { style: 'margin:0;white-space:pre-wrap' }, quiz.description)) : null,
      locked ? h('div', { class: 'card pad', style: 'margin-top:14px' },
        h('h3', {}, '🔒 This quiz is paid'),
        h('p', { class: 'sub' }, quiz.payment_status === 'pending'
          ? 'Your payment is waiting for the quiz maker to review it. You will get a notification when it is approved.'
          : `Unlock it for ${money(quiz.price, quiz.currency)} — the quiz maker verifies your payment manually.`),
        quiz.payment_status !== 'pending'
          ? h('button', { class: 'btn primary', onclick: () => checkout(quiz, load) }, 'View payment instructions')
          : null) : null,
      !locked && attemptsLeft !== null && attemptsLeft !== undefined
        ? h('p', { class: 'sub', style: 'margin-top:14px' },
            attemptsLeft === 0
              ? 'You have used every attempt at this quiz.'
              : `${attemptsLeft} of ${quiz.attempts_effective} attempt(s) remaining.`
              + (quiz.platform_attempt_cap
                 && quiz.attempts_effective === quiz.platform_attempt_cap
                 && (quiz.attempts_allowed === 0
                     || quiz.attempts_allowed > quiz.platform_attempt_cap)
                   ? ' This quiz is capped by your administrator.' : '')) : null);
  };
  load().catch((e) => mount(wrap, empty('⚠️', 'Could not load this quiz', e.message)));
  return wrap;
});

/* ---------------- payment modal ---------------- */
export async function checkout(quiz, onDone) {
  const info = await get(`/api/payments/checkout/${quiz.id}`);
  const s = info.settings || {};
  const last = info.request;
  const err = h('div', { class: 'err', hidden: true });
  let receipt = null;
  const receiptName = h('span', { class: 'sub' }, 'No receipt attached');
  const form = h('form', { id: 'payform' }, err,
    field('Reference number', h('input', { type: 'text', name: 'reference_no', required: true, placeholder: 'e.g. 0123 4567 8910' }),
      'The confirmation number from your transfer.'),
    field('Amount paid', h('input', { type: 'number', name: 'amount', step: '0.01', value: quiz.price })),
    h('label', { class: 'field' }, h('span', {}, 'Receipt screenshot (optional)'),
      h('div', { class: 'row tight' },
        h('button', {
          type: 'button', class: 'btn sm', onclick: async () => {
            const { pickImage } = await import('../ui.js');
            const d = await pickImage();
            if (d) { receipt = d; receiptName.textContent = 'Receipt attached ✓'; }
          }
        }, 'Choose image'), receiptName)),
    field('Note to the quiz maker (optional)', h('textarea', { name: 'note', rows: 2 })));

  modal({
    title: `Unlock “${quiz.title}”`, wide: true,
    body: h('div', {},
      h('div', { class: 'row', style: 'margin-bottom:12px' },
        h('span', { class: 'badge paid' }, money(quiz.price, quiz.currency)),
        h('span', { class: 'sub' }, 'Payment is verified manually by the quiz maker.')),
      h('h3', {}, 'How to pay'),
      s.instructions
        ? h('div', { class: 'instructions' }, s.instructions)
        : h('div', { class: 'instructions' }, 'The quiz maker has not added payment instructions yet. Please contact them directly.'),
      s.qr_path ? questionImage(s.qr_path, 'Payment QR code') : null,
      last && last.status === 'rejected'
        ? h('div', { class: 'err', style: 'margin-top:12px' }, `Your last submission was rejected: ${last.reject_reason}`) : null,
      last && last.status === 'pending'
        ? h('div', { class: 'instructions', style: 'margin-top:12px' }, '⏳ You already have a payment under review for this quiz.')
        : h('div', { style: 'margin-top:16px' }, h('h3', {}, 'Then confirm your payment'), form)),
    actions: last && last.status === 'pending' ? [{ label: 'Close' }] : [
      { label: 'Cancel' },
      {
        label: 'Submit for review', kind: 'primary', onClick: async () => {
          const data = Object.fromEntries(new FormData(form));
          if (!(data.reference_no || '').trim()) {
            err.textContent = 'Please enter your payment reference number.'; err.hidden = false; return false;
          }
          try {
            await post(`/api/payments/checkout/${quiz.id}`, { ...data, receipt_path: receipt });
            ok('Submitted. You will be notified once it is approved.');
            if (onDone) onDone();
          } catch (e) { err.textContent = e.message; err.hidden = false; return false; }
        }
      }]
  });
}


/* ---------------- import / export ---------------- */

export async function exportQuizzes(url, basename) {
  try {
    const doc = await get(url);
    const count = (doc.quizzes || []).length;
    downloadJson(`${slug(basename)}.json`, doc);
    ok(`Exported ${count} quiz${count === 1 ? '' : 'zes'}.`);
  } catch (e) { bad(e.message); }
}

export async function importQuizzes(onDone) {
  let picked;
  try { picked = await pickJsonFile(); }
  catch (e) { return bad(e.message); }
  if (!picked) return;

  const doc = picked.data;
  const list = doc && Array.isArray(doc.quizzes) ? doc.quizzes
    : (doc && doc.questions ? [doc] : null);
  if (!list || !list.length) {
    return bad(`${picked.name} does not contain any quizzes.`);
  }

  modal({
    title: 'Import quizzes',
    body: h('div', {},
      h('p', { class: 'sub' }, `From ${picked.name}`),
      h('div', { class: 'card pad', style: 'padding:12px' },
        list.slice(0, 12).map((q) => h('div', { class: 'row tight', style: 'padding:3px 0' },
          h('strong', {}, q.title || '(untitled)'),
          h('span', { class: 'sub' },
            `${(q.questions || []).length} question${(q.questions || []).length === 1 ? '' : 's'}`))),
        list.length > 12 ? h('div', { class: 'sub' }, `…and ${list.length - 12} more`) : null),
      h('p', { class: 'hint' },
        'Imported quizzes arrive as drafts owned by you, so you can review them before publishing. Each one uses a quiz slot. Payment instructions and student results are never carried over.')),
    actions: [{ label: 'Cancel' }, {
      label: `Import ${list.length} quiz${list.length === 1 ? '' : 'zes'}`, kind: 'primary',
      onClick: async () => {
        try {
          const r = await post('/api/quizzes/import', { document: doc });
          ok(`Imported ${r.imported} quiz${r.imported === 1 ? '' : 'zes'} as drafts.`);
          if (r.skipped && r.skipped.length) {
            bad(`No quiz slots left for: ${r.skipped.join(', ')}`);
          }
          if (onDone) onDone();
        } catch (e) { bad(e.message); return false; }
      }
    }]
  });
}
