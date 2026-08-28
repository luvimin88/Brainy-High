// Screen monitoring for proctored attempts.
//
// What a browser can actually see: its own tab losing focus, being hidden, and
// leaving fullscreen — plus copy/paste and right-click inside the page. What it
// cannot see: a second monitor's contents, another device, or an app that never
// steals focus. This is deterrence and an evidence trail, not supervision, and the
// UI says so to the student before they begin.
import { post } from './api.js';
import { h, mount } from './ui.js';

export function attachProctor({ attemptId, attempt, onTerminate }) {
  const enabled = attempt.proctor_enabled;
  const limit = attempt.proctor_max_warnings || 0;
  const needsFullscreen = attempt.proctor_require_fullscreen;
  let violations = attempt.violations || 0;
  let awayAt = null;          // one timestamp for blur + hidden together
  let stopped = false;
  const cleanups = [];

  const overlay = h('div', { class: 'proctor-overlay', hidden: true });
  const badge = h('div', { class: 'proctor-badge', hidden: !enabled });
  if (enabled) document.body.append(overlay);

  function paintBadge() {
    if (!enabled) return;
    const left = limit ? Math.max(0, limit - violations) : null;
    mount(badge,
      h('span', { class: 'dotlive' }),
      h('span', {}, limit
        ? `Monitored · ${violations} of ${limit} warnings used`
        : 'Monitored · warnings are logged'));
    badge.classList.toggle('hot', limit > 0 && violations >= limit - 1);
  }

  async function report(kind, detail = '', awayMs = null) {
    if (!enabled || stopped) return null;
    try {
      const state = await post(`/api/attempts/${attemptId}/event`,
        { kind, detail, away_ms: awayMs });
      if (typeof state.violations === 'number') violations = state.violations;
      paintBadge();
      if (state.terminated) { stopped = true; showTerminated(); return state; }
      if (state.counted) showWarning(detail, awayMs);
      return state;
    } catch { return null; }
  }

  /* ---------- the visible consequences ---------- */

  function showWarning(detail, awayMs) {
    const left = limit ? limit - violations : null;
    const last = left === 1;
    mount(overlay, h('div', { class: 'proctor-card' + (last ? ' last' : '') },
      h('div', { class: 'proctor-ico' }, last ? '🚨' : '⚠️'),
      h('h2', {}, limit ? `Warning ${violations} of ${limit}` : 'Recorded'),
      h('p', {}, detail === 'fullscreen'
        ? 'You left fullscreen. This has been recorded.'
        : `You left the exam screen${awayMs ? ` for ${Math.round(awayMs / 1000)} seconds` : ''}. This has been recorded.`),
      limit ? h('p', { class: 'proctor-strong' }, last
        ? 'One more and your exam will be submitted automatically.'
        : `${left} warning${left === 1 ? '' : 's'} left before your exam is submitted automatically.`) : null,
      h('button', {
        class: 'btn primary', onclick: async () => {
          overlay.hidden = true;
          if (needsFullscreen) await enterFullscreen();
        }
      }, 'Return to the exam')));
    overlay.hidden = false;
  }

  function showTerminated() {
    mount(overlay, h('div', { class: 'proctor-card last' },
      h('div', { class: 'proctor-ico' }, '🛑'),
      h('h2', {}, 'Exam submitted'),
      h('p', {}, `You left the exam screen ${violations} times, which is the limit set for this quiz.`),
      h('p', { class: 'proctor-strong' }, 'Your answers so far have been submitted and graded.'),
      h('button', { class: 'btn primary', onclick: () => { overlay.hidden = true; onTerminate(); } },
        'See my result')));
    overlay.hidden = false;
    setTimeout(() => { if (!overlay.hidden) { overlay.hidden = true; onTerminate(); } }, 6000);
  }

  /* ---------- listeners ---------- */

  function leave(reason) {
    if (awayAt !== null) return;                    // blur and hidden are one event
    awayAt = Date.now();
    // keepalive so a student who never comes back still leaves a trace
    post(`/api/attempts/${attemptId}/event`, { kind: 'left', detail: reason }).catch(() => {});
  }

  function comeBack(reason) {
    if (awayAt === null) return;
    const ms = Date.now() - awayAt;
    awayAt = null;
    report('away', reason, ms);
  }

  function on(target, type, fn, opts) {
    target.addEventListener(type, fn, opts);
    cleanups.push(() => target.removeEventListener(type, fn, opts));
  }

  if (enabled) {
    on(document, 'visibilitychange', () => {
      if (document.hidden) leave('tab hidden'); else comeBack('tab hidden');
    });
    on(window, 'blur', () => leave('window lost focus'));
    on(window, 'focus', () => comeBack('window lost focus'));
    on(document, 'fullscreenchange', () => {
      if (document.fullscreenElement) report('fullscreen_enter');
      else if (needsFullscreen) report('fullscreen_exit', 'fullscreen');
    });
    on(document, 'copy', () => report('copy'));
    on(document, 'paste', () => report('paste'));
    on(document, 'contextmenu', () => report('contextmenu'));
    paintBadge();
    detectSecondScreen();
  }

  async function detectSecondScreen() {
    try {
      if (window.screen && 'isExtended' in window.screen && window.screen.isExtended) {
        report('second_screen', `${window.screen.width}x${window.screen.height}`);
      }
    } catch { /* not supported outside Chromium, and that is fine */ }
  }

  return {
    badge,
    get violations() { return violations; },
    consent: () => report('consent'),
    stop: () => { stopped = true; cleanups.forEach((fn) => fn()); overlay.remove(); },
  };
}

/* ---------- fullscreen helpers ---------- */

export async function enterFullscreen() {
  const el = document.documentElement;
  try {
    if (!document.fullscreenElement && el.requestFullscreen) {
      await el.requestFullscreen({ navigationUI: 'hide' });
      return true;
    }
  } catch { /* the browser or the user said no; the exam still runs */ }
  return !!document.fullscreenElement;
}

export function exitFullscreen() {
  try { if (document.fullscreenElement) document.exitFullscreen(); } catch { /* ignore */ }
}

/** The notice a student must accept before a monitored exam begins. */
export function monitoringNotice(quiz) {
  const limit = quiz.proctor_max_warnings || 0;
  return h('div', {},
    h('p', {}, 'This exam is monitored. While it is open, the app records when you:'),
    h('ul', {},
      h('li', {}, 'switch to another tab, window or app'),
      h('li', {}, 'minimise the window or lock the screen'),
      quiz.proctor_require_fullscreen ? h('li', {}, 'leave fullscreen') : null,
      h('li', {}, 'copy, paste or right-click (recorded, but these do not count as warnings)')),
    limit
      ? h('p', { class: 'proctor-strong' },
          `You may leave the exam screen ${limit - 1} time${limit - 1 === 1 ? '' : 's'} with a warning. `
          + `On leaving a ${ordinal(limit)} time your exam is submitted automatically and graded as it stands.`)
      : h('p', { class: 'proctor-strong' },
          'Leaving is recorded for your teacher, but will not end your exam.'),
    quiz.proctor_require_fullscreen
      ? h('p', {}, 'Starting will put your browser into fullscreen.') : null,
    h('p', { class: 'hint' },
      'Your teacher sees a log of these events with your result. Nothing outside this page is '
      + 'recorded — the app cannot see your other windows, your screen contents or your camera.'));
}

function ordinal(n) {
  const s = ['th', 'st', 'nd', 'rd'], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}
