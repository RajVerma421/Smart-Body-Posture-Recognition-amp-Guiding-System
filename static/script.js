'use strict';

const byId = (id) => document.getElementById(id);

const ui = {
  title: byId('status-title'),
  message: byId('status-message'),
  action: byId('action-text'),
  scoreValue: byId('score-value'),
  scoreBar: byId('score-bar'),
  scoreRing: byId('score-ring'),
  statusIcon: byId('status-icon'),
  statusPanel: byId('status-panel'),
  video: byId('video'),
  browserVideo: byId('camera-video'),
  overlayCanvas: byId('overlay-canvas'),
  hostBadge: byId('host-badge'),
  cameraIdle: byId('camera-idle'),
  detectionBadge: byId('detection-badge'),
  detectionText: byId('detection-text'),
  cameraError: byId('camera-error'),
  cameraErrorText: byId('camera-error-text'),
  serviceText: byId('service-text'),
  servicePill: byId('service-pill'),
  livePill: byId('live-pill'),
  livePillText: byId('live-pill-text'),
  fps: byId('fps'),
  updatedAt: byId('updated-at'),
  startBtn: byId('start-btn'),
  heroStartBtn: byId('hero-start-btn'),
  idleStartBtn: byId('idle-start-btn'),
  demoBtn: byId('demo-btn'),
  heroDemoBtn: byId('hero-demo-btn'),
  stopBtn: byId('stop-btn'),
  retryBtn: byId('retry-btn'),
  metricHead: byId('metric-head'),
  metricShoulder: byId('metric-shoulder'),
  metricTorso: byId('metric-torso'),
  barHead: byId('bar-head'),
  barShoulder: byId('bar-shoulder'),
  barTorso: byId('bar-torso'),
  activityState: byId('activity-state'),
  activityExplanation: byId('activity-explanation'),
  stages: [1, 2, 3, 4].map((n) => byId(`stage-${n}`)),
  welcomeModal: byId('welcome-modal'),
  guideBtn: byId('guide-btn'),
  tipsGuideBtn: byId('tips-guide-btn'),
  modalClose: byId('modal-close'),
  modalStartBtn: byId('modal-start-btn'),
  modalDemoBtn: byId('modal-demo-btn'),
  modalSkipBtn: byId('modal-skip-btn'),
  themeBtn: byId('theme-btn'),
  focusBtn: byId('focus-btn'),
  scenarioChip: byId('scenario-chip'),
  confidenceBar: byId('confidence-bar'),
  confidenceText: byId('confidence-text'),
  toast: byId('toast'),
};

const FALLBACK_THRESHOLDS = {
  head_offset: 0.20,
  shoulder_tilt: 0.14,
  torso_lean: 0.26,
};
const SEEN_KEY = 'postureguide.guide.seen';
const THEME_KEY = 'postureguide.theme';
const FOCUS_KEY = 'postureguide.focus';
let busy = false;
let toastTimer = 0;
let engine = null;

function showToast(text) {
  ui.toast.textContent = text;
  ui.toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ui.toast.classList.remove('show'), 2400);
}

function applyTheme(theme) {
  const dark = theme === 'dark';
  document.body.dataset.theme = dark ? 'dark' : 'light';
  ui.themeBtn.textContent = dark ? '☀' : '◐';
  ui.themeBtn.setAttribute('aria-pressed', String(dark));
  ui.themeBtn.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
}

function initTheme() {
  let saved = '';
  try { saved = localStorage.getItem(THEME_KEY) || ''; } catch (_) { /* storage may be disabled */ }
  const prefersDark = typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches;
  applyTheme(saved || (prefersDark ? 'dark' : 'light'));
}

function toggleTheme() {
  const next = document.body.dataset.theme === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  try { localStorage.setItem(THEME_KEY, next); } catch (_) { /* ignore */ }
  showToast(next === 'dark' ? 'Dark theme enabled.' : 'Light theme enabled.');
}

function applyFocus(on, announce = false) {
  document.body.classList.toggle('focus-mode', on);
  ui.focusBtn.setAttribute('aria-pressed', String(on));
  ui.focusBtn.innerHTML = on
    ? '<span aria-hidden="true">⤡</span><span>Exit focus</span>'
    : '<span aria-hidden="true">⤢</span><span>Focus mode</span>';
  ui.focusBtn.title = on ? 'Exit presentation focus mode (F)' : 'Presentation focus mode (F)';
  if (announce) showToast(on ? 'Focus mode on — dashboard only.' : 'Focus mode off.');
}

function initFocus() {
  let saved = '';
  try { saved = localStorage.getItem(FOCUS_KEY) || ''; } catch (_) { /* ignore */ }
  applyFocus(saved === '1', false);
}

function toggleFocus() {
  const next = !document.body.classList.contains('focus-mode');
  applyFocus(next, true);
  try { localStorage.setItem(FOCUS_KEY, next ? '1' : '0'); } catch (_) { /* ignore */ }
}

async function api(url, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch(url, { cache: 'no-store', ...options, signal: controller.signal });
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

function showError(text) {
  ui.cameraErrorText.textContent = text;
  ui.cameraError.classList.remove('hidden');
}

function hideError() {
  ui.cameraError.classList.add('hidden');
}

function setVideoActive(active) {
  const hosted = engine && engine.kind === 'browser';
  if (active) {
    if (hosted) {
      ui.video.hidden = true;
      ui.video.removeAttribute('src');
      ui.browserVideo.hidden = false;
      ui.overlayCanvas.hidden = false;
    } else {
      ui.browserVideo.hidden = true;
      ui.overlayCanvas.hidden = true;
      ui.video.hidden = false;
      ui.video.src = `${ui.video.dataset.feed}?t=${Date.now()}`;
    }
    ui.cameraIdle.classList.add('hidden');
    hideError();
  } else {
    ui.video.hidden = true;
    ui.video.removeAttribute('src');
    ui.browserVideo.hidden = true;
    ui.overlayCanvas.hidden = true;
    ui.cameraIdle.classList.remove('hidden');
    ui.detectionBadge.classList.add('hidden');
    hideError();
  }
}

function setMetric(label, bar, value, threshold) {
  const valid = typeof value === 'number' && Number.isFinite(value);
  if (!valid) {
    label.textContent = '—';
    label.className = '';
    bar.style.width = '0%';
    bar.className = '';
    return;
  }
  const aligned = value <= threshold;
  label.textContent = aligned ? 'OK' : 'Fix';
  label.className = aligned ? 'metric-ok' : 'metric-warn';
  bar.style.width = `${Math.min(100, (value / threshold) * 50)}%`;
  bar.className = aligned ? 'bar-ok' : 'bar-warn';
  label.title = `Alignment ratio ${value.toFixed(3)} (comfort limit ${threshold})`;
}

function explain(data) {
  const running = Boolean(data.running);
  const mode = data.mode || 'idle';
  const detected = Boolean(data.detected);

  if (!running) {
    return {
      state: 'Waiting to start',
      text: 'Press Start live guidance. As the app works, each of the four steps above will light up.',
    };
  }
  if (data.state === 'starting') {
    return { state: 'Starting…', text: 'Step 1: Opening the camera and loading the body-point model (only needed on first run).' };
  }
  if (mode === 'demo') {
    return {
      state: 'Demo running',
      text: `Demo mode (${data.scenario || 'example posture'}): the same checks run on example body points so you can see the guidance without a webcam.`,
    };
  }
  if (!detected) {
    return {
      state: 'Looking for you',
      text: 'Step 2: The camera is on, but we cannot see a body yet. Move closer, face the camera, and keep your head and shoulders in view.',
    };
  }
  if (data.checked) {
    const confidence = Number(data.confidence);
    const detail = Number.isFinite(confidence) ? ` Confidence ${Math.round(confidence * 100)}%.` : '';
    const local = engine && engine.kind === 'browser'
      ? ' Processing happens in this browser tab — nothing is uploaded.'
      : '';
    return {
      state: 'Analyzing posture',
      text: `Steps 3–4: ${data.landmarks || 33} body points found. We compared head, shoulders and the visible upper back with the comfort limits, then showed the tip on the right.${detail}${local}`,
    };
  }
  return {
    state: 'Checking posture',
    text: 'Step 3: Body points found, but the view is not clear enough for a reliable check yet. Move closer and face the camera.',
  };
}

function updatePipeline(data) {
  const running = Boolean(data.running);
  const detected = Boolean(data.detected);
  const checked = Boolean(data.checked);
  const active = [running, detected, detected && checked, checked];

  ui.stages.forEach((stage, index) => {
    stage.dataset.state = active[index] ? 'active' : 'idle';
  });

  const info = explain(data);
  ui.activityState.textContent = info.state;
  ui.activityExplanation.textContent = info.text;

  if (data.detected) {
    ui.detectionText.textContent = `${data.landmarks || 33} body points found`;
    ui.detectionBadge.dataset.tone = 'found';
    ui.detectionBadge.classList.remove('hidden');
  } else if (running) {
    ui.detectionText.textContent = 'Looking for you…';
    ui.detectionBadge.dataset.tone = 'searching';
    ui.detectionBadge.classList.remove('hidden');
  } else {
    ui.detectionBadge.classList.add('hidden');
  }
}

function updateAction(data) {
  const status = data.status || 'Waiting';
  const message = data.message || '';
  let advice = 'Sit where your head and shoulders can be seen by the laptop camera.';
  if (status === 'Good posture') {
    advice = 'Keep this position. Relax your shoulders and take a short movement break every 30–60 minutes.';
  } else if (status === 'Posture needs attention') {
    advice = message.split(' • ')[0] || message;
  } else if (status === 'Not detected') {
    advice = 'Move into view so we can find your head and shoulders.';
  } else if (status === 'Adjust position' || !data.checked) {
    advice = 'Move closer so your head and shoulders are clearly visible.';
  } else if (data.mode === 'demo') {
    advice = 'Watch the example on the video — the tip changes as the demo posture changes.';
  }
  if (data.mode === 'demo') {
    const label = data.scenario ? `Demo (${data.scenario})` : 'Demo';
    advice = `${label}: ${advice}`;
  }
  ui.action.textContent = advice;
}

function updateControls(data) {
  const running = Boolean(data.running);
  const mode = data.mode || 'idle';
  const idle = !running;

  [ui.startBtn, ui.heroStartBtn, ui.idleStartBtn].forEach((btn) => {
    btn.disabled = busy || (running && mode === 'live');
  });
  [ui.demoBtn, ui.heroDemoBtn].forEach((btn) => {
    btn.disabled = busy || (running && mode === 'demo');
  });
  ui.stopBtn.disabled = busy || idle;

  const tone = mode === 'demo' ? 'demo' : running ? 'live' : 'idle';
  ui.livePill.dataset.tone = tone;
  ui.livePillText.textContent = mode === 'demo' ? 'DEMO' : running ? 'LIVE' : 'OFF';
  ui.servicePill.dataset.tone = running ? 'live' : 'idle';
  ui.serviceText.textContent = running
    ? engine && engine.kind === 'browser' ? 'Running in browser' : 'Service online'
    : 'Ready';
  ui.fps.textContent = running && data.fps ? `${data.fps} fps` : '— fps';

  if (mode === 'demo' && data.scenario) {
    ui.scenarioChip.textContent = `DEMO · ${data.scenario}`;
    ui.scenarioChip.classList.remove('hidden');
  } else {
    ui.scenarioChip.classList.add('hidden');
  }
}

function updateConfidence(data) {
  const value = Number(data.confidence);
  if (data.checked && Number.isFinite(value)) {
    const percent = Math.max(0, Math.min(100, Math.round(value * 100)));
    ui.confidenceBar.style.width = `${percent}%`;
    ui.confidenceText.textContent = `${percent}%`;
  } else {
    ui.confidenceBar.style.width = '0%';
    ui.confidenceText.textContent = '—';
  }
}

async function refreshStatus() {
  if (!engine) return;
  try {
    const data = await engine.status();
    const score = Number(data.score) || 0;
    const good = data.status === 'Good posture';
    const attention = data.status === 'Posture needs attention';

    ui.title.textContent = data.status || 'Waiting';
    ui.message.textContent = data.message || 'Move into the camera view.';
    ui.scoreValue.textContent = data.checked ? `${score}/100` : '—';
    ui.scoreBar.style.width = `${Math.max(0, Math.min(100, score))}%`;
    ui.scoreRing.style.setProperty('--score', data.checked ? score : 0);
    ui.statusIcon.textContent = good ? '✓' : attention ? '↗' : '◎';
    ui.statusPanel.dataset.tone = good ? 'good' : attention ? 'warn' : 'idle';
    updateAction(data);
    updateConfidence(data);

    const metrics = data.metrics || {};
    const limits = data.thresholds || FALLBACK_THRESHOLDS;
    setMetric(ui.metricHead, ui.barHead, metrics.head_offset, limits.head_offset);
    setMetric(ui.metricShoulder, ui.barShoulder, metrics.shoulder_tilt, limits.shoulder_tilt);
    setMetric(ui.metricTorso, ui.barTorso, metrics.torso_lean, limits.torso_lean);

    if (data.updated_at) {
      const date = new Date(data.updated_at * 1000);
      ui.updatedAt.textContent = Number.isNaN(date.getTime()) ? 'just now' : date.toLocaleTimeString();
    }

    if (data.error && data.mode !== 'demo') showError(data.error);
    else hideError();

    // Keep the feed in sync if the worker was started from another tab or
    // via the API. On first load the camera stays off until the user acts.
    if (data.running && ui.video.hidden) setVideoActive(true);
    if (!data.running && !ui.video.hidden) setVideoActive(false);

    updatePipeline(data);
    updateControls(data);
  } catch (_) {
    ui.servicePill.dataset.tone = 'error';
    ui.serviceText.textContent = 'Service offline';
    ui.title.textContent = 'Connecting';
    ui.message.textContent = 'Waiting for the local posture service.';
    ui.activityState.textContent = 'Service offline';
  }
}

async function sendAction(action) {
  if (busy) return;
  busy = true;
  hideGuide();
  [ui.startBtn, ui.heroStartBtn, ui.idleStartBtn, ui.demoBtn, ui.heroDemoBtn, ui.stopBtn].forEach(
    (btn) => { btn.disabled = true; }
  );
  ui.title.textContent = 'Please wait…';
  ui.message.textContent = 'Starting or stopping the posture assistant.';
  ui.activityState.textContent = 'Working…';

  if (!engine) {
    showError('The posture engine is still loading. Please try again in a moment.');
    busy = false;
    [ui.startBtn, ui.heroStartBtn, ui.idleStartBtn, ui.demoBtn, ui.heroDemoBtn, ui.stopBtn].forEach(
      (btn) => { btn.disabled = false; }
    );
    return;
  }

  if (action === 'start' || action === 'demo') setVideoActive(true);

  try {
    const result = await engine.action(action);
    if (!result || result.ok === false) {
      showError((result && result.error) || 'The camera command was not accepted.');
      if (action !== 'stop') setVideoActive(false);
    } else {
      showToast(result.message || (action === 'stop' ? 'Camera stopped.' : action === 'demo' ? 'Demo mode starting.' : 'Starting live guidance…'));
    }
    if (action === 'stop') setVideoActive(false);
  } catch (error) {
    showError(`The posture engine could not complete that command: ${error.message}`);
    if (action !== 'stop') setVideoActive(false);
  } finally {
    busy = false;
    await refreshStatus();
  }
}

function showGuide() {
  ui.welcomeModal.classList.remove('hidden');
  ui.modalClose.focus();
}

function hideGuide() {
  ui.welcomeModal.classList.add('hidden');
  try { localStorage.setItem(SEEN_KEY, '1'); } catch (_) { /* storage may be disabled */ }
}

[ui.startBtn, ui.heroStartBtn, ui.idleStartBtn, ui.modalStartBtn].forEach((btn) => {
  btn.addEventListener('click', () => sendAction('start'));
});
[ui.demoBtn, ui.heroDemoBtn, ui.modalDemoBtn].forEach((btn) => {
  btn.addEventListener('click', () => sendAction('demo'));
});
ui.stopBtn.addEventListener('click', () => sendAction('stop'));
ui.retryBtn.addEventListener('click', () => sendAction('start'));
ui.guideBtn.addEventListener('click', showGuide);
ui.tipsGuideBtn.addEventListener('click', showGuide);
ui.modalClose.addEventListener('click', hideGuide);
ui.modalSkipBtn.addEventListener('click', hideGuide);
ui.themeBtn.addEventListener('click', toggleTheme);
ui.focusBtn.addEventListener('click', toggleFocus);
ui.welcomeModal.addEventListener('click', (event) => {
  if (event.target === ui.welcomeModal) hideGuide();
});

document.addEventListener('keydown', (event) => {
  const target = event.target;
  if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) return;
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const key = event.key.toLowerCase();
  if (event.key === 'Escape') hideGuide();
  else if (key === 'g') showGuide();
  else if (key === 'f') toggleFocus();
});

ui.video.addEventListener('error', () => {
  showError('The camera feed could not be loaded. Check permissions and try again.');
});
ui.video.addEventListener('load', hideError);

class ServerEngine {
  constructor() {
    this.kind = 'server';
  }

  status() {
    return api('/api/status');
  }

  action(action) {
    return api('/api/camera', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
  }
}

async function chooseEngine() {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1800);
    let health = null;
    try {
      const response = await fetch('/health', { cache: 'no-store', signal: controller.signal });
      if (response.ok) health = await response.json();
    } finally {
      clearTimeout(timer);
    }
    if (health && health.ok === true) {
      engine = new ServerEngine();
      return;
    }
  } catch (_) { /* static hosting has no Python service */ }

  if (typeof globalThis.PostureBrowserEngine !== 'function') {
    ui.servicePill.dataset.tone = 'error';
    ui.serviceText.textContent = 'Engine unavailable';
    showError('The browser posture engine could not be loaded. Check your connection and reload.');
    return;
  }
  engine = new globalThis.PostureBrowserEngine({
    video: ui.browserVideo,
    canvas: ui.overlayCanvas,
  });
  if (ui.hostBadge) ui.hostBadge.textContent = 'Runs locally in your browser';
}

initTheme();
initFocus();

let guideSeen = false;
try { guideSeen = localStorage.getItem(SEEN_KEY) === '1'; } catch (_) { /* ignore */ }
if (!guideSeen) setTimeout(showGuide, 350);

chooseEngine().then(() => {
  refreshStatus();
  setInterval(refreshStatus, 800);
});
