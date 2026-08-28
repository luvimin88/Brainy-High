import { get, put, post, state } from '../api.js';
import {
  h, mount, field, ok, bad, modal, loading, empty, imgSrc, pickImage, lightbox, money, when
} from '../ui.js';
import { route, refreshUser } from '../app.js';

route('settings', async () => {
  const root = h('div', {});
  const panel = h('div', {}, loading());
  let tab = 'platform';

  const tabs = h('div', { class: 'tabs' },
    tabBtn('platform', '⚙️ Platform settings'),
    tabBtn('requests', '📬 Slot requests'));

  function tabBtn(key, label) {
    return h('button', {
      class: tab === key ? 'active' : '', dataset: { k: key },
      onclick: () => {
        tab = key;
        [...tabs.children].forEach((b) => b.classList.toggle('active', b.dataset.k === key));
        load();
      }
    }, label);
  }

  async function load() {
    mount(panel, loading());
    if (tab === 'platform') mount(panel, await platformForm());
    else mount(panel, await requestList());
  }

  /* ---------------- platform settings ---------------- */
  async function platformForm() {
    const { settings } = await get('/api/settings');
    let qr = settings.qr_path;
    const err = h('div', { class: 'err', hidden: true });

    const qrBox = h('div', { class: 'row tight' });
    const drawQr = () => mount(qrBox,
      qr ? h('img', {
        src: imgSrc(qr), alt: '', onclick: () => lightbox(imgSrc(qr)),
        style: 'width:104px;height:104px;object-fit:contain;border:1px solid var(--border);border-radius:8px;cursor:zoom-in'
      }) : null,
      h('button', {
        type: 'button', class: 'btn sm',
        onclick: async () => { const d = await pickImage(); if (d) { qr = d; drawQr(); } }
      }, qr ? 'Replace QR' : 'Add QR / screenshot'),
      qr ? h('button', { type: 'button', class: 'btn sm ghost', onclick: () => { qr = null; drawQr(); } }, 'Remove') : null);
    drawQr();

    const form = h('form', {}, err,
      h('div', { class: 'grid' },
        h('div', { class: 'card pad' },
          h('h3', {}, 'Quiz Maker allowance'),
          h('p', { class: 'sub' },
            'How many quizzes a teacher may hold before they have to pay for more. Deleting a quiz frees a slot. Set 0 for no limit at all.'),
          field('Quizzes included by default', h('input', {
            type: 'number', name: 'maker_quiz_limit', min: 0, value: settings.maker_quiz_limit
          }), 'Applies to every Quiz Maker who has no personal limit set on their account.'),
          field('Quizzes per paid pack', h('input', {
            type: 'number', name: 'slot_pack_size', min: 1, value: settings.slot_pack_size
          })),
          field(`Price per pack (${state.boot.currency})`, h('input', {
            type: 'number', name: 'slot_pack_price', min: 0, step: '0.01', value: settings.slot_pack_price
          }))),
        h('div', { class: 'card pad' },
          h('h3', {}, 'Attempts per quiz'),
          h('p', { class: 'sub' },
            'The most times any student may take a single quiz. Quiz makers can set a stricter number on their own quizzes, but never a looser one.'),
          field('Maximum attempts per quiz', h('input', {
            type: 'number', name: 'max_attempts_per_quiz', min: 0, value: settings.max_attempts_per_quiz
          }), 'Set 0 to remove the ceiling and let each quiz decide for itself.'),
          h('p', { class: 'hint' },
            'Every quiz card shows students how many of their attempts they have used.')),
        h('div', { class: 'card pad' },
          h('h3', {}, 'How teachers pay you'),
          h('p', { class: 'sub' },
            'Shown to a Quiz Maker when they run out of slots. Write it exactly as you want them to read it.'),
          field('Payment instructions', h('textarea', {
            name: 'quota_instructions', rows: 7, value: settings.quota_instructions || '',
            placeholder: 'GCash: 0917 123 4567 (School Admin)\nBank: BPI 1234-5678-90\n\nSend the reference number after paying.'
          })),
          h('label', { class: 'field' }, h('span', {}, 'QR code or screenshot (optional)'), qrBox)),
        h('div', { class: 'card pad' },
          h('h3', {}, 'Sign-in help'),
          h('p', { class: 'sub' },
            'After three failed sign-in attempts, users are shown this address and offered a ready-written email. Leave it blank to hide the help panel entirely.'),
          field('Support email address', h('input', {
            type: 'email', name: 'support_email', value: settings.support_email || '',
            placeholder: 'admin@yourschool.edu'
          }), 'Requests arrive in this inbox, sent from the person’s own email account.'),
          field('Extra note (optional)', h('textarea', {
            name: 'support_note', rows: 3, value: settings.support_note || '',
            placeholder: 'Office hours 8am–4pm. Include your full name and section.'
          }), 'Shown under the address on the help panel.'))),
      h('div', { class: 'btn-row', style: 'margin-top:14px' },
        h('button', { class: 'btn primary', type: 'submit' }, 'Save settings')));

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      err.hidden = true;
      const body = Object.fromEntries(new FormData(form));
      body.qr_path = qr;
      try { await put('/api/settings', body); await refreshUser(); ok('Settings saved.'); }
      catch (ex) { err.textContent = ex.message; err.hidden = false; }
    });
    return form;
  }

  /* ---------------- slot requests ---------------- */
  async function requestList(status = 'pending') {
    const box = h('div', {});
    const statusTabs = h('div', { class: 'row tight', style: 'margin-bottom:12px' },
      ['pending', 'approved', 'rejected'].map((s) => h('button', {
        class: 'btn sm' + (s === status ? ' primary' : ''),
        onclick: async () => mount(panel, await requestList(s))
      }, s[0].toUpperCase() + s.slice(1))));

    const { requests } = await get('/api/quota/requests?status=' + status);
    if (!requests.length) {
      mount(box, statusTabs, empty('📬', `No ${status} requests`,
        status === 'pending'
          ? 'When a teacher runs out of quiz slots and pays, their request lands here.' : null));
      return box;
    }
    mount(box, statusTabs, h('div', { class: 'table-wrap' },
      h('table', {}, h('thead', {}, h('tr', {},
        h('th', {}, 'Teacher'), h('th', {}, 'Now'), h('th', {}, 'Asking for'),
        h('th', {}, 'Reference'), h('th', {}, 'Amount'), h('th', {}, 'Sent'), h('th', {}, ''))),
        h('tbody', {}, requests.map((r) => h('tr', {},
          h('td', {}, h('strong', {}, r.display_name), h('div', { class: 'lb-sub' }, r.email)),
          h('td', {}, `${r.quizzes_owned} / ${r.current_limit || '∞'}`),
          h('td', {}, r.status === 'approved'
            ? h('span', { class: 'badge ok' }, `+${r.slots_granted} granted`)
            : `+${r.packs * r.pack_size} (${r.packs} pack${r.packs === 1 ? '' : 's'})`),
          h('td', {}, h('code', {}, r.reference_no),
            r.note ? h('div', { class: 'lb-sub' }, r.note) : null),
          h('td', {}, money(r.amount, state.boot.currency)),
          h('td', {}, when(r.created_at)),
          h('td', {}, h('div', { class: 'btn-row' },
            r.receipt_path ? h('button', {
              class: 'btn sm', onclick: () => lightbox(imgSrc(r.receipt_path))
            }, 'Receipt') : null,
            r.status === 'pending' ? h('button', {
              class: 'btn primary sm', onclick: () => approve(r)
            }, 'Approve') : null,
            r.status === 'pending' ? h('button', {
              class: 'btn danger sm', onclick: () => reject(r)
            }, 'Reject') : null,
            r.status === 'rejected' ? h('span', { class: 'sub' }, r.reject_reason) : null))))))));
    return box;
  }

  function approve(r) {
    const slots = h('input', { type: 'number', min: 0, value: r.packs * r.pack_size });
    modal({
      title: `Approve ${r.display_name}`,
      body: h('div', {},
        h('p', { class: 'sub' },
          `They currently hold ${r.quizzes_owned} quizzes with a limit of ${r.current_limit}. Approving raises that limit.`),
        field('Slots to add', slots, 'Change this if you agreed on a different number.')),
      actions: [{ label: 'Cancel' }, {
        label: 'Approve', kind: 'primary', onClick: async () => {
          await post(`/api/quota/requests/${r.id}`, { action: 'approve', slots: slots.value });
          ok('Approved — their limit has been raised.');
          mount(panel, await requestList());
        }
      }]
    });
  }

  function reject(r) {
    const reason = h('textarea', { rows: 3, placeholder: 'e.g. Reference number not found' });
    modal({
      title: `Reject this request?`,
      body: h('div', {}, h('p', { class: 'sub' },
        `${r.display_name} will see this reason and can submit again.`), reason),
      actions: [{ label: 'Cancel' }, {
        label: 'Reject', kind: 'danger', onClick: async () => {
          await post(`/api/quota/requests/${r.id}`, { action: 'reject', reason: reason.value });
          ok('Request rejected.');
          mount(panel, await requestList());
        }
      }]
    });
  }

  mount(root,
    h('div', { class: 'page-head' }, h('div', { class: 'grow' },
      h('h1', {}, 'Settings'),
      h('p', { class: 'sub' },
        'Quiz allowances for teachers, how they pay for more, and where locked-out users should write.'))),
    tabs, panel);
  load().catch((e) => mount(panel, h('div', { class: 'card pad' }, e.message)));
  return root;
}, { staff: true });
