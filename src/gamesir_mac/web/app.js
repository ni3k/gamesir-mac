/* GameSir Mac — local control panel */
'use strict';

const $ = (s) => document.querySelector(s);
const token = new URLSearchParams(location.search).get('token') || '';
const PROFILE_KEY = 'gamesir-mac-profiles-v1';
const ISSUES_URL = 'https://github.com/ni3k/gamesir-mac/issues/new?template=experimental-controller.yml';

const app = {
  devices: [],
  models: [],
  state: null,
  draft: null,
  dirty: false,
  activeSessionId: null,
  activeTab: 'settings',
  demo: false,
  demoAllowed: false,
  debug: false,
  debugLogPath: null,
  guideOnly: null,
  liveData: null,
  liveTimer: null,
  applying: false,
  booted: false,
  fileMode: null,
  system: { warnings: [] },
};

const ICON_PAD = `
<svg viewBox="0 0 48 32" width="34" height="24" fill="none" aria-hidden="true">
  <path d="M11 5h26c5 0 8 4 9 10l2 9c1 5-3 8-7 6l-7-4H14l-7 4c-4 2-8-1-7-6l2-9C3 9 6 5 11 5Z" fill="currentColor" opacity=".16"/>
  <path d="M11 5h26c5 0 8 4 9 10l2 9c1 5-3 8-7 6l-7-4H14l-7 4c-4 2-8-1-7-6l2-9C3 9 6 5 11 5Z" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/>
  <path d="M13 13v8M9 17h8" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>
  <circle cx="33" cy="14" r="2.2" fill="currentColor"/><circle cx="38" cy="19" r="2.2" fill="currentColor"/>
  <circle cx="28" cy="19" r="2.2" fill="currentColor"/><circle cx="33" cy="24" r="2.2" fill="currentColor"/>
</svg>`;

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') node.className = v;
    else if (k === 'text') node.textContent = String(v);
    else if (k === 'html') node.innerHTML = v;
    else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, '');
    else node.setAttribute(k, String(v));
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}

function clone(v) { return v === undefined ? v : JSON.parse(JSON.stringify(v)); }
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function deepEqual(a, b) {
  if (a === b) return true;
  if (typeof a !== typeof b || a === null || b === null || typeof a !== 'object') return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  if (ka.length !== kb.length) return false;
  return ka.every((k) => Object.prototype.hasOwnProperty.call(b, k) && deepEqual(a[k], b[k]));
}
function getPath(obj, path) {
  let cur = obj;
  for (const p of path.split('.')) {
    if (cur === null || cur === undefined) return undefined;
    cur = cur[p];
  }
  return cur;
}
function setPath(obj, path, value) {
  const parts = path.split('.');
  let cur = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    if (typeof cur[parts[i]] !== 'object' || cur[parts[i]] === null) cur[parts[i]] = {};
    cur = cur[parts[i]];
  }
  cur[parts[parts.length - 1]] = value;
}

let apiPending = 0;
const apiBusyLabels = [];

function updateGlobalLoading() {
  const bar = $('#globalProgress');
  if (bar) bar.hidden = apiPending === 0;
  const chip = $('#busyStatus');
  const text = $('#busyStatusText');
  if (chip && text) {
    const label = apiBusyLabels[apiBusyLabels.length - 1] || '';
    chip.hidden = !label;
    if (label) text.textContent = label;
  }
}

function showLoadingOverlay(title, detail) {
  const overlay = $('#loadingOverlay');
  if (!overlay) return;
  $('#loadingTitle').textContent = title || 'Working…';
  const d = $('#loadingDetail');
  if (d) d.textContent = detail || '';
  overlay.hidden = false;
}

function hideLoadingOverlay() {
  const overlay = $('#loadingOverlay');
  if (overlay) overlay.hidden = true;
}

function setButtonBusy(btn, busy, text) {
  if (!btn) return;
  if (busy) {
    if (btn._idleHtml === undefined) btn._idleHtml = btn.innerHTML;
    btn.classList.add('is-busy');
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    if (text) btn.innerHTML = `<span class="spinner"></span>${esc(text)}`;
  } else {
    btn.classList.remove('is-busy');
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    if (btn._idleHtml !== undefined) {
      btn.innerHTML = btn._idleHtml;
      delete btn._idleHtml;
    }
  }
}

async function api(path, opts = {}) {
  const quiet = !!opts.quiet;
  const busyLabel = opts.busyText || '';
  if (!quiet) apiPending++;
  if (busyLabel) apiBusyLabels.push(busyLabel);
  updateGlobalLoading();
  try {
    const headers = { Accept: 'application/json' };
    if (token) headers['X-GameSir-Token'] = token;
    const init = { method: opts.method || 'GET', headers };
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch (e) {
      throw new Error('The GameSir Mac server is not reachable.');
    }
    let data = null;
    try { data = await res.json(); } catch (_) { /* ignore */ }
    if (!res.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || `Request failed (${res.status})`);
    }
    return data;
  } finally {
    if (!quiet) apiPending = Math.max(0, apiPending - 1);
    if (busyLabel) {
      const i = apiBusyLabels.lastIndexOf(busyLabel);
      if (i >= 0) apiBusyLabels.splice(i, 1);
    }
    updateGlobalLoading();
  }
}

function toast(message, kind = 'info', ms = 3800) {
  const node = el('div', { class: `toast ${kind}`, text: message });
  $('#toastRoot').append(node);
  setTimeout(() => { node.style.opacity = '0'; node.style.transition = 'opacity .25s'; setTimeout(() => node.remove(), 300); }, ms);
}

function showModal(title, contentNode) {
  $('#modalTitle').textContent = title;
  const body = $('#modalBody');
  body.innerHTML = '';
  if (typeof contentNode === 'string') body.innerHTML = contentNode;
  else if (contentNode) body.append(contentNode);
  $('#modalRoot').hidden = false;
}
function closeModal() { $('#modalRoot').hidden = true; }

/* ---------- colour helpers (HSV h 0-255, s/v 0-100 <-> RGB) ---------- */
function hsvToRgb(h, s, v) {
  const hh = ((h % 255) / 255) * 360;
  const ss = Math.max(0, Math.min(100, s)) / 100;
  const vv = Math.max(0, Math.min(100, v)) / 100;
  const c = vv * ss;
  const x = c * (1 - Math.abs(((hh / 60) % 2) - 1));
  const m = vv - c;
  let r = 0, g = 0, b = 0;
  if (hh < 60) [r, g, b] = [c, x, 0];
  else if (hh < 120) [r, g, b] = [x, c, 0];
  else if (hh < 180) [r, g, b] = [0, c, x];
  else if (hh < 240) [r, g, b] = [0, x, c];
  else if (hh < 300) [r, g, b] = [x, 0, c];
  else [r, g, b] = [c, 0, x];
  return [Math.round((r + m) * 255), Math.round((g + m) * 255), Math.round((b + m) * 255)];
}
function rgbToHsv(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  const d = max - min;
  const v = max;
  const s = max === 0 ? 0 : d / max;
  let hh = 0;
  if (d !== 0) {
    if (max === r) hh = ((g - b) / d) % 6;
    else if (max === g) hh = (b - r) / d + 2;
    else hh = (r - g) / d + 4;
    hh *= 60;
    if (hh < 0) hh += 360;
  }
  return { h: Math.round((hh / 360) * 255), s: Math.round(s * 100), v: Math.round(v * 100) };
}
function rgbToHex(rgb) {
  return '#' + rgb.map((c) => Math.max(0, Math.min(255, Number(c) || 0)).toString(16).padStart(2, '0')).join('');
}
function hexToRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  if (!m) return [0, 0, 0];
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/* ---------- device list ---------- */
function deviceIconSvg() { return ICON_PAD; }

function applyServerFlags() {
  const demoBtn = $('#demoBtn');
  if (demoBtn) {
    demoBtn.hidden = !app.demoAllowed;
    demoBtn.textContent = app.demo ? 'Exit demo' : 'Demo';
  }
  const emptyDemo = $('#emptyDemoBtn');
  if (emptyDemo) emptyDemo.hidden = !app.demoAllowed;
  const emptyHint = $('#emptyDemoHint');
  if (emptyHint) emptyHint.hidden = !app.demoAllowed;
  const debugBtn = $('#debugBtn');
  if (debugBtn) debugBtn.hidden = !app.debug;
  const pill = $('#demoPill');
  if (pill) pill.hidden = !app.demo;
}

function renderDeviceList() {
  const root = $('#deviceList');
  root.innerHTML = '';
  if (!app.booted) {
    $('#deviceCount').textContent = '';
    root.append(el('div', { class: 'loading-row' }, el('span', { class: 'spinner' }), el('span', { text: 'Scanning controllers…' })));
    return;
  }
  const real = app.devices.filter((d) => !d.guide_only);
  $('#deviceCount').textContent = String(real.length);
  for (const d of app.devices) {
    const isGuideOnly = d.guide_only;
    const exp = !!(d.experimental || d.config === 'experimental');
    const isBtConnected = isGuideOnly && String(d.connection || '').toLowerCase().includes('bluetooth');
    const active = isGuideOnly
      ? (app.guideOnly && app.guideOnly.device.id === d.id)
      : (d.active && app.state && app.state.session_id === d.session_id);
    const tags = [];
    if (isBtConnected) {
      tags.push(el('span', { class: 'tag tag-green', text: 'Connected' }));
      if (d.settings_channel) tags.push(el('span', { class: 'tag tag-blue', text: 'Settings' }));
      else tags.push(el('span', { class: 'tag tag-yellow', text: 'Input only' }));
    } else if (isGuideOnly) {
      tags.push(el('span', { class: exp ? 'tag tag-orange' : 'tag tag-yellow', text: exp ? 'Experimental' : 'Guide only' }));
    } else if (d.config === 'full') {
      tags.push(el('span', { class: 'tag tag-green', text: 'Full settings' }));
    }
    if (exp && (isBtConnected || !isGuideOnly)) tags.push(el('span', { class: 'tag tag-orange', text: 'Experimental' }));
    if ((!isGuideOnly || isBtConnected) && d.battery !== null && d.battery !== undefined) {
      tags.push(el('span', { class: 'tag tag-blue', text: `${d.battery}%${d.charging ? ' ⚡' : ''}` }));
    } else if (d.charging) {
      tags.push(el('span', { class: 'tag tag-blue', text: 'Charging ⚡' }));
    }
    if (d.demo) tags.push(el('span', { class: 'tag tag-purple', text: 'Demo' }));
    const sub = isGuideOnly
      ? (d._sub || `${connectionLabel(d.connection)} · ${d.identity || ''}`)
      : `${connectionLabel(d.connection)} · ${d.identity || ''}`;
    if (isBtConnected) {
      const subText = `${connectionLabel(d.connection)} · ${d.identity || ''}`;
      d._sub = subText;
    }
    const btn = el('button', {
      class: `device-item ${active ? 'active' : ''} ${isGuideOnly ? 'guide' : ''} ${exp ? 'experimental' : ''}`,
      onclick: () => selectDevice(d),
      title: isGuideOnly ? 'Open test & connection help' : 'Open this controller',
    },
      el('span', { class: 'device-dot' }),
      el('span', { class: 'device-body' },
        el('span', { class: 'device-name' }, d.model),
        el('span', { class: 'device-sub', text: sub }),
        el('span', { class: 'device-tags' }, tags),
      ),
    );
    root.append(btn);
  }
  if (!app.devices.length) {
    $('#emptyHint').hidden = false;
  } else {
    $('#emptyHint').hidden = true;
  }
}

function renderModelList() {
  const root = $('#modelList');
  root.innerHTML = '';
  for (const m of app.models) {
    root.append(el('button', {
      class: 'model-link',
      onclick: () => openModelGuide(m.id),
    },
      el('span', { text: m.name }),
      el('small', { text: m.config === 'full' ? 'full settings' : m.config === 'experimental' ? 'experimental' : 'guide' }),
    ));
  }
}

function renderWarnings() {
  const box = $('#warningsBox');
  const warnings = (app.system && app.system.warnings) || [];
  if (!warnings.length) { box.hidden = true; return; }
  box.hidden = false;
  const ul = $('#warningsList');
  ul.innerHTML = '';
  for (const w of warnings) ul.append(el('li', { text: w }));
}

/* ---------- loading ---------- */
async function refreshSystem() {
  try {
    const data = await api('/api/system', { quiet: true });
    app.system = data;
    renderWarnings();
  } catch (_) { /* non-fatal */ }
}

async function loadDevices(force = false, quiet = false) {
  try {
    const data = await api('/api/devices' + (force ? '?force=1' : ''), { quiet });
    app.devices = data.devices || [];
    app.demo = !!data.demo;
    applyServerFlags();
    renderDeviceList();
    const active = app.devices.find((d) => !d.guide_only && d.active);
    if (active) {
      if (app.activeSessionId !== active.session_id || !app.state) {
        if (!app.guideOnly) await loadState(active.session_id, quiet);
      }
    } else if (!app.guideOnly) {
      if (app.state) {
        app.state = null; app.draft = null; app.dirty = false; app.activeSessionId = null;
      }
      $('#deviceView').hidden = true;
      $('#emptyState').hidden = !app.booted;
      renderApplyBar();
      stopLive();
    }
    if (app.guideOnly && !app.devices.some((d) => d.guide_only && d.id === app.guideOnly.device.id)) {
      // device was unplugged while viewing its guide
    }
  } catch (e) {
    renderWarnings();
  } finally {
    if (!app.booted) {
      app.booted = true;
      const boot = $('#bootLoading');
      if (boot) boot.hidden = true;
      renderDeviceList();
      if (!app.guideOnly && !app.state) {
        $('#emptyState').hidden = false;
        $('#deviceView').hidden = true;
      } else if (app.state || app.guideOnly) {
        $('#emptyState').hidden = true;
      }
    }
  }
}

function applyStateResponse(res) {
  stopLive();
  app.state = res;
  app.draft = clone(res.settings);
  app.dirty = false;
  app.activeSessionId = res.session_id || app.activeSessionId;
  app.guideOnly = null;
  renderAll();
}

async function loadState(sid, quiet = false) {
  try {
    const data = await api('/api/state' + (sid ? `?sid=${encodeURIComponent(sid)}` : ''), { quiet });
    applyStateResponse(data);
    await loadDevices(false, true).catch(() => {});
  } catch (e) {
    toast(e.message, 'error');
    app.state = null; app.draft = null; app.dirty = false;
    $('#deviceView').hidden = true;
    $('#emptyState').hidden = false;
    renderApplyBar();
    stopLive();
  }
}

async function selectDevice(device) {
  if (device.guide_only) {
    await showGuideOnly(device);
    return;
  }
  showLoadingOverlay('Opening controller…', 'Reading settings from the controller.');
  try {
    const data = await api('/api/select', { method: 'POST', body: { id: device.session_id } });
    app.devices = data.devices || app.devices;
    renderDeviceList();
    await loadState(device.session_id, true);
  } catch (e) {
    toast(e.message, 'error');
  } finally {
    hideLoadingOverlay();
  }
}

/* ---------- hero & tabs ---------- */
function connectionLabel(conn) {
  const c = String(conn || '').toLowerCase();
  if (c.includes('dongle') || c.includes('wireless')) return '2.4 GHz dongle';
  if (c.includes('bluetooth') || c.includes('ble')) return 'Bluetooth';
  if (c.includes('wired') || c.includes('cable')) return 'USB-C cable';
  return conn || 'Controller';
}
function connectionBadgeClass(conn) {
  const c = String(conn || '').toLowerCase();
  if (c.includes('dongle') || c.includes('wireless')) return 'badge-blue';
  if (c.includes('bluetooth') || c.includes('ble')) return 'badge-purple';
  return 'badge-green';
}

function renderHero(info, opts = {}) {
  const guideOnly = !!opts.guideOnly;
  const experimental = !!(info.experimental || info.config === 'experimental' || opts.experimental);
  $('#heroIcon').innerHTML = ICON_PAD;
  $('#heroName').textContent = info.model || 'GameSir controller';
  const badge = $('#heroBadge');
  badge.textContent = guideOnly ? (experimental ? 'Experimental' : 'Guide only') : connectionLabel(info.connection);
  badge.className = 'badge ' + (guideOnly ? (experimental ? 'badge-experimental' : 'badge-yellow') : connectionBadgeClass(info.connection));
  const expBadge = $('#heroExperimentalBadge');
  if (expBadge) expBadge.hidden = !(experimental && !guideOnly);
  $('#heroDemoBadge').hidden = !(info.demo || opts.demo);
  $('#heroSub').textContent = [info.family, info.identity].filter(Boolean).join(' · ');

  const meta = $('#heroMeta');
  if (meta) meta.innerHTML = '';

  const stats = $('#heroStats');
  stats.innerHTML = '';
  if (!guideOnly) {
    if (info.battery !== null && info.battery !== undefined) {
      stats.append(el('div', { class: 'stat' },
        el('div', { class: 'stat-label', text: 'Battery' }),
        el('div', { class: 'stat-value', text: `${info.battery}%${info.charging ? ' ⚡' : ''}` }),
        el('div', { class: 'battery-bar' }, el('span', { style: `width:${Math.max(0, Math.min(100, info.battery))}%` })),
      ));
    } else if (info.charging) {
      stats.append(el('div', { class: 'stat' },
        el('div', { class: 'stat-label', text: 'Battery' }),
        el('div', { class: 'stat-value', text: 'Charging ⚡' }),
      ));
    } else {
      stats.append(el('div', { class: 'stat', title: 'Not reported over this connection' },
        el('div', { class: 'stat-label', text: 'Battery' }),
        el('div', { class: 'stat-value', text: '—' }),
      ));
    }
    if (info.firmware) {
      stats.append(el('div', { class: 'stat' },
        el('div', { class: 'stat-label', text: 'Firmware' }),
        el('div', { class: 'stat-value', text: info.firmware }),
      ));
    }
  }
}

function updateTabs() {
  const caps = (app.state && app.state.capabilities) || [];
  const hasBackup = caps.includes('backup');
  for (const btn of document.querySelectorAll('#tabs .tab')) {
    const tab = btn.dataset.tab;
    btn.hidden = tab === 'backup' && !hasBackup;
    btn.disabled = false;
    btn.classList.toggle('active', tab === app.activeTab);
    btn.title = '';
  }
}

function setTab(tab) {
  if (app.guideOnly) {
    app.activeTab = 'guide';
  } else {
    app.activeTab = tab;
  }
  for (const btn of document.querySelectorAll('#tabs .tab')) {
    btn.classList.toggle('active', btn.dataset.tab === app.activeTab);
  }
  for (const id of ['settings', 'live', 'guide', 'backup']) {
    const panel = document.getElementById('tab-' + id);
    if (panel) panel.hidden = !(id === app.activeTab);
  }
  if (app.activeTab === 'live') renderLive(); else stopLive();
  if (app.activeTab === 'backup') renderBackup();
  if (app.activeTab === 'guide') renderGuide();
}

/* ---------- settings rendering ---------- */
function setSettingsBusy(busy) {
  app.applying = !!busy;
  const root = $('#settingsRoot');
  const bar = $('#applyBar');
  const overlay = $('#settingsBusy');
  if (root) {
    root.classList.toggle('is-applying', !!busy);
    if ('inert' in root) root.inert = !!busy;
    root.setAttribute('aria-busy', busy ? 'true' : 'false');
  }
  if (bar) {
    bar.classList.toggle('is-applying', !!busy);
    if ('inert' in bar) bar.inert = !!busy;
    bar.querySelectorAll('button').forEach((b) => { b.disabled = !!busy; });
  }
  if (overlay) overlay.hidden = !busy;
}

function markDirty() {
  app.dirty = !deepEqual(app.draft, app.state.settings);
  renderApplyBar();
}
function changedTopKeys() {
  if (!app.state || !app.draft) return [];
  const keys = new Set([...Object.keys(app.state.settings || {}), ...Object.keys(app.draft || {})]);
  return [...keys].filter((k) => !deepEqual(app.draft[k], app.state.settings[k]));
}
function renderApplyBar() {
  const bar = $('#applyBar');
  if (!bar) return;
  if (!app.state || !app.dirty) { bar.hidden = true; return; }
  bar.hidden = false;
  const keys = changedTopKeys().map((k) => k.replace(/_/g, ' '));
  $('#dirtySummary').textContent = keys.length ? ` — ${keys.join(', ')}` : '';
}

function renderField(field) {
  const value = getPath(app.draft, field.path);
  const disabled = !!field.disabled;
  const wrap = el('div', { class: `field ${disabled ? 'disabled' : ''}` });
  if (field.type === 'range') {
    const valSpan = el('span', { class: 'field-value', text: `${value}${field.suffix || ''}` });
    wrap.append(el('div', { class: 'field-top' }, el('span', { class: 'field-label', text: field.label }), valSpan));
    const num = el('input', {
      class: 'num-input', type: 'number', min: field.min, max: field.max, value: value,
      disabled: disabled || null, 'aria-label': field.label,
    });
    const range = el('input', {
      type: 'range', min: field.min, max: field.max, step: 1, value: value,
      disabled: disabled || null, 'aria-label': field.label,
    });
    const setVal = (raw, fromRange) => {
      let v = Number(raw);
      if (!Number.isFinite(v)) return;
      if (fromRange) v = Math.round(v);
      v = Math.max(field.min, Math.min(field.max, v));
      setPath(app.draft, field.path, v);
      valSpan.textContent = `${v}${field.suffix || ''}`;
      range.value = v;
      if (document.activeElement !== num) num.value = v;
      markDirty();
    };
    range.addEventListener('input', () => setVal(range.value, true));
    num.addEventListener('input', () => setVal(num.value, false));
    num.addEventListener('blur', () => { num.value = getPath(app.draft, field.path); });
    wrap.append(el('div', { class: 'field-row' }, range, num));
    if (field.hint) wrap.append(el('div', { class: 'field-hint', text: field.hint }));
  } else if (field.type === 'toggle') {
    wrap.append(el('div', { class: 'field-top' }, el('span', { class: 'field-label', text: field.label })));
    const input = el('input', { type: 'checkbox', checked: !!value, disabled: disabled || null });
    input.addEventListener('change', () => { setPath(app.draft, field.path, input.checked); markDirty(); });
    const lab = el('label', { class: 'toggle-wrap' }, input, el('span', { class: 'toggle' }), el('span', { class: 'toggle-text', text: value ? 'On' : 'Off' }));
    input.addEventListener('change', () => { lab.querySelector('.toggle-text').textContent = input.checked ? 'On' : 'Off'; });
    wrap.append(lab);
    if (field.hint) wrap.append(el('div', { class: 'field-hint', text: field.hint }));
  } else if (field.type === 'select') {
    wrap.append(el('div', { class: 'field-top' }, el('span', { class: 'field-label', text: field.label })));
    const sel = el('select', { class: 'select-input', disabled: disabled || null, 'aria-label': field.label });
    let matched = false;
    for (const ch of field.choices || []) {
      const opt = el('option', { value: String(ch.id), text: ch.label });
      if (String(ch.id) === String(value)) { opt.selected = true; matched = true; }
      sel.append(opt);
    }
    if (!matched && value !== undefined && value !== null) {
      const opt = el('option', { value: String(value), text: String(value) });
      opt.selected = true;
      sel.append(opt);
    }
    const isNum = typeof value === 'number';
    sel.addEventListener('change', () => {
      setPath(app.draft, field.path, isNum ? Number(sel.value) : sel.value);
      markDirty();
    });
    wrap.append(el('div', { class: 'field-row' }, sel));
    if (field.hint) wrap.append(el('div', { class: 'field-hint', text: field.hint }));
  } else if (field.type === 'hsv') {
    const hsv = value || { h: 0, s: 0, v: 0 };
    const hex = rgbToHex(hsvToRgb(hsv.h, hsv.s, hsv.v));
    wrap.append(el('div', { class: 'field-top' },
      el('span', { class: 'field-label', text: field.label }),
      el('span', { class: 'field-value', text: hex }),
    ));
    const picker = el('input', { type: 'color', value: hex, disabled: disabled || null, 'aria-label': field.label });
    picker.addEventListener('input', () => {
      const rgb = hexToRgb(picker.value);
      setPath(app.draft, field.path, rgbToHsv(rgb[0], rgb[1], rgb[2]));
      wrap.querySelector('.field-value').textContent = picker.value;
      markDirty();
    });
    wrap.append(el('div', { class: 'field-row' }, picker));
    if (field.hint) wrap.append(el('div', { class: 'field-hint', text: field.hint }));
  } else if (field.type === 'color') {
    wrap.append(el('div', { class: 'field-top' },
      el('span', { class: 'field-label', text: field.label }),
      el('span', { class: 'field-value', text: rgbToHex(value || [0, 0, 0]) }),
    ));
    const picker = el('input', { type: 'color', value: rgbToHex(value || [0, 0, 0]), disabled: disabled || null, 'aria-label': field.label });
    picker.addEventListener('input', () => {
      const rgb = hexToRgb(picker.value);
      setPath(app.draft, field.path, rgb);
      wrap.querySelector('.field-value').textContent = picker.value;
      markDirty();
    });
    wrap.append(el('div', { class: 'field-row' }, picker));
    if (field.hint) wrap.append(el('div', { class: 'field-hint', text: field.hint }));
  }
  return wrap;
}

function renderExperimentalBanner(experimental) {
  const box = $('#experimentalBanner');
  if (!box) return;
  if (!experimental) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  box.hidden = false;
  box.innerHTML = '';
  box.append(
    el('div', { class: 'banner-copy' },
      el('strong', { text: 'Experimental support' }),
      el('span', { text: 'Not fully tested yet. If something doesn’t work, please open a GitHub issue and attach your debug log (run gamesir-mac --debug, reproduce, then download the log).' }),
    ),
    el('div', { class: 'banner-actions' },
      el('a', { class: 'btn btn-small', href: ISSUES_URL, target: '_blank', rel: 'noopener', text: 'Report issue on GitHub' }),
      app.debug ? el('button', { class: 'btn btn-small', text: 'Download debug log', onclick: (ev) => downloadDebugLog(ev.currentTarget) }) : null,
    ),
  );
}

function renderExperimentalGroup(group) {
  const card = el('div', { class: 'card settings-group experimental-card' });
  card.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: group.title || 'Experimental support' }),
    group.note ? el('p', { class: 'group-note', text: group.note }) : null,
  )));
  const info = (app.state && app.state.info) || {};
  const rows = [
    ['Model', info.model],
    ['Family', info.family],
    ['Protocol', info.protocol],
    ['Connection', connectionLabel(info.connection)],
    ['Transport', info.transport],
    ['Identity', info.identity],
    ['Firmware', info.firmware],
    ['Dongle firmware', info.dongle_firmware],
  ].filter(([, v]) => v !== null && v !== undefined && v !== '');
  if (rows.length) {
    const dl = el('dl', { class: 'kv', style: 'margin-top:12px' });
    for (const [k, v] of rows) dl.append(el('dt', { text: k }), el('dd', { text: String(v) }));
    card.append(dl);
  }
  const actions = el('div', { class: 'experimental-actions' });
  if ((group.actions || []).includes('vibration_test')) {
    actions.append(el('button', {
      class: 'btn btn-small', text: 'Send test pulse (75%)',
      onclick: (ev) => sendVibrationPulse(75, 75, ev.currentTarget),
    }));
  }
  actions.append(el('a', { class: 'btn btn-small', href: ISSUES_URL, target: '_blank', rel: 'noopener', text: 'Report issue on GitHub' }));
  if (app.debug) actions.append(el('button', { class: 'btn btn-small', text: 'Download debug log', onclick: (ev) => downloadDebugLog(ev.currentTarget) }));
  card.append(actions);
  return card;
}

function renderFieldsGroup(group, cardExtra) {
  const card = el('div', { class: 'card settings-group' });
  card.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: group.title }),
    group.note ? el('p', { class: 'group-note', text: group.note }) : null,
  )));
  const grid = el('div', { class: 'field-grid' });
  for (const field of group.fields || []) grid.append(renderField(field));
  card.append(grid);
  if (group.readonly && group.readonly.length) {
    const strip = el('div', { class: 'readonly-strip' });
    for (const r of group.readonly) {
      strip.append(el('div', { class: 'readonly-item' }, `${r.label}: `, el('b', { text: String(getPath(app.draft, r.path)) })));
    }
    card.append(strip);
  }
  if (cardExtra) card.append(cardExtra);
  return card;
}

function renderVibrationGroup(group) {
  const testBtn = el('button', { class: 'btn btn-small', text: 'Send test pulse', onclick: (ev) => testVibration(ev.currentTarget) });
  const actions = el('div', { class: 'vibration-actions' }, testBtn, el('span', { class: 'hint', text: 'Uses the left/right values above.' }));
  return renderFieldsGroup(group, actions);
}

function renderRemapGroup(group) {
  const card = el('div', { class: 'card settings-group' });
  card.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: group.title }),
    group.note ? el('p', { class: 'group-note', text: group.note }) : null,
  )));
  const grid = el('div', { class: 'remap-grid' });
  for (const source of group.sources || []) {
    const row = el('div', { class: 'remap-row' },
      el('div', { class: 'remap-source' }, source.label),
    );
    const control = el('div', { class: 'remap-control' });
    const cur = app.draft.remap ? app.draft.remap[source.id] : undefined;
    if (group.multi) {
      const arr = Array.isArray(cur) ? cur : [];
      if (arr.length === 0) {
        control.append(el('span', { class: 'remap-default', text: 'Own function' }));
      } else {
        const chips = el('div', { class: 'chips' });
        arr.forEach((t, idx) => {
          chips.append(el('span', { class: 'chip' }, t,
            el('button', {
              type: 'button', title: 'Remove', text: '×',
              onclick: () => {
                const next = arr.slice(); next.splice(idx, 1);
                setPath(app.draft, `remap.${source.id}`, next);
                markDirty(); renderSettings();
              },
            }),
          ));
        });
        control.append(chips);
      }
      const full = arr.length >= (group.max_targets || 3);
      const add = el('select', { class: 'remap-add', disabled: full || null, 'aria-label': `Add target for ${source.label}` });
      add.append(el('option', { value: '', text: full ? 'Max targets' : '+ add target…' }));
      for (const t of group.targets || []) {
        if (!arr.includes(t.id)) add.append(el('option', { value: t.id, text: t.label }));
      }
      add.addEventListener('change', () => {
        if (!add.value) return;
        const next = arr.slice(); next.push(add.value);
        setPath(app.draft, `remap.${source.id}`, next);
        markDirty(); renderSettings();
      });
      control.append(add);
      if (arr.length) {
        control.append(el('button', {
          class: 'btn btn-small btn-ghost', text: 'Reset',
          onclick: () => { setPath(app.draft, `remap.${source.id}`, []); markDirty(); renderSettings(); },
        }));
      }
    } else {
      const sel = el('select', { 'aria-label': `What ${source.label} does` });
      const targets = group.targets || [];
      const curSingle = Array.isArray(cur) ? (cur.length === 1 ? cur[0] : 'Default') : cur;
      const hasDefault = targets.some((t) => String(t.id) === 'Default');
      if (!hasDefault) {
        const opt = el('option', { value: 'Default', text: 'Default' });
        if (curSingle === 'Default' || curSingle === undefined || curSingle === null) opt.selected = true;
        sel.append(opt);
      }
      let has = false;
      for (const t of targets) {
        const opt = el('option', { value: t.id, text: t.label });
        if (String(t.id) === String(curSingle)) { opt.selected = true; has = true; }
        sel.append(opt);
      }
      if (!has && curSingle !== undefined && curSingle !== 'Default') {
        const opt = el('option', { value: String(curSingle), text: String(curSingle) });
        opt.selected = true; sel.append(opt);
      }
      sel.addEventListener('change', () => {
        setPath(app.draft, `remap.${source.id}`, sel.value);
        markDirty();
      });
      control.append(sel);
    }
    row.append(control);
    grid.append(row);
  }
  card.append(grid);
  return card;
}

function renderColorsGroup(group) {
  const card = el('div', { class: 'card settings-group' });
  card.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: group.title }),
    group.note ? el('p', { class: 'group-note', text: group.note }) : null,
  )));
  const grid = el('div', { class: 'color-grid' });
  for (const zone of group.zones || []) {
    const zc = el('div', { class: 'zone-card' });
    zc.append(el('div', { class: 'zone-title' }, zone.label, el('span', { class: 'zone-id', text: `zone ${zone.id}` })));
    const slots = el('div', { class: 'color-slots' });
    for (const slot of zone.slots || []) {
      const hsv = (((app.draft.light || {}).colors || {})[zone.id] || [])[slot.index] || { h: 0, s: 0, v: 100 };
      const picker = el('input', { type: 'color', value: rgbToHex(hsvToRgb(hsv.h, hsv.s, hsv.v)), 'aria-label': `${zone.label} ${slot.label}` });
      picker.addEventListener('input', () => {
        const rgb = hexToRgb(picker.value);
        const next = rgbToHsv(rgb[0], rgb[1], rgb[2]);
        const colors = app.draft.light.colors;
        if (!colors[zone.id]) colors[zone.id] = [];
        while (colors[zone.id].length <= slot.index) colors[zone.id].push({ h: 0, s: 0, v: 0 });
        colors[zone.id][slot.index] = next;
        markDirty();
      });
      slots.append(el('label', { class: 'color-slot' }, picker, el('span', { text: slot.label })));
    }
    zc.append(slots);
    grid.append(zc);
  }
  card.append(grid);
  return card;
}

function renderProfileGroup(group) {
  const card = el('div', { class: 'card settings-group' });
  card.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: group.title }),
    group.note ? el('p', { class: 'group-note', text: group.note }) : null,
  )));
  const row = el('div', { class: 'profile-row' });
  const cur = (app.draft.profiles && app.draft.profiles.current) ?? group.current ?? 0;
  for (let i = 1; i <= (group.total || 0); i++) {
    row.append(el('button', {
      class: `btn btn-small profile-btn ${i === cur ? 'active' : ''}`,
      text: String(i),
      disabled: app.dirty || null,
      title: app.dirty ? 'Apply or discard edits first' : `Switch to profile ${i}`,
      onclick: (ev) => switchProfile(i, ev.currentTarget),
    }));
  }
  card.append(row);
  return card;
}

const LIGHTING_PRESETS = [
  { name: 'Solid red', color: { h: 0, s: 100, v: 100 }, effect: 1, speed: 50 },
  { name: 'Ice', color: { h: 145, s: 75, v: 100 }, effect: 1, speed: 50 },
  { name: 'Sunset', color: { h: 18, s: 95, v: 100 }, effect: 2, speed: 45 },
  { name: 'Forest', color: { h: 75, s: 90, v: 85 }, effect: 2, speed: 50 },
  { name: 'Flow', color: { h: 145, s: 75, v: 100 }, effect: 3, speed: 50 },
  { name: 'Rainbow', color: { h: 0, s: 100, v: 100 }, effect: 4, speed: 60 },
  { name: 'Off', color: { h: 0, s: 0, v: 0 }, effect: 255, speed: 50 },
];
const LIGHTING_EFFECT_CLASS = { 2: 'breathe', 3: 'flow', 4: 'rainbow', 5: 'radar', 255: 'off' };
const LIGHTING_COLORLESS = new Set([3, 4, 255]);

function renderLightingGroup(group) {
  const light = app.draft.light || {};
  const color = light.color || { h: 0, s: 0, v: 100 };
  const effect = Number(light.effect ?? 1);
  const speed = Number(light.speed ?? 50);
  const rgb = hsvToRgb(color.h, color.s, color.v);
  const hex = rgbToHex(rgb);
  const effectChoices = (group.fields || []).find((f) => f.path === 'light.effect')?.choices || [];
  const effectName = effectChoices.find((c) => Number(c.id) === effect)?.label || String(effect);
  const colorless = LIGHTING_COLORLESS.has(effect);

  const card = el('div', { class: 'card settings-group lighting-card' });
  card.append(el('div', { class: 'card-head' }, el('div', {}, el('h3', { text: group.title || 'Lighting' }))));

  const preview = el('div', { class: `light-preview ${LIGHTING_EFFECT_CLASS[effect] || ''}` });
  preview.style.setProperty('--light-color', hex);
  preview.append(
    el('span', { class: 'preview-chip', text: `${effectName} · ${speed}%` }),
    el('div', { class: 'glow' }),
    el('div', { class: 'strip' }),
  );
  card.append(preview);

  const presetRow = el('div', { class: 'preset-row' });
  for (const p of LIGHTING_PRESETS) {
    const phex = rgbToHex(hsvToRgb(p.color.h, p.color.s, p.color.v));
    const sw = el('span', { class: `swatch ${p.effect === 3 ? 'flow' : p.effect === 4 ? 'rainbow' : ''}` });
    if (p.effect !== 255 && p.effect !== 3 && p.effect !== 4) sw.style.background = phex;
    const active = effect === p.effect && (p.effect === 3 || p.effect === 4 || p.effect === 255 || (
      color.h === p.color.h && color.s === p.color.s && color.v === p.color.v
    ));
    const btn = el('button', { class: `preset ${p.effect === 255 ? 'off' : ''} ${active ? 'active' : ''}`, type: 'button' }, sw, el('span', { text: p.name }));
    btn.addEventListener('click', () => {
      app.draft.light = { color: { ...p.color }, effect: p.effect, speed: p.speed };
      markDirty();
      renderSettings();
    });
    presetRow.append(btn);
  }
  card.append(presetRow);

  const controls = el('div', { class: 'lighting-controls' });

  // Colour controls (not shown for effects that cycle colours themselves)
  if (colorless) {
    const note = effect === 255
      ? 'Lights are turned off.'
      : `${effectName} cycles colours automatically, so a custom colour is not used.`;
    controls.append(el('div', { class: 'lighting-sub lighting-note' },
      el('div', { class: 'sub-title' }, el('span', { text: 'Colour' })),
      el('p', { text: note }),
    ));
  } else {
    const colorSub = el('div', { class: 'lighting-sub' });
    colorSub.append(el('div', { class: 'sub-title' }, el('span', { text: 'Colour' }), el('span', { class: 'field-value', text: hex })));
    const picker = el('input', { type: 'color', value: hex, 'aria-label': 'Light colour' });
    const colorRow = el('div', { class: 'color-row' }, picker);
    colorSub.append(colorRow);
    const updatePreview = () => {
      const c = app.draft.light.color;
      const h = rgbToHex(hsvToRgb(c.h, c.s, c.v));
      preview.style.setProperty('--light-color', h);
      colorSub.querySelector('.field-value').textContent = h;
      picker.value = h;
    };
    picker.addEventListener('input', () => {
      const c = rgbToHsv(...hexToRgb(picker.value));
      app.draft.light.color = c;
      markDirty();
      updatePreview();
      syncSliders();
    });
    const satLabel = el('b', { text: `${color.s}%` });
    const sat = el('input', { type: 'range', min: 0, max: 100, step: 1, value: color.s });
    const valLabel = el('b', { text: `${color.v}%` });
    const val = el('input', { type: 'range', min: 0, max: 100, step: 1, value: color.v });
    function syncSliders() {
      const c = app.draft.light.color;
      sat.value = c.s; val.value = c.v; satLabel.textContent = `${c.s}%`; valLabel.textContent = `${c.v}%`;
      const h2 = rgbToHex(hsvToRgb(c.h, c.s, c.v));
      colorSub.querySelector('.field-value').textContent = h2;
      picker.value = h2; preview.style.setProperty('--light-color', h2);
    }
    sat.addEventListener('input', () => { app.draft.light.color.s = Number(sat.value); satLabel.textContent = `${sat.value}%`; markDirty(); syncSliders(); });
    val.addEventListener('input', () => { app.draft.light.color.v = Number(val.value); valLabel.textContent = `${val.value}%`; markDirty(); syncSliders(); });
    colorSub.append(
      el('div', { class: 'lighting-slider-row' }, el('span', { text: 'Saturation' }), sat, satLabel),
      el('div', { class: 'lighting-slider-row' }, el('span', { text: 'Brightness' }), val, valLabel),
    );
    controls.append(colorSub);
  }

  // Effect chips
  const effectSub = el('div', { class: 'lighting-sub' });
  effectSub.append(el('div', { class: 'sub-title' }, el('span', { text: 'Effect' })));
  const chips = el('div', { class: 'effect-chips' });
  for (const ch of effectChoices) {
    const disabled = !!ch.disabled;
    const b = el('button', {
      class: `effect-chip ${Number(ch.id) === effect ? 'active' : ''} ${disabled ? 'disabled' : ''}`,
      type: 'button', text: ch.label, disabled: disabled || null,
      title: ch.note || (disabled ? 'Not supported on this firmware' : null),
    });
    if (!disabled) {
      b.addEventListener('click', () => {
        app.draft.light.effect = Number(ch.id);
        markDirty(); renderSettings();
      });
    }
    chips.append(b);
  }
  effectSub.append(chips);
  controls.append(effectSub);

  // Speed slider
  const speedSub = el('div', { class: 'lighting-sub' });
  const speedLabel = el('b', { text: `${speed}%` });
  const speedInput = el('input', { type: 'range', min: 0, max: 100, step: 1, value: speed });
  speedInput.addEventListener('input', () => {
    app.draft.light.speed = Number(speedInput.value);
    speedLabel.textContent = `${speedInput.value}%`;
    preview.querySelector('.preview-chip').textContent = `${effectName} · ${speedInput.value}%`;
    markDirty();
  });
  speedSub.append(el('div', { class: 'sub-title' }, el('span', { text: 'Speed' }), speedLabel));
  speedSub.append(el('div', { class: 'lighting-slider-row' }, speedInput));
  controls.append(speedSub);

  card.append(controls);
  return card;
}

function renderSettings() {
  const root = $('#settingsRoot');
  root.innerHTML = '';
  if (!app.state || !app.state.schema) return;
  for (const group of app.state.schema.groups || []) {
    let node = null;
    if (group.type === 'fields') node = renderFieldsGroup(group);
    else if (group.type === 'vibration') node = renderVibrationGroup(group);
    else if (group.type === 'remap') node = renderRemapGroup(group);
    else if (group.type === 'colors') node = renderColorsGroup(group);
    else if (group.type === 'lighting') node = renderLightingGroup(group);
    else if (group.type === 'profile') node = renderProfileGroup(group);
    else if (group.type === 'experimental') node = renderExperimentalGroup(group);
    if (node) root.append(node);
  }
  renderApplyBar();
  if (app.applying) setSettingsBusy(true);
}

async function sendVibrationPulse(left, right, btn) {
  setButtonBusy(btn, true, 'Sending…');
  try {
    await api('/api/test-vibration', { method: 'POST', body: { left, right }, busyText: 'Sending vibration test…' });
    toast('Test pulse sent to the controller.', 'ok', 2200);
  } catch (e) { toast(e.message, 'error'); }
  finally { setButtonBusy(btn, false); }
}

async function testVibration(btn) {
  const v = (app.draft && app.draft.vibration) || {};
  const left = v.left_grip ?? v.left ?? 50;
  const right = v.right_grip ?? v.right ?? left;
  await sendVibrationPulse(left, right, btn);
}

async function switchProfile(slot, btn) {
  setButtonBusy(btn, true, 'Switching…');
  showLoadingOverlay(`Switching to profile ${slot}…`, 'Reading settings back from the controller.');
  try {
    const res = await api('/api/profile', { method: 'POST', body: { slot }, quiet: true });
    applyStateResponse(res);
    hideLoadingOverlay();
    toast(`Switched to profile ${slot}.`, 'ok', 2200);
  } catch (e) {
    hideLoadingOverlay();
    toast(e.message, 'error');
  } finally { setButtonBusy(btn, false); }
}

async function applyChanges() {
  if (!app.state || !app.dirty || app.applying) return;
  const btn = $('#applyBtn');
  setSettingsBusy(true);
  setButtonBusy(btn, true, 'Applying…');
  showLoadingOverlay('Applying settings…', 'Writing changes to the controller and verifying them.');
  try {
    const res = await api('/api/apply', { method: 'POST', body: { patch: clone(app.draft) }, quiet: true });
    applyStateResponse(res);
    hideLoadingOverlay();
    toast('Applied and verified by reading back from the controller.', 'ok');
    await loadDevices(false, true).catch(() => {});
  } catch (e) {
    hideLoadingOverlay();
    toast(e.message, 'error', 6000);
  } finally {
    setSettingsBusy(false);
    setButtonBusy(btn, false);
  }
}

function discardChanges() {
  if (!app.state) return;
  app.draft = clone(app.state.settings);
  app.dirty = false;
  renderSettings();
  toast('Changes discarded.', 'info', 1800);
}

/* ---------- test controller (live input) ---------- */
const LIVE_BUTTONS = ['A', 'B', 'X', 'Y', 'LB', 'RB', 'L4', 'R4', 'View', 'Menu', 'Home', 'L3', 'R3', 'Capture', 'Touchpad', 'M'];
const LIVE_DPAD = [['up', 'D↑'], ['down', 'D↓'], ['left', 'D←'], ['right', 'D→']];

function buildTester(root) {
  root.innerHTML = '';
  root.dataset.built = '1';
  const msg = el('div', { class: 'test-msg' });
  const meta = el('div', { class: 'test-source muted' });
  const wrap = el('div', { class: 'test-wrap' });
  const pad = el('div', { class: 'pad-visual' });
  pad.append(
    el('div', { class: 'stick', style: 'left:30%;top:53%' }, el('div', { class: 'stick-dot', 'data-live': 'stickL' })),
    el('div', { class: 'stick', style: 'left:70%;top:53%' }, el('div', { class: 'stick-dot', 'data-live': 'stickR' })),
  );
  const buttons = el('div', { class: 'live-buttons' });
  for (const b of LIVE_BUTTONS) buttons.append(el('span', { class: 'live-btn', 'data-btn': b, text: b }));
  for (const [k, label] of LIVE_DPAD) buttons.append(el('span', { class: 'live-btn', 'data-dpad': k, text: label }));
  const side = el('div', {});
  const trig = el('div', { class: 'trigger-bars' });
  for (const t of ['LT', 'RT']) {
    trig.append(el('div', { class: 'trigger-line' },
      el('span', { text: t }),
      el('div', { class: 'trigger-track' }, el('div', { class: 'trigger-fill', 'data-live': 'trig' + t })),
      el('span', { 'data-live': 'trigval' + t, text: '0', style: 'width:30px;text-align:right;font-family:var(--mono)' }),
    ));
  }
  side.append(trig);
  const readout = el('div', { class: 'live-readout' });
  for (const [id, label] of [['lx', 'LX'], ['ly', 'LY'], ['rx', 'RX'], ['ry', 'RY']]) {
    readout.append(el('div', { class: 'live-metric' }, el('div', { class: 'k', text: label }), el('div', { class: 'v', 'data-live': id, text: '0' })));
  }
  side.append(readout);
  wrap.append(el('div', {}, pad, buttons), side);
  wrap.hidden = true;
  root.append(meta, msg, wrap);
}

function setTesterMessage(root, text) {
  if (root.dataset.built !== '1') buildTester(root);
  const msg = root.querySelector('.test-msg');
  const wrap = root.querySelector('.test-wrap');
  const meta = root.querySelector('.test-source');
  if (text) {
    msg.hidden = false; msg.textContent = text;
    wrap.hidden = true; if (meta) meta.textContent = '';
  } else {
    msg.hidden = true; wrap.hidden = false;
  }
}

function updateTester(root, st, res) {
  if (!root || !st || !st.sticks) return;
  setTesterMessage(root, null);
  const q = (s) => root.querySelector(`[data-live="${s}"]`);
  const clamp = (v) => Math.max(-1, Math.min(1, (Number(v) || 0) / 32767));
  const dotL = q('stickL'), dotR = q('stickR');
  if (dotL) dotL.style.transform = `translate(calc(-50% + ${(clamp(st.sticks.left.x) * 30).toFixed(1)}px), calc(-50% + ${(-clamp(st.sticks.left.y) * 30).toFixed(1)}px))`;
  if (dotR) dotR.style.transform = `translate(calc(-50% + ${(clamp(st.sticks.right.x) * 30).toFixed(1)}px), calc(-50% + ${(-clamp(st.sticks.right.y) * 30).toFixed(1)}px))`;
  root.querySelectorAll('[data-btn]').forEach((node) => node.classList.toggle('on', !!(st.buttons && st.buttons[node.dataset.btn])));
  root.querySelectorAll('[data-dpad]').forEach((node) => node.classList.toggle('on', !!(st.dpad && st.dpad[node.dataset.dpad])));
  for (const t of ['LT', 'RT']) {
    const val = (st.triggers && st.triggers[t]) || 0;
    const fill = q('trig' + t), txt = q('trigval' + t);
    if (fill) fill.style.width = `${(val / 255 * 100).toFixed(1)}%`;
    if (txt) txt.textContent = String(val);
  }
  for (const [id, x] of [['lx', st.sticks.left.x], ['ly', st.sticks.left.y], ['rx', st.sticks.right.x], ['ry', st.sticks.right.y]]) {
    const node = q(id);
    if (node) node.textContent = String(x);
  }
  const meta = root.querySelector('.test-source');
  if (meta) {
    const parts = [];
    if (res && res.name) parts.push(res.name);
    if (st.firmware) parts.push(`fw ${st.firmware}`);
    meta.textContent = parts.join(' · ');
  }
}

function unavailableHint(error) {
  const msg = String(error || '');
  if (/Could not open GameSir HID|HID input disconnected/i.test(msg)) {
    return 'No controller input detected. Wake the controller, reconnect it, or try again in a moment.';
  }
  if (/not found/i.test(msg)) {
    return 'No controller input detected. Wake the controller and press a button.';
  }
  return 'No input detected yet. Press a button or move a stick.';
}

async function connectSettingsForDevice(device) {
  showLoadingOverlay('Connecting over Bluetooth…', 'Keep the controller awake. This can take up to 10 seconds.');
  try {
    const res = await api('/api/bluetooth/connect', {
      method: 'POST',
      body: { name: device.bluetooth_name || '' },
      quiet: true,
    });
    applyStateResponse(res);
    await loadDevices(true, true).catch(() => {});
    hideLoadingOverlay();
    toast('Connected over Bluetooth.', 'ok');
  } catch (e) {
    hideLoadingOverlay();
    toast(e.message, 'error', 7000);
    openBluetoothModal();
  }
}

function readBrowserGamepadState() {
  if (typeof navigator === 'undefined' || typeof navigator.getGamepads !== 'function') return null;
  let pads = [];
  try { pads = Array.from(navigator.getGamepads() || []).filter(Boolean); } catch (_) { return null; }
  if (!pads.length) return null;
  const score = (g) => /gamesir|nova|dualshock|dualsense|wireless controller|xbox|8bitdo/i.test(String(g.id || '')) ? 0 : 1;
  pads.sort((a, b) => score(a) - score(b));
  const gp = pads[0];
  if (!gp || gp.connected === false) return null;
  const btn = (i) => (gp.buttons && gp.buttons[i]) || null;
  const pressed = (i) => { const b = btn(i); return !!(b && (b.pressed || Number(b.value || 0) > 0.5)); };
  const value = (i) => {
    const b = btn(i);
    if (!b) return 0;
    const raw = b.value ?? (b.pressed ? 1 : 0);
    return Math.max(0, Math.min(1, Number(raw) || 0));
  };
  const axis = (i) => {
    const n = Number(gp.axes ? gp.axes[i] : 0);
    return Number.isFinite(n) ? Math.round(Math.max(-1, Math.min(1, n)) * 32767) : 0;
  };
  const triggers = { LT: Math.round(value(6) * 255), RT: Math.round(value(7) * 255) };
  const state = {
    buttons: {
      A: pressed(0), B: pressed(1), X: pressed(2), Y: pressed(3),
      LB: pressed(4), RB: pressed(5),
      LT: pressed(6) || triggers.LT > 128,
      RT: pressed(7) || triggers.RT > 128,
      View: pressed(8), Menu: pressed(9), L3: pressed(10), R3: pressed(11),
      Home: pressed(16), Capture: pressed(17) || pressed(18),
      Touchpad: pressed(19), M: pressed(20), L4: pressed(21), R4: pressed(22),
    },
    dpad: { up: pressed(12), down: pressed(13), left: pressed(14), right: pressed(15) },
    sticks: {
      left: { x: axis(0), y: -axis(1) },
      right: { x: axis(2), y: -axis(3) },
    },
    triggers,
    firmware: null,
    valid_checksum: true,
    source: 'browser-gamepad',
  };
  const name = String(gp.id || 'Browser gamepad').replace(/\s*\(.*?\)\s*/g, ' ').replace(/\s+/g, ' ').trim() || 'Browser gamepad';
  return { name, state };
}

async function pollTest() {
  const root = app.liveRoot;
  if (!root || !root.isConnected) return;
  const browser = readBrowserGamepadState();
  try {
    const res = await api('/api/test-live' + (app.guideOnly ? '?prefer=ds4' : ''), { quiet: true });
    if (root !== app.liveRoot) return;
    if (res.available) updateTester(root, res.state, res);
    else if (browser) updateTester(root, browser.state, { name: browser.name });
    else {
      if (root.dataset.built !== '1') buildTester(root);
      setTesterMessage(root, unavailableHint(res.error));
    }
  } catch (e) {
    if (root !== app.liveRoot) return;
    if (browser) updateTester(root, browser.state, { name: browser.name });
    else {
      if (root.dataset.built !== '1') buildTester(root);
      setTesterMessage(root, unavailableHint(e.message));
    }
  }
}

function attachLiveRoot(root) {
  stopLive();
  app.liveRoot = root;
  if (root.dataset.built !== '1') buildTester(root);
  pollTest();
  app.liveTimer = setInterval(pollTest, 100);
}

function stopLive() {
  if (app.liveTimer) { clearInterval(app.liveTimer); app.liveTimer = null; }
  app.liveRoot = null;
}

function renderLive() {
  const badge = $('#liveFirmware');
  if (badge) badge.hidden = true;
  attachLiveRoot($('#liveRoot'));
}

/* ---------- connection guide ---------- */
function guideCard(conn, g, current) {
  const icon = conn === 'bluetooth'
    ? `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="m7 7 10 10-5 4V3l5 4L7 17"/></svg>`
    : conn === 'dongle'
      ? `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 7h2"/></svg>`
      : `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 4v6m6-6v6M7 10h10v4a5 5 0 0 1-5 5 5 5 0 0 1-5-5v-4Z"/></svg>`;
  const card = el('div', { class: `guide-card ${current ? 'current' : ''}` });
  card.append(el('h3', {}, el('span', { class: 'guide-conn-icon', html: icon }), g.title || conn));
  const ol = el('ol', { class: 'guide-steps' });
  for (const step of g.steps || []) ol.append(el('li', { html: highlightKeys(step) }));
  card.append(ol);
  if (g.names && g.names.length) {
    const names = el('div', { class: 'guide-names' });
    for (const n of g.names) names.append(el('span', { class: 'tag', text: n }));
    card.append(names);
  }
  if (g.mac_notes) card.append(el('div', { class: 'guide-note', text: g.mac_notes }));
  return card;
}
function highlightKeys(text) {
  return esc(text).replace(/(Home \+ [A-Za-z]+|View \+ Menu|Menu \+ View|B \+ Xbox|Y \+ Home|B \+ Home|A \+ Home|Home \+ A|Home \+ B|Home \+ Y)/g, '<kbd>$1</kbd>');
}
function guideGrid(model, curConn) {
  const guide = model.guide || {};
  const grid = el('div', { class: 'guide-grid' });
  for (const conn of ['dongle', 'bluetooth', 'wired']) {
    if (guide[conn]) grid.append(guideCard(conn, guide[conn], curConn === conn));
  }
  for (const [conn, g] of Object.entries(guide)) {
    if (!['dongle', 'bluetooth', 'wired'].includes(conn)) grid.append(guideCard(conn, g, curConn === conn));
  }
  return grid;
}

function renderGuide() {
  const root = $('#guideRoot');
  root.innerHTML = '';
  if (!app.state) return;
  const info = app.state.info;
  const head = el('div', { class: 'card guide-head' },
    el('h3', { text: info.model }),
    isMac() ? el('button', { class: 'btn btn-small', text: 'Bluetooth settings', onclick: openBluetoothSettings }) : null,
  );
  root.append(head);
  root.append(guideGrid(info, String(info.connection || '').split(' ')[0]));
}

function isMac() { return /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || ''); }
async function openBluetoothSettings() {
  try {
    await api('/api/open-bluetooth', { method: 'POST', body: {} });
    toast('Opened Bluetooth settings.', 'info', 2000);
  } catch (e) { toast(e.message, 'error'); }
}

/* ---------- input-only / guide-only view ---------- */
async function showGuideOnly(device) {
  try {
    const data = await api('/api/guide?model=' + encodeURIComponent(device.model_id));
    app.guideOnly = { device, data };
    app.state = null; app.draft = null; app.dirty = false; app.activeSessionId = null;
    stopLive();
    renderGuideOnly();
    renderDeviceList();
  } catch (e) { toast(e.message, 'error'); }
}

function renderGuideOnly() {
  const { device, data } = app.guideOnly;
  $('#emptyState').hidden = true;
  $('#deviceView').hidden = false;
  const model = data.model || {};
  const experimental = !!(device.experimental || model.config === 'experimental');
  renderHero({
    model: model.name || device.model,
    connection: device.connection,
    transport: device.transport,
    identity: device.identity,
    note: device.note,
    family: model.family,
    config: model.config || (experimental ? 'experimental' : 'guide'),
    experimental,
    guide_only: true,
  }, { guideOnly: true, experimental });
  renderExperimentalBanner(experimental);
  $('#tabs').hidden = true;
  $('#errorBanner').hidden = true;
  for (const id of ['settings', 'live', 'guide', 'backup']) {
    const panel = document.getElementById('tab-' + id);
    panel.hidden = id !== 'guide';
  }
  const root = $('#guideRoot');
  root.innerHTML = '';
  const banner = $('#guideOnlyBanner');
  banner.hidden = !device.note;
  banner.textContent = device.note || '';

  const testCard = el('div', { class: 'card test-card' });
  testCard.append(el('div', { class: 'card-head' },
    el('h3', { text: 'Test controller' }),
    el('span', { class: 'badge', text: 'Read only' }),
  ));
  const testerRoot = el('div', { class: 'tester-root' });
  testCard.append(testerRoot);
  const actions = el('div', { class: 'test-actions' });
  if (device.settings_channel) {
    actions.append(el('button', {
      class: 'btn btn-small btn-primary', text: 'Connect settings',
      onclick: () => connectSettingsForDevice(device),
    }));
  } else {
    actions.append(el('button', { class: 'btn btn-small btn-primary', text: 'Pair over Bluetooth', onclick: openBluetoothModal }));
  }
  if (isMac()) actions.append(el('button', { class: 'btn btn-small', text: 'Bluetooth settings', onclick: openBluetoothSettings }));
  testCard.append(actions);
  root.append(testCard);
  attachLiveRoot(testerRoot);

  const details = el('details', { class: 'card help-details' });
  details.append(el('summary', { text: 'Connection help' }));
  if (model.notes && model.notes.length) {
    details.append(el('ul', { class: 'model-notes' }, model.notes.map((n) => el('li', { text: n }))));
  }
  details.append(guideGrid(model, String(device.connection || '').split(' ')[0]));
  root.append(details);
  renderApplyBar();
}

/* ---------- backup & local profiles ---------- */
function loadProfiles() {
  try {
    const raw = localStorage.getItem(PROFILE_KEY);
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr : [];
  } catch (_) { return []; }
}
function saveProfiles(list) {
  try { localStorage.setItem(PROFILE_KEY, JSON.stringify(list)); } catch (_) { toast('Could not save profiles in browser storage.', 'error'); }
}
function downloadBlob(name, blob) {
  const url = URL.createObjectURL(blob);
  const a = el('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function downloadJson(name, obj) {
  downloadBlob(name, new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' }));
}
function downloadText(name, text) {
  downloadBlob(name, new Blob([text], { type: 'text/plain;charset=utf-8' }));
}

async function downloadDebugLog(btn) {
  setButtonBusy(btn, true, 'Downloading…');
  try {
    const res = await api('/api/debug-log', { busyText: 'Preparing debug log…' });
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
    downloadText(`gamesir-mac-debug-${stamp}.log`, res.content);
    toast(`Debug log downloaded from ${res.path}`, 'ok', 4500);
  } catch (e) {
    toast(e.message, 'error', 6000);
  } finally { setButtonBusy(btn, false); }
}

function renderBackup() {
  const root = $('#backupRoot');
  root.innerHTML = '';
  if (!app.state) return;
  const info = app.state.info;
  const caps = app.state.capabilities || [];

  // Device backup card
  const backupCard = el('div', { class: 'card' });
  backupCard.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: 'Controller backup' }),
    el('p', { class: 'muted', text: 'Save or restore controller settings.' }),
  )));
  const actions = el('div', { class: 'profile-actions' },
    el('button', { class: 'btn', text: 'Download backup', onclick: (ev) => downloadBackup(ev.currentTarget) }),
    el('button', { class: 'btn', text: 'Restore from file…', onclick: () => pickFile('restore') }),
    el('button', { class: 'btn btn-ghost', text: 'Copy backup as JSON', onclick: (ev) => copyBackup(ev.currentTarget) }),
  );
  if (caps.includes('factory_reset')) {
    actions.append(el('button', { class: 'btn btn-danger', text: 'Restore factory defaults…', onclick: (ev) => factoryReset(ev.currentTarget) }));
  }
  backupCard.append(actions);
  backupCard.append(el('p', { class: 'hint', style: 'margin-top:10px', text: 'Keep backups private.' }));
  root.append(backupCard);

  // Debug log card (only when started with --debug)
  if (app.debug) {
    const debugCard = el('div', { class: 'card' });
    debugCard.append(el('div', { class: 'card-head' }, el('div', {},
      el('h3', { text: 'Debug log' }),
      el('p', { class: 'muted', text: 'Recording this session. Download and share after reproducing the problem.' }),
    )));
    const pathEl = el('p', { class: 'hint', style: 'margin-bottom:10px;overflow-wrap:anywhere', text: `File: ${app.debugLogPath || '(unknown path)'}` });
    debugCard.append(pathEl);
    const debugActions = el('div', { class: 'profile-actions' },
      el('button', { class: 'btn', text: 'Download debug log', onclick: (ev) => downloadDebugLog(ev.currentTarget) }),
    );
    debugCard.append(debugActions);
    root.append(debugCard);
  }

  // Profiles card
  const profCard = el('div', { class: 'card' });
  profCard.append(el('div', { class: 'card-head' }, el('div', {},
    el('h3', { text: 'Local profiles (this Mac)' }),
    el('p', { class: 'muted', text: 'Saved in this browser.' }),
  )));
  const nameInput = el('input', { type: 'text', placeholder: 'Profile name (e.g. Racing, FPS)', id: 'profileNameInput' });
  const form = el('div', { class: 'inline-form' },
    nameInput,
    el('button', { class: 'btn btn-primary', text: 'Save current settings', onclick: () => saveProfileFromForm() }),
  );
  profCard.append(form);
  const mine = loadProfiles().filter((p) => p.model_id === info.model_id);
  const list = el('div', { class: 'profile-list', style: 'margin-top:14px' });
  if (!mine.length) {
    list.append(el('p', { class: 'hint', text: 'No profiles yet.' }));
  } else {
    for (const p of mine) {
      list.append(el('div', { class: 'profile-item' },
        el('div', {}, el('span', { class: 'pname', text: p.name }), el('span', { class: 'pdate', text: (p.created || '').replace('T', ' ') })),
        el('div', { class: 'profile-actions' },
          el('button', { class: 'btn btn-small', text: 'Load', onclick: () => loadProfile(p) }),
          el('button', { class: 'btn btn-small btn-primary', text: 'Apply now', onclick: (ev) => applyProfileNow(p, ev.currentTarget) }),
          el('button', { class: 'btn btn-small btn-danger', text: 'Delete', onclick: () => deleteProfile(p.id) }),
        ),
      ));
    }
  }
  profCard.append(list);
  const extra = el('div', { class: 'profile-actions', style: 'margin-top:14px' },
    el('button', { class: 'btn btn-small btn-ghost', text: 'Export profiles', onclick: exportProfiles, disabled: !mine.length || null }),
    el('button', { class: 'btn btn-small btn-ghost', text: 'Import profiles…', onclick: () => pickFile('profiles') }),
  );
  profCard.append(extra);
  root.append(profCard);

  // Model notes / details
  const detail = el('div', { class: 'card' });
  detail.append(el('h3', { text: 'Device details' }));
  const dl = el('dl', { class: 'kv', style: 'margin-top:12px' });
  const rows = [
    ['Model', info.model], ['Family', info.family], ['Protocol', info.protocol],
    ['Connection', info.connection], ['Transport', info.transport], ['Identity', info.identity],
    ['MAC', info.mac], ['Hardware', info.hardware_version], ['Radio', info.radio_version],
    ['Firmware', info.firmware], ['Production date', info.production_date], ['GCM version', info.gcm_version],
    ['Raw version', info.version_raw],
  ].filter(([, v]) => v !== null && v !== undefined && v !== '');
  for (const [k, v] of rows) dl.append(el('dt', { text: k }), el('dd', { text: String(v) }));
  detail.append(dl);
  root.append(detail);
}

async function downloadBackup(btn) {
  if (!app.state) return;
  setButtonBusy(btn, true, 'Preparing…');
  try {
    const res = await api('/api/backup', { busyText: 'Preparing backup…' });
    const name = `gamesir-${app.state.info.model_id}-backup-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.json`;
    downloadJson(name, res.backup);
    toast('Backup downloaded.', 'ok');
  } catch (e) { toast(e.message, 'error'); }
  finally { setButtonBusy(btn, false); }
}
async function copyBackup(btn) {
  setButtonBusy(btn, true, 'Copying…');
  try {
    const res = await api('/api/backup', { busyText: 'Preparing backup…' });
    await navigator.clipboard.writeText(JSON.stringify(res.backup, null, 2));
    toast('Backup copied to clipboard.', 'ok');
  } catch (e) { toast('Could not copy backup: ' + e.message, 'error'); }
  finally { setButtonBusy(btn, false); }
}
function pickFile(mode) {
  app.fileMode = mode;
  const input = $('#fileInput');
  input.value = '';
  input.click();
}
async function handleFilePicked(ev) {
  const file = ev.target.files && ev.target.files[0];
  if (!file) return;
  let text;
  try { text = await file.text(); } catch (e) { toast('Could not read file.', 'error'); return; }
  let data;
  try { data = JSON.parse(text); } catch (e) { toast('That file is not valid JSON.', 'error'); return; }
  if (app.fileMode === 'restore') {
    showLoadingOverlay('Restoring backup…', 'Writing settings to the controller and reading them back.');
    try {
      const res = await api('/api/restore', { method: 'POST', body: { backup: data }, quiet: true });
      const st = res.state || res;
      applyStateResponse({ ...st, session_id: res.session_id || st.session_id, demo: res.demo !== undefined ? res.demo : st.demo });
      hideLoadingOverlay();
      const summary = `Restored. Written: ${(res.written || []).length}, skipped: ${(res.skipped || []).length}, remaining diff: ${Object.keys(res.remaining_diff || {}).length}`;
      toast(summary, 'ok', 6000);
    } catch (e) {
      hideLoadingOverlay();
      toast(e.message, 'error', 6000);
    }
  } else if (app.fileMode === 'profiles') {
    const incoming = Array.isArray(data) ? data : (Array.isArray(data.profiles) ? data.profiles : null);
    if (!incoming) { toast('No profiles found in that file.', 'error'); return; }
    const current = loadProfiles();
    const ids = new Set(current.map((p) => p.id));
    let added = 0;
    for (const p of incoming) {
      if (!p || typeof p.name !== 'string' || !p.settings) continue;
      const copy = clone(p);
      if (!copy.id || ids.has(copy.id)) copy.id = 'p_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
      ids.add(copy.id);
      current.push(copy); added++;
    }
    saveProfiles(current);
    renderBackup();
    toast(`Imported ${added} profile${added === 1 ? '' : 's'}.`, 'ok');
  }
}
function saveProfileFromForm() {
  if (!app.state) return;
  const input = $('#profileNameInput');
  const name = (input.value || '').trim() || `${app.state.info.model} profile`;
  const profiles = loadProfiles();
  profiles.unshift({
    id: 'p_' + Math.random().toString(36).slice(2) + Date.now().toString(36),
    name, model_id: app.state.info.model_id,
    created: new Date().toISOString().slice(0, 16),
    settings: clone(app.draft),
  });
  saveProfiles(profiles);
  input.value = '';
  renderBackup();
  toast(`Saved profile “${name}”.`, 'ok', 2200);
}
function loadProfile(p) {
  if (!app.state) return;
  app.draft = clone(p.settings);
  app.dirty = !deepEqual(app.draft, app.state.settings);
  setTab('settings');
  renderSettings();
  toast(`Loaded “${p.name}” into the editor. Apply to write it to the controller.`, 'info');
}
async function applyProfileNow(p, btn) {
  if (!app.state) return;
  setButtonBusy(btn, true, 'Applying…');
  showLoadingOverlay(`Applying “${p.name}”…`, 'Writing settings to the controller and reading them back.');
  try {
    const res = await api('/api/apply', { method: 'POST', body: { patch: p.settings }, quiet: true });
    applyStateResponse(res);
    hideLoadingOverlay();
    toast(`Applied profile “${p.name}” and verified.`, 'ok');
  } catch (e) {
    hideLoadingOverlay();
    toast(e.message, 'error', 6000);
  } finally { setButtonBusy(btn, false); }
}
function deleteProfile(id) {
  const profiles = loadProfiles().filter((p) => p.id !== id);
  saveProfiles(profiles);
  renderBackup();
  toast('Profile deleted.', 'info', 1800);
}
function exportProfiles() {
  if (!app.state) return;
  const mine = loadProfiles().filter((p) => p.model_id === app.state.info.model_id);
  downloadJson(`gamesir-${app.state.info.model_id}-profiles.json`, { format: 'gamesir-mac-profiles/1', profiles: mine });
  toast('Profiles exported.', 'ok', 2000);
}
async function factoryReset(btn) {
  if (!app.state) return;
  const ok = window.confirm('Restore the controller’s factory defaults? This overwrites all settings on the pad. Download a backup first if you might want them back.');
  if (!ok) return;
  setButtonBusy(btn, true, 'Resetting…');
  showLoadingOverlay('Restoring factory defaults…', 'This can take a few seconds. Keep the controller connected.');
  try {
    const res = await api('/api/reset', { method: 'POST', body: { confirm: true }, quiet: true });
    applyStateResponse(res);
    hideLoadingOverlay();
    toast('Factory defaults restored.', 'ok');
  } catch (e) {
    hideLoadingOverlay();
    toast(e.message, 'error', 6000);
  } finally { setButtonBusy(btn, false); }
}

/* ---------- Bluetooth pairing modal ---------- */
async function openBluetoothModal() {
  const container = el('div', {});
  container.append(el('p', { class: 'muted', text: 'Scanning for GameSir Bluetooth settings channels (Android mode).' }));
  container.append(el('p', { class: 'hint', style: 'margin-top:6px' },
    'Use Connect here for settings — don’t pair the GameSir entry in System Settings first. For play, pair DS4/Switch in System Settings.'));
  const list = el('div', { class: 'scan-list' }, el('div', { class: 'hint' }, el('span', { class: 'spinner' }), 'Scanning…'));
  container.append(list);
  showModal('Pair over Bluetooth', container);
  try {
    const res = await api('/api/bluetooth/scan?timeout=6');
    list.innerHTML = '';
    if (!res.devices.length) {
      list.append(el('p', { class: 'hint', text: 'Nothing found. Hold Home + A for 2 s (Android mode), disconnect any GameSir entry in System Settings, then scan again.' }));
      return;
    }
    for (const d of res.devices) {
      list.append(el('div', { class: 'scan-item' },
        el('div', {}, el('div', { class: 'scan-name', text: d.name || 'Unnamed GameSir device' }), el('div', { class: 'scan-addr', text: `${d.address}${d.rssi != null ? ' · RSSI ' + d.rssi : ''}` })),
        el('button', { class: 'btn btn-small btn-primary', text: 'Connect', onclick: () => connectBluetooth(d.address) }),
      ));
    }
  } catch (e) {
    list.innerHTML = '';
    list.append(el('p', { class: 'banner banner-error', text: e.message }));
    list.append(el('p', { class: 'hint', text: 'Allow Bluetooth for Terminal/Python in System Settings → Privacy & Security.' }));
  }
}
async function connectBluetooth(address) {
  closeModal();
  showLoadingOverlay('Connecting over Bluetooth…', 'Keep the controller awake. This can take up to 10 seconds.');
  try {
    const res = await api('/api/bluetooth/connect', { method: 'POST', body: { address }, quiet: true });
    applyStateResponse(res);
    await loadDevices(true, true).catch(() => {});
    hideLoadingOverlay();
    toast('Connected over Bluetooth and read settings.', 'ok');
  } catch (e) {
    hideLoadingOverlay();
    toast(e.message, 'error', 8000);
  }
}

/* ---------- model guide modal ---------- */
async function openModelGuide(modelId) {
  showModal('Pairing guide', el('div', { class: 'loading-row', style: 'border:0;padding:18px 4px' },
    el('span', { class: 'spinner' }), el('span', { text: 'Loading pairing guide…' }),
  ));
  try {
    const data = await api('/api/guide?model=' + encodeURIComponent(modelId), { quiet: true });
    const m = data.model;
    const body = el('div', {});
    if (m) {
      body.append(el('p', { class: 'muted', text: `${m.family} · ${m.protocol} protocol · ${m.config === 'full' ? 'full settings supported' : 'connection guidance only'}` }));
      if (m.notes && m.notes.length) body.append(el('ul', { class: 'model-notes' }, m.notes.map((n) => el('li', { text: n }))));
    }
    const grid = el('div', { class: 'guide-grid', style: 'margin-top:14px' });
    for (const conn of ['dongle', 'bluetooth', 'wired']) {
      if (data.guide[conn]) grid.append(guideCard(conn, data.guide[conn], false));
    }
    for (const [conn, g] of Object.entries(data.guide)) {
      if (!['dongle', 'bluetooth', 'wired'].includes(conn)) grid.append(guideCard(conn, g, false));
    }
    body.append(grid);
    if (isMac()) {
      body.append(el('div', { style: 'margin-top:14px' },
        el('button', { class: 'btn btn-small', text: 'Open macOS Bluetooth settings', onclick: () => { closeModal(); openBluetoothSettings(); } })));
    }
    showModal(m ? m.name + ' — pairing guide' : 'Pairing guide', body);
  } catch (e) {
    showModal('Pairing guide', el('p', { class: 'banner banner-error', text: e.message }));
    toast(e.message, 'error');
  }
}

/* ---------- master render ---------- */
function renderAll() {
  if (app.guideOnly) { renderGuideOnly(); return; }
  if (!app.state) {
    $('#deviceView').hidden = true;
    $('#emptyState').hidden = !app.booted;
    renderExperimentalBanner(false);
    renderApplyBar();
    return;
  }
  $('#emptyState').hidden = true;
  $('#deviceView').hidden = false;
  $('#tabs').hidden = false;
  $('#guideOnlyBanner').hidden = true;
  const info = app.state.info;
  renderExperimentalBanner(!!(info.experimental || info.config === 'experimental'));
  renderHero({ ...info, demo: app.state.demo }, { capabilities: app.state.capabilities || [] });
  updateTabs();
  if (app.activeTab === 'backup' && !(app.state.capabilities || []).includes('backup')) app.activeTab = 'settings';
  stopLive();
  setTab(app.activeTab);
  renderSettings();
  renderGuide();
  if (app.activeTab === 'backup') renderBackup();
}

/* ---------- events ---------- */
async function toggleDemo(btn) {
  if (!app.demoAllowed) return;
  setButtonBusy(btn, true, app.demo ? 'Leaving…' : 'Starting…');
  try {
    const res = await api('/api/demo', { method: 'POST', body: { enabled: !app.demo }, busyText: app.demo ? 'Leaving demo mode…' : 'Starting demo mode…' });
    app.devices = res.devices || [];
    app.demo = !!res.demo;
    if (app.demo) {
      app.guideOnly = null;
      const active = app.devices.find((d) => d.active);
      if (active) {
        await loadState(active.session_id, true);
      }
      toast('Demo mode: simulated Super Nova and Nova 2 Lite loaded.', 'info');
    } else {
      app.state = null; app.draft = null; app.dirty = false; app.activeSessionId = null; app.guideOnly = null;
      renderAll();
      await loadDevices(true, true);
      toast('Demo mode off.', 'info', 1800);
    }
    renderDeviceList();
  } catch (e) { toast(e.message, 'error'); }
  finally { setButtonBusy(btn, false); applyServerFlags(); }
}

function wireEvents() {
  $('#refreshBtn').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    setButtonBusy(btn, true, 'Rescanning…');
    try {
      await loadDevices(true);
      if (app.state) await loadState(app.activeSessionId, true);
      await refreshSystem();
      toast('Rescanned controllers.', 'info', 1800);
    } catch (e) { toast(e.message, 'error'); }
    finally { setButtonBusy(btn, false); }
  });
  $('#demoBtn').addEventListener('click', (ev) => toggleDemo(ev.currentTarget));
  $('#emptyDemoBtn').addEventListener('click', (ev) => { if (!app.demo) toggleDemo(ev.currentTarget); });
  $('#emptyGuideBtn').addEventListener('click', () => openModelGuide('supernova'));
  $('#emptyPairBtn').addEventListener('click', openBluetoothModal);
  $('#debugBtn').addEventListener('click', (ev) => downloadDebugLog(ev.currentTarget));
  $('#scanBtBtn').addEventListener('click', openBluetoothModal);
  $('#applyBtn').addEventListener('click', applyChanges);
  $('#discardBtn').addEventListener('click', discardChanges);
  $('#fileInput').addEventListener('change', handleFilePicked);
  $('#tabs').addEventListener('click', (ev) => {
    const btn = ev.target.closest('.tab');
    if (!btn || btn.disabled) return;
    setTab(btn.dataset.tab);
  });
  $('#modalRoot').addEventListener('click', (ev) => {
    if (ev.target.closest('[data-close]')) closeModal();
  });
  window.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') closeModal(); });
  window.addEventListener('beforeunload', (ev) => {
    if (app.dirty) { ev.preventDefault(); ev.returnValue = ''; }
  });
}

async function boot() {
  wireEvents();
  try {
    const ping = await api('/api/ping');
    app.demo = !!ping.demo;
    app.demoAllowed = !!ping.demo_allowed;
    app.debug = !!ping.debug;
    app.debugLogPath = ping.debug_log || null;
    applyServerFlags();
  } catch (e) {
    toast(e.message, 'error', 8000);
  }
  try {
    const models = await api('/api/models');
    app.models = models.models || [];
  } catch (_) { app.models = []; }
  renderModelList();
  await refreshSystem();
  await loadDevices(true);
  // Poll for hot-plugged controllers so the app connects seamlessly.
  setInterval(() => {
    if (!document.hidden && !app.guideOnly) {
      loadDevices(false, true).catch(() => {});
    }
  }, 2500);
}

boot();
