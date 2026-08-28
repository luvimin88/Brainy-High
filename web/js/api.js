// Thin fetch wrapper: JSON in, JSON out, CSRF header, friendly errors.
export const state = { user: null, csrf: null, boot: null };

function csrfFromCookie() {
  const m = document.cookie.match(/(?:^|;\s*)qcsrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export async function api(path, { method = 'GET', body } = {}) {
  const opts = { method, headers: {}, credentials: 'same-origin' };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.headers['X-CSRF-Token'] = state.csrf || csrfFromCookie() || '';
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new Error('Cannot reach the server. Is it still running?');
  }
  let data = {};
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const err = new Error(data.error || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const get = (p) => api(p);
export const post = (p, body) => api(p, { method: 'POST', body: body || {} });
export const put = (p, body) => api(p, { method: 'PUT', body: body || {} });
export const patch = (p, body) => api(p, { method: 'PATCH', body: body || {} });
export const del = (p) => api(p, { method: 'DELETE' });
