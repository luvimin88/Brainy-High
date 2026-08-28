import { get, post } from '../api.js';
import { h, mount, ok, bad, modal, loading, empty, money, when, imgSrc, lightbox } from '../ui.js';
import { route } from '../app.js';
import { paymentModal } from './editor.js';

route('payments', async () => {
  const root = h('div', {});
  const box = h('div', {}, loading());
  let status = 'pending';

  const tabs = h('div', { class: 'tabs' },
    ...['pending', 'approved', 'rejected'].map((s) => h('button', {
      class: s === status ? 'active' : '', dataset: { k: s },
      onclick: (e) => {
        status = s;
        [...tabs.children].forEach((b) => b.classList.toggle('active', b.dataset.k === s));
        load();
      }
    }, s[0].toUpperCase() + s.slice(1))));

  async function load() {
    mount(box, loading());
    const { requests } = await get('/api/payments/requests?status=' + status);
    if (!requests.length) {
      mount(box, empty('💳', `No ${status} payments`,
        status === 'pending' ? 'Payment submissions from students land here for you to verify.' : null));
      return;
    }
    mount(box, h('div', { class: 'table-wrap' },
      h('table', {}, h('thead', {}, h('tr', {},
        h('th', {}, 'Student'), h('th', {}, 'Quiz'), h('th', {}, 'Reference'),
        h('th', {}, 'Amount'), h('th', {}, 'Submitted'), h('th', {}, ''))),
        h('tbody', {}, requests.map((r) => h('tr', {},
          h('td', {}, h('strong', {}, r.display_name),
            h('div', { class: 'lb-sub' }, r.email + (r.grade_level ? ' · ' + r.grade_level : ''))),
          h('td', {}, r.quiz_title),
          h('td', {}, h('code', {}, r.reference_no),
            r.note ? h('div', { class: 'lb-sub' }, r.note) : null),
          h('td', {}, money(r.amount, r.currency)),
          h('td', {}, when(r.created_at)),
          h('td', {}, h('div', { class: 'btn-row' },
            r.receipt_path ? h('button', {
              class: 'btn sm', onclick: () => lightbox(imgSrc(r.receipt_path))
            }, 'Receipt') : null,
            status === 'pending' ? h('button', {
              class: 'btn primary sm', onclick: () => review(r, 'approve')
            }, 'Approve') : null,
            status === 'pending' ? h('button', {
              class: 'btn danger sm', onclick: () => review(r, 'reject')
            }, 'Reject') : null,
            status === 'rejected' ? h('span', { class: 'sub' }, r.reject_reason) : null))))))));
  }

  function review(r, action) {
    if (action === 'approve') {
      post(`/api/payments/requests/${r.id}`, { action })
        .then(() => { ok(`${r.display_name} now has access to “${r.quiz_title}”.`); load(); })
        .catch((e) => bad(e.message));
      return;
    }
    const reason = h('textarea', { rows: 3, placeholder: 'e.g. Reference number not found in our records' });
    modal({
      title: 'Reject this payment?',
      body: h('div', {}, h('p', { class: 'sub' },
        `${r.display_name} will see this reason and can submit again.`), reason),
      actions: [{ label: 'Cancel' }, {
        label: 'Reject payment', kind: 'danger', onClick: async () => {
          await post(`/api/payments/requests/${r.id}`, { action: 'reject', reason: reason.value });
          ok('Payment rejected.'); load();
        }
      }]
    });
  }

  mount(root,
    h('div', { class: 'page-head' },
      h('div', { class: 'grow' }, h('h1', {}, 'Payments'),
        h('p', { class: 'sub' },
          'Students pay you directly and submit their reference number here. Approving grants access to that quiz.')),
      h('button', {
        class: 'btn', onclick: () => paymentModal({ id: null })
      }, 'Default instructions')),
    tabs, box);
  load().catch((e) => mount(root, h('div', { class: 'card pad' }, e.message)));
  return root;
}, { maker: true });
