import RFB from '../vendor/novnc/core/rfb.js';
import { Terminal } from '../vendor/xterm/xterm.mjs';
import { FitAddon } from '../vendor/xterm/addon-fit.mjs';
import { gen } from './wall.js';
import { E2EEClient, E2EERelayTransport } from './e2ee.js';

const RELAY_HOST = document.querySelector('meta[name="rdx-relay-host"]')?.content || '';
let RELAY_TX = null;
let RELAY_SAS = '';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const FA = ['mon', 'term', 'user', 'shield', 'dash', 'home', 'srv', 'cpu', 'mem'];
const ico = (n, x = '') => `<svg class="i${FA.includes(n) ? ' fa' : ''}"${x ? ` style="${x}"` : ''}><use href="#${n}"/></svg>`;
const wsurl = p => { const u = new URL(p, location.href); u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:'; return u.href; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const fb = (b, d = 1) => { if (!b && b !== 0) return '—'; if (b >= 1e12) return (b / 1e12).toFixed(d) + ' TB'; if (b >= 1e9) return (b / 1e9).toFixed(b >= 1e10 ? 0 : d) + ' GB'; if (b >= 1e6) return (b / 1e6).toFixed(0) + ' MB'; return Math.round(b / 1e3) + ' KB'; };
const rate = b => b >= 1e6 ? [(b / 1e6).toFixed(1), 'MB/s'] : [Math.round(b / 1e3), 'KB/s'];
const fup = s => { s = Math.floor(s || 0); const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60); return d ? `${d}d ${h}h ${m}m` : h ? `${h}h ${m}m` : `${m}m`; };
const ago = ts => { const s = Math.max(0, Date.now() / 1000 - ts); if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + ' min ago'; if (s < 86400) return Math.floor(s / 3600) + ' h ago'; return Math.floor(s / 86400) + ' d ago'; };
const greet = () => { const h = new Date().getHours(); return h < 5 ? 'Good night' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'; };

/* PWA safe-area flags */
const isStandalone = navigator.standalone || window.matchMedia?.('(display-mode: standalone)')?.matches;
if (isStandalone) document.documentElement.dataset.pwa = 'standalone';
if (navigator.standalone) document.documentElement.dataset.iosPwa = '1';

/* E2EE WebSocket adapter for noVNC */
const NativeWS = window.WebSocket;
window.WebSocket = function(url, protocols) {
  if (typeof url === 'string' && url.startsWith('rdx-e2ee://') && RELAY_TX) {
    return RELAY_TX.createVncSocket();
  }
  return protocols !== undefined ? new NativeWS(url, protocols) : new NativeWS(url);
};
window.WebSocket.prototype = NativeWS.prototype;
window.WebSocket.CONNECTING = 0; window.WebSocket.OPEN = 1; window.WebSocket.CLOSING = 2; window.WebSocket.CLOSED = 3;

/* Base64url helpers for WebAuthn */
const b64uToBuf = s => {
  const pad = '='.repeat((4 - (s.length % 4)) % 4);
  const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/') + pad);
  return Uint8Array.from(bin, c => c.charCodeAt(0)).buffer;
};
const bufToB64u = buf => {
  const bytes = new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
};

/* ---------------- Preferences ---------------- */
const D = {
  t: 'au', ac: '#4d8dff', atint: 's', sat: 1.6, wp: 0, wpv: 0, dim: 18, bl: 16, gs: 'r', r: 1, den: 1,
  fs: 13, cur: 'b', sw: 1.7, sb: 'l', ifont: 'g', mot: true, tbg: 'g',
  rec: true, clip: true, qual: 'balanced', pad: 'direct', dtbPos: 'top', idleMin: 0, rmot: false, hc: false, kbarOpen: false, cursorMode: 'most',
};
let P = { ...D };
try { P = { ...D, ...JSON.parse(localStorage.getItem('rdx.prefs') || '{}') }; } catch {}
let saveT;
function savePrefs(immediate = false) {
  try { localStorage.setItem('rdx.prefs', JSON.stringify(P)); } catch {}
  clearTimeout(saveT);
  if (immediate) {
    if (S.auth === 'app') return api('prefs', { method: 'PUT', body: P }).catch(() => {});
    return Promise.resolve();
  }
  saveT = setTimeout(() => { if (S.auth === 'app') api('prefs', { method: 'PUT', body: P }).catch(() => {}); }, 600);
}

const AC = [
  ['Cobalt', '#4d8dff'], ['Indigo', '#6e6aff'], ['Emerald', '#30d158'], ['Teal', '#2ec4b6'],
  ['Rose', '#ff4d6d'], ['Amber', '#ff9f0a'], ['Violet', '#a855f7'], ['Slate', '#64748b'],
];
const WPK = [['Peaks', 'p'], ['Dunes', 'd'], ['Coast', 'c'], ['City', 'y'], ['Forest', 'f']];
const SOL = 5, UPI = 6;
const FN = {
  g: "'Geist','Inter',-apple-system,'Segoe UI',sans-serif",
  i: "'Inter',-apple-system,'Segoe UI',sans-serif",
  s: "-apple-system,BlinkMacSystemFont,'SF Pro Text','Segoe UI',Roboto,sans-serif",
};
const GA = { c: 0.14, r: 0.42, f: 0.68 };
const eff = () => P.t === 'au' ? (matchMedia('(prefers-color-scheme: light)').matches ? 'lt' : 'dk') : P.t;
const onc = h => { const n = parseInt(h.slice(1), 16); return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) > 165 ? '#10141c' : '#ffffff'; };

/* ---------------- Device / Layout ---------------- */
let DV = 'dt';
const coarse = () => matchMedia('(pointer:coarse)').matches;
function calcDV() {
  const fr = $('#app');
  const w = (fr && fr.clientWidth) ? fr.clientWidth : innerWidth;
  const h = (fr && fr.clientHeight) ? fr.clientHeight : innerHeight;
  if (w > h && w < 940 && h <= 540) return 'pl';
  if (w < 700) return 'pp';
  if (h > w && w < 1050) return 'tp';
  if (w < 900) return 'tl';
  return (coarse() && w < 1100) ? 'tl' : 'dt';
}
const mob = () => DV === 'pp' || DV === 'tp';
const touch = () => coarse() || DV !== 'dt';
const WS = ['rd', 'tm'];

/* ---------------- State ---------------- */
const S = {
  auth: 'boot', user: null, view: 'ov', hs: 'o', pfc: 'ap', pfp: '',
  sys: null, rtt: [], events: [], terms: [], tab: null,
  sessions: [], trusted: [], history: [], services: [], diag: null, pa: null,
  mfa: { enabled: false, backup_codes_remaining: 0, setup: null, backupCodes: null },
  checkup: null, viewOnly: false, userViewOnly: false, monitors: [], activeMon: localStorage.getItem('rdx.mon') || '',
  passkeys: [], shortcuts: [], shortcutSuggestions: [], monitors: [],
  dlg: null, off: false, mfaTicket: '', loginUser: '', loginPass: '', tmSelect: false, tmClosed: false, mods: { ctrl: 0, alt: 0, shift: 0, sup: 0 },
  msg: '', sc: false, sbOpen: false, tbExp: false,
  updateInfo: null, updateStatus: null, updateChecking: false, updateBusy: false,
};

const NAV_GROUPS = [
  ['WORKSPACE', [['ov', 'dash', 'Overview'], ['rd', 'mon', 'Remote desktop'], ['tm', 'term', 'Terminal']]],
  ['SYSTEM', [['mo', 'act', 'Monitoring'], ['pa', 'globe', 'Public access']]],
  ['ACCOUNT', [['sd', 'devices', 'Sessions & devices'], ['se', 'shield', 'Security'], ['pf', 'set', 'Preferences']]],
];
const VIEWS = {
  ov: 'Overview', rd: 'Remote desktop', tm: 'Terminal', mo: 'Monitoring',
  pa: 'Public access', sd: 'Sessions & devices', se: 'Security', pf: 'Preferences', pr: 'Profile',
};

async function api(path, { method = 'GET', body, raw } = {}) {
  const h = { 'X-RDX': '1' };
  if (body !== undefined && !raw) h['Content-Type'] = 'application/json';
  const r = await fetch('api/' + path, {
    method, credentials: 'same-origin', headers: h,
    body: raw ? raw : body !== undefined ? JSON.stringify(body) : undefined,
  });
  const ct = r.headers.get('content-type') || '';
  const j = ct.includes('json') ? await r.json().catch(() => null) : null;
  if (!r.ok) {
    if (r.status === 401 && S.auth === 'app') { S.auth = 'login'; S.user = null; render(); }
    throw Object.assign(new Error(j?.error || r.statusText || 'Request failed'), { status: r.status, data: j });
  }
  return j;
}

/* ---------------- Toast & Modals ---------------- */
let toastT;
function toast(msg, bad = false) {
  let t = $('.toast');
  if (!t) { t = document.createElement('div'); $('.fr')?.appendChild(t); }
  t.className = 'gp toast' + (bad ? ' bad' : '');
  t.textContent = msg;
  clearTimeout(toastT);
  toastT = setTimeout(() => t?.remove(), 3200);
}

function openDlg(d) { S.dlg = d; renderModal(); }
function closeDlg() { S.dlg = null; $('#rdx-mod')?.remove(); }

/* ---------------- Wallpaper & Theme ---------------- */
const WC = {}, WPP = {};
let _wpTok = 0, _wpLoadedUrl = '', _wpLoadingUrl = '';
const wpApiUrl = v => new URL('api/wallpaper?v=' + encodeURIComponent(v), document.baseURI).href;
const wk = i => i + (eff() === 'dk' ? 'd' : 'l');
function needWp(i, cb) {
  const k = wk(i);
  if (WC[k]) { cb && cb(); return; }
  if (WPP[k]) return;
  WPP[k] = 1;
  gen(WPK[i][1], eff() === 'dk', u => {
    WC[k] = u;
    $$(`[data-wk="${k}"]`).forEach(e => e.style.setProperty('--c', `url(${u})`));
    cb && cb();
  });
}

const brandSrc = () => `assets/brand/brand-${eff() === 'lt' ? 'light' : 'dark'}.svg`;
const brandImg = (cls = 'brand') => `<img class="${cls}" src="${brandSrc()}" alt="RemotelyDEX" width="64" height="64" decoding="async">`;

function syncSidebarState(fr = $('#app')) {
  if (!fr) return;
  const isMob = mob();
  const isNarrow = !isMob && DV !== 'pl' && fr.clientWidth > 0 && fr.clientWidth <= 899;
  const isRail = !isMob && (DV === 'pl' ? true : (isNarrow ? !S.tbExp : P.sb === 'i'));
  fr.classList.toggle('rail', isRail);
  fr.classList.toggle('sb-open', isMob && !!S.sbOpen);
  const appEl = $('.app', fr);
  if (appEl) appEl.classList.toggle('sb-exp', isNarrow && !!S.tbExp);
  const tog = $('.sb-tog', fr);
  if (tog) {
    tog.setAttribute('aria-expanded', String(isMob ? !!S.sbOpen : !isRail));
    tog.setAttribute('aria-label', isMob ? 'Close navigation menu' : (isRail ? 'Expand sidebar' : 'Collapse sidebar'));
    tog.setAttribute('title', isMob ? 'Close menu' : (isRail ? 'Expand sidebar' : 'Collapse sidebar'));
  }
  $$('.mob-nav-btn', fr).forEach(b => b.setAttribute('aria-expanded', String(!!S.sbOpen)));
}

function applyTheme() {
  const light = eff() === 'lt';
  const fr = $('#app');
  document.body.classList.toggle('lt', light);
  document.body.classList.toggle('dk', !light);
  if (fr) {
    fr.classList.toggle('lt', light);
    fr.classList.toggle('dk', !light);
    syncSidebarState(fr);
    fr.classList.toggle('nm', !P.mot);
    const s = fr.style;
    s.setProperty('--ac', P.ac);
    s.setProperty('--on', onc(P.ac));
    s.setProperty('--bl', P.bl + 'px');
    s.setProperty('--r', P.r);
    s.setProperty('--pd', P.den);
    s.setProperty('--sw', P.sw);
    s.setProperty('--fs', P.fs + 'px');
    s.setProperty('--ga', GA[P.gs] ?? 0.42);
    s.setProperty('--satf', P.sat ?? 1.6);
    fr.classList.toggle('tint-s', P.atint === 's');
    fr.classList.toggle('tint-v', P.atint === 'v');
    if (RD_INST) RD_INST.syncPos();
    s.setProperty('--ui', FN[P.ifont] || FN.g);
    s.setProperty('--dim', (P.dim || 0) / 100);
    const wpi = $('.wpi', fr);
    if (P.wp === SOL) {
      ++_wpTok;
      _wpLoadingUrl = '';
      s.setProperty('--wp', 'none');
      s.setProperty('--dim', '1');
      wpi?.classList.add('ready');
    } else if (P.wp === UPI && P.wpv) {
      const wpUrl = wpApiUrl(P.wpv);
      if (_wpLoadedUrl === wpUrl) {
        s.setProperty('--wp', `url("${wpUrl}")`);
        wpi?.classList.add('ready');
      } else if (_wpLoadingUrl !== wpUrl) {
        _wpLoadingUrl = wpUrl;
        const tok = ++_wpTok;
        const im = new Image();
        const done = () => {
          if (tok !== _wpTok) return;
          _wpLoadedUrl = wpUrl;
          _wpLoadingUrl = '';
          const f = $('#app');
          if (f) {
            f.style.setProperty('--wp', `url("${wpUrl}")`);
            $('.wpi', f)?.classList.add('ready');
          }
        };
        im.onload = () => { if (im.decode) im.decode().then(done, done); else done(); };
        im.onerror = () => { if (tok === _wpTok) { _wpLoadingUrl = ''; $('.wpi', $('#app'))?.classList.add('ready'); } };
        im.src = wpUrl;
      }
    } else {
      const idx = clamp(P.wp, 0, WPK.length - 1);
      const k = wk(idx);
      _wpLoadingUrl = '';
      if (WC[k]) {
        ++_wpTok;
        s.setProperty('--wp', `url(${WC[k]})`);
        wpi?.classList.add('ready');
      } else {
        const tok = ++_wpTok;
        needWp(idx, () => {
          if (tok !== _wpTok) return;
          const f = $('#app');
          if (f && WC[k]) {
            f.style.setProperty('--wp', `url(${WC[k]})`);
            $('.wpi', f)?.classList.add('ready');
          }
        });
      }
    }
  }
  const bsrc = brandSrc();
  $$('img.brand').forEach(img => {
    if (img.getAttribute('src') !== bsrc) img.setAttribute('src', bsrc);
  });
  const meta = $('meta[name="theme-color"]');
  if (meta) meta.content = light ? '#dfe5ef' : '#07090e';
}

/* ---------------- Shared Builders ---------------- */
let cid = 0;
function area(a, h = 56, o = {}) {
  a = a && a.length > 1 ? a : [0, 0];
  const id = 'ga' + (cid++), n = a.length;
  const p = a.map((v, i) => (i * 300 / (n - 1)).toFixed(1) + ',' + (h - clamp(v, 0, 100) * h / 100).toFixed(1)).join(' ');
  return `<svg class="chart${o.fx ? ' fx' : ''}"${o.fx ? '' : ` style="height:${h}px"`} viewBox="0 0 300 ${h}" preserveAspectRatio="none">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var(--ac);stop-opacity:${o.op || .34}"/><stop offset="1" style="stop-color:var(--ac);stop-opacity:0"/></linearGradient></defs>
    <g stroke="var(--sep)" vector-effect="non-scaling-stroke"><path d="M0 ${h * .25}H300M0 ${h * .5}H300M0 ${h * .75}H300"/></g>
    <polygon points="0,${h} ${p} 300,${h}" fill="url(#${id})"/>
    <polyline points="${p}" fill="none" stroke="var(--ac)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
  </svg>`;
}
const norm = a => { const m = Math.max(1, ...a) * 1.25; return a.map(v => v * 100 / m); };
const donut = pct => `<svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="14" fill="none" stroke="var(--fill)" stroke-width="4.5"/><circle cx="18" cy="18" r="14" fill="none" stroke="var(--ac)" stroke-width="4.5" stroke-linecap="round" pathLength="100" stroke-dasharray="${pct} 100"/></svg>`;
const cores = a => `<div class="cores">${(a && a.length ? a : [0, 0, 0, 0]).map(h => `<i style="--h:${clamp(h, 2, 100)}%"></i>`).join('')}</div>`;
const card = (t, ic, meta, body, cls = '') => `<div class="gc cd ${cls}"><div class="ch">${ico(ic)}<b>${t}</b><em>${meta || ''}</em></div>${body}</div>`;
const A = (a, v = '', k = '') => `data-a="${a}"${v !== '' ? ` data-v="${esc(v)}"` : ''}${k ? ` data-k="${k}"` : ''}`;
const hdr = (t, sub, r = '') => `<div class="hd"><div><h2>${t}</h2>${sub ? `<p>${sub}</p>` : ''}</div><div class="hd-act">${r}</div></div>`;
const seg = (k, o) => `<div class="sg">${o.map(([v, l]) => `<button class="${P[k] == v ? 'on' : ''}" ${A('pref', v, k)}>${l}</button>`).join('')}</div>`;
const tgl = k => `<div class="s2${P[k] ? ' on' : ''}" ${A('tog', '', k)}><i></i></div>`;
const prow = (t, d, c, h) => `<div class="pr${h ? ' h' : ''}"><div><b>${t}</b>${d ? `<em>${d}</em>` : ''}</div>${h ? `<div>${c}</div>` : c}</div>`;
const rng = (k, mx) => `<input type="range" min="0" max="${mx}" value="${P[k]}" data-i="rng" data-k="${k}">`;
const kc = a => `<span class="kc">${a.map(k => `<i>${k}</i>`).join('')}</span>`;
const sws = () => `<div class="sw">${AC.map(([n, c]) => `<i class="${P.ac === c ? 'on' : ''}" style="--c:${c}" title="${n}" ${A('pref', c, 'ac')}>${P.ac === c ? ico('chk', 'color:' + onc(c)) : ''}</i>`).join('')}</div><div class="cust"><input type="color" value="${P.ac}" data-i="acc"><span>Custom color</span><code>${P.ac.toUpperCase()}</code></div>`;
const wps = () => {
  WPK.forEach((_, i) => needWp(i));
  return `<div class="wp">${WPK.map((w, i) => {
    const k = wk(i);
    return `<div class="${P.wp === i ? 'on' : ''}" data-wk="${k}" style="--c:${WC[k] ? `url(${WC[k]})` : '#3a3f4a'}" ${A('pref', i, 'wp')}><small>${w[0]}</small></div>`;
  }).join('')}<div class="sol${P.wp === SOL ? ' on' : ''}" ${A('pref', SOL, 'wp')}><small>Solid</small></div>${P.wpv ? `<div class="${P.wp === UPI ? 'on' : ''}" style="--c:url(&quot;${wpApiUrl(P.wpv)}&quot;)" ${A('pref', UPI, 'wp')}><small>Yours</small></div>` : ''}<div class="up" title="Upload wallpaper" ${A('wpup')}>${ico('up')}</div></div>${P.wpv ? `<span class="rm" ${A('wprm')}>Remove uploaded wallpaper</span>` : ''}`;
};
const avatarImg = u => u && u.avatar ? `<img src="api/profile/avatar?v=${u.avatar}" alt="">` : esc((u?.display || '?').trim().charAt(0).toUpperCase());
const rtt = () => { const a = S.rtt.slice(-5).sort((x, y) => x - y); return a.length ? a[a.length >> 1] : 0; };
const statusPill = () => `<span class="gp st">${ico('wifi')}${S.off ? 'Offline' : 'Connected'} <em>${S.off ? '' : rtt() + ' ms'}</em></span>`;
const AUD = () => S.sys?.audio || { available: false, muted: null };
const mutLbl = () => AUD().available && AUD().muted ? 'Unmute' : 'Mute';
const qa = () => `<div class="qg">${[['lock', 'Lock', 'lock'], ['vol', mutLbl(), 'mute'], ['moon', 'Sleep', 'sleep'], ['rst', 'Restart', 'restart'], ['pow', 'Shut down', 'shutdown'], ['log', 'Sign out', 'logout']].map(([i, l, a]) => `<div class="qb${a === 'mute' && !AUD().available ? ' na' : ''}" ${A('qa', a)}>${ico(i)}${l}</div>`).join('')}</div>`;
const EVI = { login: 'log', terminal: 'term', power: 'pow', security: 'shield', action: 'lock', account: 'user', desktop: 'mon' };
const evList = (n = 4) => S.events.length ? `<div class="tl2">${S.events.slice(0, n).map(e => `<div class="ar">${ico(EVI[e.kind] || 'clk')}<div><b>${esc(e.msg)}</b><em>${ago(e.ts)}</em></div></div>`).join('')}</div>` : `<div class="empty">No activity yet</div>`;
const procs = n => {
  const p = (S.sys?.procs || []).slice(0, n);
  return `<div class="pt"><div class="th"><span>Process</span><span>CPU</span><span>Memory</span><span>PID</span></div>${p.map(x => `<div class="tr"><b>${esc(x.name)}</b><span style="display:flex;gap:9px;align-items:center"><u style="text-decoration:none;width:38px;color:var(--tx)">${x.cpu}%</u><div class="pb" style="flex:1"><i style="--w:${clamp(x.cpu * 3, 1, 100)}%"></i></div></span><span>${fb(x.mem)}</span><span>${x.pid}</span></div>`).join('') || '<div class="empty">Collecting data…</div>'}</div>`;
};
const sessRows = () => {
  const s = S.sys, d = s?.desktop;
  const dlab = d?.running ? `Active${d.clients ? ' · ' + d.clients + ' viewing' : ''}` : (d?.crashed ? 'Ended unexpectedly' : 'Not running');
  return [['mon', 'Remote desktop', dlab, 'rd'], ['term', 'Terminals', `${s?.terminals || 0} running`, 'tm']];
};
const loader = `<div class="empty"><div class="spin" style="border-color:var(--sep);border-top-color:var(--tx)"></div>Loading…</div>`;
const meter = pw => {
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s++;
  const c = ['#ff5a52', '#ff9f43', '#f2b740', '#34d27b'][Math.max(0, s - 1)];
  return `<div class="meter">${[1, 2, 3, 4].map(i => `<i class="${i <= s && pw ? 'on' : ''}" style="--c:${c}"></i>`).join('')}</div>`;
};
const pwInp = (id, ph = '', ac = 'current-password', extra = '') =>
  `<div class="pw-wrap"><input class="inp" id="${id}" type="password" placeholder="${esc(ph)}" autocomplete="${ac}" ${extra}><button type="button" class="pw-eye" tabindex="-1" title="Show or hide password" ${A('pwvis', id)}>${ico('eye')}</button></div>`;

/* ---------------- Auth & Setup Views ---------------- */
function authView(isSetup) {
  const mfaOn = !isSetup && !!S.mfaTicket;
  const unAttr = !isSetup && S.loginUser ? ` value="${esc(S.loginUser)}"` : '';
  const pwExtra = !isSetup && S.loginPass ? `value="${esc(S.loginPass)}"` : '';
  return `<div class="auth"><div class="gl acard">
    <div class="lgo">${brandImg()}</div>
    <div><h2>${isSetup ? 'Set up RemotelyDEX' : (RELAY_HOST ? 'Connect via E2EE Relay' : 'Sign in to RemotelyDEX')}</h2>
    <p>${isSetup ? 'Enter the one-time setup code shown by the installer (or run <code>--show-setup-secret</code> on the host).' : (mfaOn ? 'Password verified. Enter the 6-digit code from your authenticator app or a recovery code.' : (RELAY_HOST ? `Authenticate to establish an end-to-end encrypted session with host <code>${esc(RELAY_HOST)}</code>.` : 'Access your computer’s desktop, terminal, and controls.'))}</p></div>
    <form class="form" id="au-form" action="#" method="post">
      ${isSetup ? `<label class="fld2"><span>One-time setup code</span><input class="inp" id="au-sec" autocomplete="off" placeholder="Paste setup code"></label>` : ''}
      ${isSetup ? `<label class="fld2"><span>Display name</span><input class="inp" id="au-dn" name="name" maxlength="40" placeholder="Your name"></label>` : ''}
      <label class="fld2"><span>Username</span><input class="inp" id="au-un" name="username" maxlength="32" autocapitalize="off" autocorrect="off" spellcheck="false" autocomplete="username"${unAttr}></label>
      <label class="fld2"><span>Password</span>${pwInp('au-pw', '', isSetup ? 'new-password' : 'current-password', pwExtra)}</label>
      ${mfaOn ? `<label class="fld2"><span>Authenticator or backup code</span><input class="inp" id="au-totp" name="totp" inputmode="numeric" maxlength="14" placeholder="6-digit or recovery code" autocomplete="one-time-code" autofocus></label>` : ''}
      <div class="er" id="au-er"></div>
      <button type="submit" class="btn big" id="au-submit">${isSetup ? 'Create account & sign in' : (mfaOn ? 'Verify & sign in' : 'Sign in')}</button>
      ${!isSetup && !RELAY_HOST && window.PublicKeyCredential ? `<button type="button" class="btn big sec" ${A('walogin')}>${ico('key')}Sign in with Passkey</button>` : ''}
    </form>
    ${!isSetup ? `<div class="nt">${RELAY_HOST ? 'Protected by Ed25519 host identity verification + AES-256-GCM end-to-end encryption.' : 'Your session uses HttpOnly SameSite cookies and origin validation.'}</div>` : ''}
  </div></div>`;
}

/* ---------------- Desktop / Tablet Pages ---------------- */
function ovD() {
  const s = S.sys;
  if (!s) return hdr('Overview', 'Connecting to host…', '') + loader;
  const m = s.mem, usedP = Math.round(100 * m.used / Math.max(1, m.total)), d0 = s.disks[0];
  const [rx, rxu] = rate(s.rx_now), [tx, txu] = rate(s.tx_now);
  const dpct = d0 ? Math.round(100 * d0.used / d0.total) : 0;
  const connBadge = RELAY_TX
    ? `<span class="badge-ver" title="Ed25519 Host Key Verified: ${esc(RELAY_TX.e2ee?.hostFingerprint || '')}"><i></i>Host verified · SAS ${esc(RELAY_SAS)}</span>`
    : (s.vpn?.vpn_detected ? `<span class="tag ok">Private VPN (${esc(s.vpn.interfaces.join(', ') || 'Tailscale')})</span>` : `<span class="tag ac">Local / Direct</span>`);
  const paBadge = S.pa?.enabled ? `<span class="tag warn" ${A('go', 'pa')} style="cursor:pointer">Public ON</span>` : `<span class="tag" ${A('go', 'pa')} style="cursor:pointer">Public OFF</span>`;

  return hdr('Overview', `${esc(s.hostname)} · ${esc(s.os)}`, `<div class="gp srch" ${A('cp')}>${ico('srch')}<span>Search or jump to…</span><kbd>⌘K</kbd></div>${connBadge}${paBadge}${statusPill()}<span class="btn" ${A('go', 'rd')}>${ico('mon')}Open desktop</span><div class="gp ib" title="Power options" ${A('power', 'shutdown')}>${ico('pow')}</div>`) +
    `<div class="gd">` +
    card('Computer', 'srv', s.x_ok ? 'X11 Ready' : 'Headless', `<div class="host">${esc(s.hostname)}</div><div class="dl"><div><span>Distribution</span><b>${esc(s.os)}</b></div><div><span>Kernel</span><b>${esc(s.kernel)}</b></div><div><span>Uptime</span><b>${fup(s.uptime)}</b></div><div><span>Address</span><b>${esc(s.ip || '—')}</b></div></div>`, 'g-cp') +
    card('CPU', 'cpu', `${s.cores} core${s.cores === 1 ? '' : 's'}${s.temp ? ' · ' + s.temp + '°C' : ''}`, `<div style="display:flex;align-items:flex-end;justify-content:space-between"><div class="bn">${Math.round(s.cpu_now)}<i>%</i></div><small>Load ${s.load.map(x => x.toFixed(2)).join(' ')}</small></div>${area(s.cpu, 56, { fx: 1 })}${cores(s.per_core)}`, 'g-cu') +
    card('Memory', 'mem', fb(m.total), `<div class="mm"><div class="dn1">${donut(usedP)}<b>${usedP}<i>%</i></b></div><div class="mt2"><div class="bn" style="font-size:25px">${(m.used / 1e9).toFixed(1)}<i>GB</i></div><small>used of ${fb(m.total)}</small></div></div><div class="lgd1"><div><i style="--c:var(--ac)"></i>Used<b>${fb(m.used)}</b></div><div><i style="--c:var(--t3)"></i>Cached<b>${fb(m.cached)}</b></div><div><i style="--c:var(--fill)"></i>Swap<b>${m.swap_total ? fb(m.swap_used) : '—'}</b></div></div>`, 'g-mm') +
    card('Network', 'wifi', esc(s.ip || ''), `<div class="nr">${ico('adn')}<div class="nm2"><small>Download</small><b>${rx}<i>${rxu}</i></b></div>${area(norm(s.rx), 30, { op: .25 })}</div><div class="nr">${ico('aup')}<div class="nm2"><small>Upload</small><b>${tx}<i>${txu}</i></b></div>${area(norm(s.tx), 30, { op: .25 })}</div><div class="nr">${ico('act')}<div class="nm2"><small>Latency</small><b>${rtt()}<i>ms</i></b></div>${area(norm(S.rtt), 30, { op: .25 })}</div>`, 'g-nw') +
    card('Storage', 'hdd', d0 ? `${esc(d0.mount)} · ${esc(d0.fs)}` : '', d0 ? `<div class="bn">${fb(d0.used, 0).replace(' ', '')}<i>of ${fb(d0.total, 0)}</i></div><div class="seg3"><i style="--c:var(--ac);width:${dpct}%"></i><i style="--c:var(--fill);flex:1"></i></div><div class="lgd1">${s.disks.map(x => `<div><i style="--c:var(--t3)"></i>${esc(x.mount)}<b>${Math.round(100 * x.used / x.total)}% · ${fb(x.total - x.used, 0)} free</b></div>`).join('')}</div>` : '<div class="empty">No disks found</div>', 'g-so') +
    card('Quick actions', 'cmd', 'Host controls', `${qa()}`, 'g-qa') +
    card('Sessions & Shortcuts', 'mon', `${sessRows().filter(r => !/Not running|^0 /.test(r[2])).length} running`, `<div class="rows">${sessRows().map(([i, t, st, g]) => `<div class="sr">${ico(i)}<div><b>${t}</b><em>${st}</em></div><span class="gp bt" ${A('go', g)}>Open</span></div>`).join('')}</div>${S.shortcuts.length ? `<div style="display:flex;flex-wrap:wrap;gap:6px;padding-top:6px;border-top:1px solid var(--sep)">${S.shortcuts.map(x => `<span class="gp bt" style="height:28px;font-size:11.5px" ${A('launchsc', x.id)}>${ico('cmd')}${esc(x.name)}</span>`).join('')}</div>` : ''}`, 'g-se') +
    card('Recent activity', 'clk', '', evList(4), 'g-ac') +
    card('Top processes', 'act', 'Sorted by CPU', procs(6), 'g-pr') + `</div>`;
}

function moView() {
  const s = S.sys;
  if (!s) return hdr('Monitoring', 'Loading…') + loader;
  const m = s.mem || { used: 0, total: 1, cached: 0, swap_total: 0, swap_used: 0 };
  const usedP = Math.round(100 * m.used / Math.max(1, m.total));
  const [rx, rxu] = rate(s.rx_now), [tx, txu] = rate(s.tx_now);
  return hdr('Monitoring', 'Live host metrics, processes, services & diagnostics', `<span class="gp bt" ${A('perftest')}>${ico('act')}Run performance test</span><span class="gp bt" ${A('rundiag')}>${ico('info')}Run diagnostics</span>`) +
    `<div class="gd">` +
    card('CPU Utilization', 'cpu', `${s.cores} core${s.cores === 1 ? '' : 's'}${s.temp ? ' · ' + s.temp + '°C' : ''}`, `<div style="display:flex;align-items:flex-end;justify-content:space-between"><div class="bn">${Math.round(s.cpu_now)}<i>%</i></div><small>Load ${(s.load || []).map(x => x.toFixed(2)).join(' ')}</small></div>${area(s.cpu, 48, { fx: 1 })}${cores(s.per_core)}`, 'col-6') +
    card('Memory Usage', 'mem', fb(m.total), `<div class="mm"><div class="dn1">${donut(usedP)}<b>${usedP}<i>%</i></b></div><div class="mt2"><div class="bn" style="font-size:25px">${(m.used / 1e9).toFixed(1)}<i>GB</i></div><small>used of ${fb(m.total)}</small></div></div><div class="lgd1"><div><i style="--c:var(--ac)"></i>Used<b>${fb(m.used)}</b></div><div><i style="--c:var(--t3)"></i>Cached<b>${fb(m.cached)}</b></div><div><i style="--c:var(--fill)"></i>Swap<b>${m.swap_total ? fb(m.swap_used) : '—'}</b></div></div>`, 'col-6') +
    card('Network Activity', 'wifi', esc(s.ip || ''), `<div class="dl"><div><span>Download</span><b>${rx} ${rxu}</b></div><div><span>Upload</span><b>${tx} ${txu}</b></div><div><span>Latency</span><b>${rtt()} ms</b></div></div><small style="display:block;margin:6px 0 2px">Download</small>${area(norm(s.rx), 38)}<small style="display:block;margin:6px 0 2px">Upload</small>${area(norm(s.tx), 38)}`, 'col-6') +
    card('Storage Volumes', 'hdd', `${s.disks.length} mounted`, s.disks.map(d => {
      const p = Math.round(100 * d.used / Math.max(1, d.total));
      return `<div style="margin-bottom:8px"><div style="display:flex;justify-content:space-between;font-size:12px"><b>${esc(d.mount)} (${esc(d.fs)})</b><span>${p}% · ${fb(d.total - d.used, 0)} free</span></div><div class="pb" style="margin-top:4px"><i style="--w:${p}%"></i></div></div>`;
    }).join(''), 'col-6') +
    card('Top Processes', 'act', 'Sorted by CPU', procs(8), 'col-6') +
    card('System Services', 'srv', 'Read-only status', (S.services || []).map(sv => `<div class="sess">${ico('srv')}<div><b>${esc(sv.name)}</b><em>${esc(sv.description)}</em></div><span class="tag ${sv.state === 'active' ? 'ok' : ''}">${esc(sv.state)}</span></div>`).join('') || loader, 'col-6') +
    card('System & Network Diagnostics', 'info', S.diag ? 'Updated' : 'Click Run diagnostics', S.diag
      ? `<div class="dl">
          <div><span>X11 Display</span><b>${S.diag.x11_available ? 'Available' : 'Not detected'}</b></div>
          <div><span>x11vnc Binary</span><b>${S.diag.x11vnc_installed ? 'Installed' : 'Missing'}</b></div>
          <div><span>Python / FastAPI</span><b>${esc(S.diag.python_version || '—')}</b></div>
          <div><span>VPN Interfaces</span><b>${esc((S.diag.vpn?.interfaces || []).join(', ') || 'None')}</b></div>
          <div><span>Public Access</span><b>${S.diag.public_access_enabled ? 'Enabled' : 'Disabled (Default)'}</b></div>
        </div>`
      : `<div class="empty">${ico('info')}<span>Run diagnostics to inspect X11, x11vnc, VPN interfaces, and host readiness.</span></div>`, 'col-12') +
    card('Performance Benchmark', 'act', S.perf ? `Measured · ${S.perf.rtt_avg_ms} ms avg` : 'Click Run performance test', S.perf
      ? `<div class="dl">
          <div><span>RTT Latency (Measured)</span><b>${S.perf.rtt_min_ms}–${S.perf.rtt_max_ms} ms (avg ${S.perf.rtt_avg_ms} ms · jitter ${S.perf.jitter_ms} ms)</b></div>
          <div><span>CPU / Memory (Measured)</span><b>${S.perf.cpu_percent !== null ? S.perf.cpu_percent + '%' : 'Sampling'} · ${S.perf.memory_used_mb} / ${S.perf.memory_total_mb} MB</b></div>
          <div><span>Desktop Profile</span><b>${esc(S.perf.active_profile)} (${S.perf.desktop_running ? 'Streaming' : 'Idle — FPS unavailable until connected'})</b></div>
          <div><span>X11 / x11vnc</span><b>${S.perf.x11_available && S.perf.x11vnc_installed ? 'Ready' : 'Unavailable'}</b></div>
        </div><div class="row2" style="margin-top:8px"><span class="gp bt" ${A('perfdl')}>${ico('clip')}Download Report</span></div>`
      : `<div class="empty">${ico('act')}<span>Measure live RTT latency, jitter, host CPU/RAM, and desktop readiness.</span></div>`, 'col-12') +
    `</div>`;
}

function paView() {
  const pa = S.pa || { enabled: false, mode: 'auto', ddns_providers: [], honest_notes: [] };
  const diag = pa.diagnostics || {};
  return hdr('Public access', 'Optional browser access without VPN (OFF by default)', `<span class="gp bt" ${A('padiag')}>${ico('wifi')}Run network check</span>`) +
    `<div class="gd">` +
    card('Status & Public URL', 'globe', pa.enabled ? 'Enabled' : 'Disabled (Default)', `
      <div class="row2 sp">
        <div><b style="font-size:13.5px">Public Access is ${pa.enabled ? 'ON' : 'OFF'}</b><small>Private VPN (Tailscale) remains completely independent.</small></div>
        <span class="tag ${pa.enabled ? 'warn' : 'ok'}">${pa.enabled ? esc(pa.active_method) : 'Private Only'}</span>
      </div>
      ${pa.public_url ? `<div class="dl"><div><span>Public URL (pinned)</span><b><code>${esc(pa.public_url_pinned || pa.public_url)}</code></b></div><div><span>Host E2EE Fingerprint</span><b><code>${esc(pa.host_fingerprint || '—')}</code></b></div></div>
      <div class="row2"><span class="gp bt" ${A('copyurl', pa.public_url_pinned || pa.public_url)}>${ico('clip')}Copy Pinned URL</span><a class="gp bt" href="${esc(pa.public_url_pinned || pa.public_url)}" target="_blank" rel="noopener" style="text-decoration:none">${ico('globe')}Open portal</a></div>` : ''}
      <small>URL alone never grants access — full login + MFA/Passkey is always required.</small>`, 'col-6') +
    card('Network & CGNAT Diagnostics', 'act', diag.recommended_strategy || 'Not checked', `
      ${diag.summary ? `<p style="margin:0;font-size:12.5px;line-height:1.5">${esc(diag.summary)}</p>` : '<div class="empty"><span>Click "Run network check" to inspect IPv4/IPv6, CGNAT, and Direct vs. Relay suitability.</span></div>'}
      ${diag.local_ipv4 !== undefined ? `<div class="dl"><div><span>Local IPv4</span><b>${esc(diag.local_ipv4 || '—')}</b></div><div><span>Public IPv4</span><b>${esc(diag.public_ipv4 || 'Not detected')}</b></div><div><span>CGNAT Detected</span><b>${diag.cgnat_likely ? 'Yes (Relay recommended)' : 'No'}</b></div></div>` : ''}`, 'col-6') +
    card('Guided Configuration', 'set', 'Requires password to save', `<div class="form">
      <div class="pr h"><div><b>Enable Public Access</b><em>Off by default; turn on only if needed</em></div><div class="s2${pa.enabled ? ' on' : ''}" id="pa-en" ${A('patog')}><i></i></div></div>
      <label class="fld2"><span>Connection strategy</span><select class="inp" id="pa-mode">
        <option value="auto"${pa.mode === 'auto' ? ' selected' : ''}>Auto (Direct HTTPS first, E2EE Relay fallback)</option>
        <option value="direct"${pa.mode === 'direct' ? ' selected' : ''}>Direct HTTPS (Reverse proxy + DDNS/Domain)</option>
        <option value="relay"${pa.mode === 'relay' ? ' selected' : ''}>E2EE Relay (No router port forwarding needed)</option>
      </select></label>
      <label class="fld2"><span>Custom Domain or Dynamic DNS Hostname</span><input class="inp" id="pa-dom" value="${esc(pa.custom_domain || pa.ddns_domain || '')}" placeholder="myhost.duckdns.org"></label>
      <label class="fld2"><span>Free Dynamic DNS Provider</span><select class="inp" id="pa-ddns">
        ${(pa.ddns_providers || []).map(p => `<option value="${esc(p.id)}"${pa.ddns_provider === p.id ? ' selected' : ''}>${esc(p.name)}</option>`).join('')}
      </select></label>
      <label class="fld2"><span>DDNS Update Token (optional)</span>${pwInp('pa-tok', pa.ddns_has_token ? 'Saved (leave blank to keep)' : 'Provider token', 'off')}</label>
      <label class="fld2"><span>E2EE Relay Server URL</span><input class="inp" id="pa-rel" value="${esc(pa.relay_url || '')}" placeholder="https://relay.example.com"></label>
      <label class="fld2"><span>Confirm your password to apply</span>${pwInp('pa-pw', '', 'current-password')}</label>
      <div class="er" id="pa-er"></div>
      <div class="row2"><button class="btn big" style="flex:1" ${A('pasave')}>Save Public Access</button>${pa.ddns_provider && pa.ddns_provider !== 'none' ? `<span class="gp bt" style="height:44px" ${A('paddns')}>Update DDNS</span>` : ''}</div>
    </div>`, 'col-6') +
    card('Infrastructure & Security Notes', 'info', 'Honest limitations', `
      <ul style="margin:0;padding-left:18px;font-size:12.5px;color:var(--t2);display:flex;flex-direction:column;gap:8px;line-height:1.5">
        ${(pa.honest_notes || []).map(n => `<li>${esc(n)}</li>`).join('')}
      </ul>`, 'col-6') +
    `</div>`;
}

function sdView() {
  const dev = l => /iPhone|Android|iPad/.test(l) ? 'phone' : 'laptop';
  return hdr('Sessions & devices', 'Active connections, trusted devices & login history', `<a class="gp bt" href="/api/audit/export" download="remotelydex-audit.csv" style="text-decoration:none">${ico('clip')}Export CSV</a><span class="gp bt" ${A('trustthis')}>${ico('shield')}Trust this browser</span>${S.sessions.length > 1 ? `<button class="btn r" ${A('revokeall')}>Sign out other devices</button>` : ''}`) +
    `<div class="gd">` +
    card('Active Login Sessions', 'laptop', `${S.sessions.length} active`, S.sessions.map(x => `<div class="sess">${ico(dev(x.label))}<div><b>${esc(x.label)}${x.current ? ' <span class="tag ac">This device</span>' : ''}</b><em>${esc(x.ip)} · active ${ago(x.seen)}</em></div>${x.current ? '' : `<span class="gp bt" ${A('revokesess', x.id)}>Sign out</span>`}</div>`).join('') || loader, 'col-6') +
    card('Trusted Devices', 'shield', `${S.trusted.length} trusted`, S.trusted.length ? S.trusted.map(t => `<div class="sess">${ico('devices')}<div><b>${esc(t.name)}</b><em>${esc(t.ip)} · added ${ago(t.created)}</em></div><span class="gp bt" ${A('revoketrust', t.id)}>Revoke</span></div>`).join('') : '<div class="empty"><span>No trusted devices saved yet.</span></div>', 'col-6') +
    card('Login History', 'clk', 'Recent attempts', S.history.length ? S.history.slice(0, 12).map(h => `<div class="sess">${ico('log')}<div><b>${esc(h.username)} · ${esc(h.label)} (${esc(h.method)})</b><em>${esc(h.ip)} · ${esc(h.conn_type)} · ${ago(h.ts)}</em></div><span class="tag ${h.outcome === 'success' ? 'ok' : 'bad'}">${esc(h.outcome)}</span></div>`).join('') : '<div class="empty"><span>No login records yet.</span></div>', 'col-12') +
    `</div>`;
}

function seView() {
  return hdr('Security', 'Password, Two-Factor Authentication (TOTP) & Passkeys') +
    `<div class="gd">` +
    card('Password', 'key', 'scrypt N=32768', `<div class="form">
      <label class="fld2"><span>Current password</span>${pwInp('se-cur', '', 'current-password')}</label>
      <label class="fld2"><span>New password</span>${pwInp('se-new', 'Minimum 8 characters', 'new-password', 'data-i="meter"')}</label>
      <div id="se-meter">${meter('')}</div>
      <label class="fld2"><span>Confirm new password</span>${pwInp('se-cf', '', 'new-password')}</label>
      <div class="er" id="se-er"></div>
      <button class="btn big" ${A('savepw')}>Update password</button>
      <small>Changing your password signs out every other device.</small>
    </div>`, 'col-4') +
    card('Two-Factor Authentication', 'shield', S.mfa.enabled ? 'Enabled' : 'Disabled', `
      ${S.mfa.enabled
        ? `<p style="margin:0;font-size:12.5px">Authenticator app protection is active. Backup codes remaining: <b>${S.mfa.backup_codes_remaining}</b>.</p>
           ${S.mfa.backupCodes ? `<div class="gc" style="padding:10px;font-family:var(--mono);font-size:12px">Save these one-time recovery codes:<br>${S.mfa.backupCodes.join('  ')}</div>` : ''}
           <label class="fld2"><span>Password to disable MFA</span>${pwInp('mfa-dpw', '', 'current-password')}</label>
           <label class="fld2"><span>6-digit 2FA or recovery code</span><input class="inp" id="mfa-dtotp" inputmode="numeric" maxlength="16" placeholder="000000" autocomplete="one-time-code"></label>
           <button class="btn r" ${A('mfadisable')}>Disable MFA</button>`
        : (S.mfa.setup?.secret
            ? `<p style="margin:0;font-size:12.5px;color:var(--t2)">Add this secret to your authenticator app:</p>
               <code style="display:block;font-size:12.5px;letter-spacing:.04em;word-break:break-all;background:var(--fill);padding:10px 12px;border-radius:10px;user-select:all">${esc(S.mfa.setup.secret)}</code>
               <label class="fld2"><span>Enter 6-digit code to verify</span><input class="inp" id="mfa-code" inputmode="numeric" maxlength="6" placeholder="000000" autocomplete="one-time-code"></label>
               <div class="row2"><button class="btn" style="flex:1" ${A('mfaenable')}>Verify & Enable MFA</button><span class="gp bt" ${A('mfacancel')}>Cancel</span></div>`
            : `<p style="margin:0;font-size:12.5px;color:var(--t2)">Protect your account with an authenticator app (RFC 6238 TOTP) and one-time recovery codes.</p>
               <button class="btn" ${A('mfasetup')}>Set up Authenticator App</button>`)}`, 'col-4') +
    card('Passkeys (WebAuthn)', 'key', `${S.passkeys.length} registered`, `
      <p style="margin:0;font-size:12.5px;color:var(--t2)">Use Touch ID, Face ID, Windows Hello, or a hardware security key over HTTPS or localhost.</p>
      ${S.passkeys.map(k => `<div class="sess">${ico('key')}<div><b>${esc(k.name)}</b><em>Added ${ago(k.created)}</em></div><span class="gp bt" ${A('delpk', k.id)}>Remove</span></div>`).join('')}
      ${window.PublicKeyCredential ? `<button class="btn sec" ${A('addpk')}>${ico('plus')}Register new Passkey</button>` : '<small>WebAuthn requires HTTPS or localhost.</small>'}`, 'col-4') +
    card('Security Checkup', 'shield', S.checkup ? `${S.checkup.score}/${S.checkup.total} passed` : 'Checking…',
      S.checkup ? `<div class="chk-list">${S.checkup.items.map(it => `<div class="chk-item"><div><b>${esc(it.label)}</b><em>${esc(it.detail)}</em></div><span class="tag ${it.ok ? 'ok' : 'bad'}">${it.ok ? 'Pass' : 'Action needed'}</span></div>`).join('')}</div>${(S.checkup.warnings || []).length ? `<div class="er" style="margin-top:8px">${S.checkup.warnings.map(w => esc(w)).join('<br>')}</div>` : ''}` : loader, 'col-6') +
    card('Desktop Approvals & Lock', 'mon', S.sys?.desktop?.locked ? 'Locked' : (S.approvals.length ? `${S.approvals.length} pending` : 'Active'), `
      ${S.approvals.length ? S.approvals.map(r => `<div class="sess">${ico('devices')}<div><b>${esc(r.device_label)}</b><em>${esc(r.ip)} · ${esc(r.conn_type)} · expires ${r.expires_in}s</em></div><div class="row2"><span class="btn" style="height:30px;padding:0 10px" ${A('app_ok', r.id)}>Approve</span><span class="gp bt" style="height:30px;padding:0 10px" ${A('app_no', r.id)}>Reject</span></div></div>`).join('') : '<p style="margin:0;font-size:12.5px;color:var(--t2)">No pending desktop connection approvals.</p>'}
      <div class="row2" style="margin-top:8px"><span class="gp bt" ${A('desklock')}>${ico('lock')}Lock Remote Desktop</span></div>`, 'col-6') +
    card('Security Notifications', 'wifi', S.notif?.ntfy_url || S.notif?.alert_webhook ? 'Configured' : 'Optional', `<div class="form">
      <div class="pr h"><div><b>Alert on new device login</b><em>Log and send notification on unseen IP/browser</em></div><div class="s2${(S.notif?.notify_new_device ?? true) ? ' on' : ''}" id="nf-new" ${A('nf_tog', 'new')}><i></i></div></div>
      <div class="pr h"><div><b>Alert on failed login</b><em>Notify on wrong password or MFA attempts</em></div><div class="s2${(S.notif?.notify_failed_login ?? true) ? ' on' : ''}" id="nf-fail" ${A('nf_tog', 'fail')}><i></i></div></div>
      <label class="fld2"><span>ntfy Topic URL</span><input class="inp" id="nf-ntfy" value="${esc(S.notif?.ntfy_url || '')}" placeholder="https://ntfy.sh/my-remotelydex-alerts"></label>
      <label class="fld2"><span>Alert Webhook URL</span><input class="inp" id="nf-hook" value="${esc(S.notif?.alert_webhook || '')}" placeholder="https://hooks.example.com/..."></label>
      <button class="btn" ${A('notifsave')}>Save Notification Settings</button>
    </div>`, 'col-6') +
    card('Emergency Lockdown', 'lock', 'Instant containment', `
      <p style="margin:0;font-size:12.5px;color:var(--t2)">Immediately sign out every active session, disconnect all relay clients, stop remote desktop, and disable Public Access.</p>
      <label class="fld2"><span>Confirm password</span>${pwInp('lk-pw', '', 'current-password')}</label>
      ${S.mfa.enabled ? `<label class="fld2"><span>6-digit 2FA code</span><input class="inp" id="lk-totp" inputmode="numeric" maxlength="6" placeholder="000000"></label>` : ''}
      <div class="er" id="lk-er"></div>
      <button class="btn r" ${A('lockdown')}>Activate Emergency Lockdown</button>`, 'col-6') +
    `</div>`;
}

function prView() {
  const u = S.user;
  return hdr('Profile', 'Your name, photo and username') +
    `<div style="max-width:560px"><div class="gc cd"><div class="ch">${ico('user')}<b>Profile</b></div>
      <div class="row2" style="gap:18px">
        <div class="avb" ${A('avatar')}>${avatarImg(u)}<div class="ed">Change photo</div></div>
        <div><div class="host">${esc(u.display)}</div><small style="margin-top:3px">@${esc(u.username)}</small>${u.avatar ? `<span class="rm" style="display:inline-block;margin-top:8px" ${A('avrm')}>Remove photo</span>` : ''}</div>
      </div>
      <div class="form">
        <label class="fld2"><span>Display name</span><input class="inp" id="pf-dn" maxlength="40" value="${esc(u.display)}" autocomplete="off"></label>
        <label class="fld2"><span>Username</span><input class="inp" id="pf-un" maxlength="32" value="${esc(u.username)}" autocapitalize="off" autocorrect="off" spellcheck="false" autocomplete="off" data-i="un"></label>
        <label class="fld2" id="pf-pwr" style="display:none"><span>Current password (needed to change username)</span>${pwInp('pf-pw', '', 'current-password')}</label>
        <div class="er" id="pf-er"></div>
        <button class="btn big" ${A('saveprof')}>Save changes</button>
      </div>
    </div></div>`;
}

const PC = [
  ['ap', 'img', 'Appearance'], ['ui', 'set', 'Interface'], ['rm', 'mon', 'Remote'],
  ['tm', 'term', 'Terminal'], ['sc', 'kbd', 'Shortcuts'], ['ab', 'info', 'About'],
];
function pfC(c) {
  const T = [['dk', 'Dark'], ['lt', 'Light'], ['au', 'Auto']];
  if (c === 'ap') return prow('Theme', 'Dark, light, or follow the system', seg('t', T)) + prow('Accent color', 'Used for selection and primary actions', sws()) + prow('Glass tint', 'Subtle accent wash across glass surfaces', seg('atint', [['n', 'None'], ['s', 'Subtle'], ['v', 'Vivid']])) + prow('Wallpaper', 'Pick a scene, solid surface, or upload a photo', wps()) + prow('Wallpaper dim', '', rng('dim', 70));
  if (c === 'ui') return prow('Glass', 'Clear shows more of the wallpaper', seg('gs', [['c', 'Clear'], ['r', 'Regular'], ['f', 'Frosted']])) + prow('Blur', '', rng('bl', 44)) + prow('Vibrancy', 'Color saturation behind frosted glass', seg('sat', [[1.2, 'Natural'], [1.6, 'Rich'], [2.1, 'Vivid']])) + prow('Corners', '', seg('r', [[.5, 'Sharp'], [1, 'Soft'], [1.3, 'Round']])) + prow('Density', '', seg('den', [[.85, 'Compact'], [1, 'Comfy']])) + prow('Icon weight', '', seg('sw', [[1.4, 'Light'], [1.7, 'Regular'], [2.1, 'Bold']])) + prow('Interface font', '', seg('ifont', [['g', 'Geist'], ['i', 'Inter'], ['s', 'System']])) + prow('Animations', 'Subtle, short transitions', tgl('mot'), 1);
  if (c === 'rm') return prow('Quality', 'Lower is faster on slow connections', seg('qual', [['low', 'Low Bandwidth'], ['balanced', 'Balanced'], ['high', 'High Quality']])) + prow('Touch control', 'How a touchscreen moves the mouse', seg('pad', [['direct', 'Direct touch'], ['pad', 'Touchpad']])) + prow('Toolbar dock', 'Edge where the floating desktop toolbar sits', seg('dtbPos', [['top', 'Top'], ['bottom', 'Bottom'], ['left', 'Left'], ['right', 'Right']])) + prow('Auto-reconnect', 'Retry when the connection drops', tgl('rec'), 1) + prow('Sync clipboard', 'Copy from the computer to this device', tgl('clip'), 1) + prow('Idle auto sign-out', 'Minutes before locking inactive session (0 = off)', seg('idleMin', [[0, 'Off'], [15, '15m'], [30, '30m'], [60, '60m']])) + prow('Reduce motion', 'Disable glass & panel animations', tgl('rmot'), 1) + prow('High contrast', 'Increase border and label contrast', tgl('hc'), 1) + prow('Cursor rendering', 'Prevent double cursors in touchpad or direct mode', seg('cursorMode', [['most', 'Host'], ['arrow', 'Arrow'], ['none', 'Hidden']]))
    + `<div class="pr"><div><b>Host desktop protection</b><em>Enforced server-side for direct & relay connections</em></div><div class="row2" style="flex-wrap:wrap;gap:6px"><span class="gp bt" ${A('deskset', 'view_only')}>View-only: ${S.sys?.desktop?.view_only ? 'ON' : 'OFF'}</span><span class="gp bt" ${A('deskset', 'require_approval')}>Ask before connect: ${S.sys?.desktop?.require_approval ? 'ON' : 'OFF'}</span><span class="gp bt" ${A('deskset', 'idle_lock')}>Idle lock: ${(S.sys?.desktop?.idle_lock_min ?? 15)}m</span></div></div>`
    + `<div class="pr"><div><b>Settings & database backup</b><em>Export preferences JSON or full SQLite database</em></div><div class="row2" style="flex-wrap:wrap"><span class="gp bt" ${A('bkexport')}>Export JSON</span><span class="gp bt" ${A('bkimport')}>Restore JSON</span><a class="gp bt" href="/api/backup/database" download="remotelydex-backup.db" style="text-decoration:none">Download DB</a></div></div>`;
  if (c === 'tm') return prow('Font size', '', seg('fs', [[11.5, 'Small'], [13, 'Medium'], [15, 'Large']])) + prow('Cursor', '', seg('cur', [['b', 'Block'], ['l', 'Bar']])) + prow('Background', '', seg('tbg', [['g', 'Glass'], ['s', 'Solid']]));
  if (c === 'sc') return [['Command palette', ['⌘', 'K']], ['New terminal', ['Alt', 'T']], ['Close terminal', ['Alt', 'W']], ['Fullscreen', ['F11']]].map(x => prow(x[0], '', kc(x[1]), 1)).join('') +
    `<div class="pr"><div><b>App Launch Shortcuts</b><em>Quick-launch apps on host desktop</em></div>
    <div style="display:flex;gap:6px;flex-wrap:wrap">${S.shortcutSuggestions.map(sg => `<span class="gp bt" style="height:28px;font-size:11.5px" ${A('addsc', sg.cmd, sg.name)}>+ ${esc(sg.name)}</span>`).join('')}</div>
    <div class="row2"><input class="inp" id="sc-name" placeholder="Label (e.g. Nemo)"><input class="inp" id="sc-cmd" placeholder="Command (e.g. nemo)"><button class="btn" ${A('createsc')}>Add</button></div>
    ${S.shortcuts.map(x => `<div class="sess">${ico('cmd')}<div><b>${esc(x.name)}</b><em>${esc(x.cmd)}</em></div><span class="gp bt" ${A('delsc', x.id)}>Remove</span></div>`).join('')}</div>`;
  const ui = S.updateInfo, us = S.updateStatus;
  const curVer = ui?.current_version || '1.0.4';
  const running = us?.state === 'running' || us?.state === 'restarting' || S.updateBusy;
  let updBadge = `<span class="tag">${S.updateChecking ? 'Checking…' : 'Not checked'}</span>`;
  if (running) updBadge = `<span class="tag ac">${us?.state === 'restarting' ? 'Restarting service…' : 'Updating…'}</span>`;
  else if (ui?.update_available) updBadge = `<span class="tag warn">Update available · v${esc(ui.latest_version)}</span>`;
  else if (ui && ui.ok === false) updBadge = `<span class="tag bad">Check failed</span>`;
  else if (ui?.ok) updBadge = `<span class="tag ok">Up to date</span>`;

  let updBody = '';
  if (running) {
    updBody = `<em style="display:block;margin-top:4px">${us?.state === 'restarting' ? 'Waiting for RemotelyDEX to come back online…' : 'Downloading and installing update. The service will restart automatically.'}</em>`
      + (us?.log_tail ? `<pre class="upd-log">${esc(us.log_tail)}</pre>` : '');
  } else if (ui?.update_available) {
    updBody = `<em style="display:block;margin-top:4px">New version <b>v${esc(ui.latest_version)}</b> is available on GitHub (current: v${esc(curVer)}).</em>`
      + (ui.release_notes ? `<pre class="upd-log">${esc(ui.release_notes)}</pre>` : '')
      + `<div class="row2" style="margin-top:10px;flex-wrap:wrap;gap:8px">`
      + `<button class="btn" ${A('doupdate')}>Update now</button>`
      + `<span class="gp bt" ${A('chkupdate')}>${S.updateChecking ? 'Checking…' : 'Check again'}</span>`
      + (ui.release_url ? `<a class="gp bt" href="${esc(ui.release_url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none">Release notes</a>` : '')
      + `</div>`;
  } else {
    updBody = (ui && ui.ok === false ? `<em style="display:block;margin-top:4px">${esc(ui.error || 'Could not reach GitHub')}</em>` : `<em style="display:block;margin-top:4px">Checks GitHub Releases for new RemotelyDEX versions.</em>`)
      + `<div class="row2" style="margin-top:10px;flex-wrap:wrap;gap:8px"><span class="gp bt" ${A('chkupdate')}>${S.updateChecking ? 'Checking…' : 'Check for updates'}</span></div>`;
  }
  const failBox = (!running && us?.state === 'failed')
    ? `<div style="margin-top:10px"><span class="tag bad">Last update failed</span><em style="display:block;margin-top:4px">${esc(us.error || 'Upgrade failed')}</em>${us.log_tail ? `<pre class="upd-log">${esc(us.log_tail)}</pre>` : ''}</div>`
    : '';
  const termHint = `<em style="display:block;margin-top:10px;font-size:11.5px;color:var(--t3)">Terminal upgrade also works anytime: <code>curl -fsSL https://raw.githubusercontent.com/vaidantkukreja0934/RemotelyDEX/main/install.sh | bash -s -- --upgrade</code></em>`;

  return `<div class="dl"><div><span>Version</span><b>${esc(curVer)}</b></div><div><span>Updates</span><span>${updBadge}</span></div><div><span>License</span><b>MIT · open source</b></div><div><span>Computer</span><b>${esc(S.sys?.hostname || '—')}</b></div></div>`
    + `<div class="pr" style="margin-top:10px"><div><b>Software update</b>${updBody}${failBox}${termHint}</div></div>`
    + `<div style="display:flex;gap:8px;margin-top:8px"><span class="gp bt" ${A('resetp')}>${ico('rst')}Reset appearance</span></div>`;
}
function pfD() {
  const t = PC.find(x => x[0] === S.pfc) || PC[0];
  return hdr('Preferences', 'Changes apply instantly and sync to your account', `<span class="gp bt" ${A('resetp')}>${ico('rst')}Reset</span>`) +
    `<div class="pgl"><div class="gc cats">${PC.map(x => `<div class="${x[0] === S.pfc ? 'on' : ''}" ${A('pfc', x[0])}>${ico(x[1])}${x[2]}${x[0] === 'ab' && S.updateInfo?.update_available ? '<span class="upd-dot" title="Update available"></span>' : ''}</div>`).join('')}</div><div class="gc cd"><div class="ch"><b style="font-size:14px">${t[2]}</b></div><div>${pfC(S.pfc)}</div></div></div>`;
}

/* ---------------- Mobile Portrait Pages ---------------- */
const lr = (ic, t, s, a, v = '', d = 0) => `<div class="lr${d ? ' d' : ''}" ${A(a, v)}>${ico(ic)}<div><b>${t}</b><em>${s}</em></div>${ico('chev')}</div>`;
const mobNavBtn = () => `<button type="button" class="gp ib mob-nav-btn" ${A('mob-sb')} aria-label="Open navigation menu" aria-expanded="${!!S.sbOpen}" title="Navigation menu">${ico('sbar')}</button>`;
const mtop = () => `<div class="mtop">${mobNavBtn()}<span class="lgo">${brandImg()}</span><div class="mtt"><b>${esc(S.sys?.hostname || 'RemotelyDEX')}</b><small>${S.off ? 'Offline' : 'Connected · ' + rtt() + ' ms'}</small></div><div class="gp ib" ${A('cp')}>${ico('srch')}</div><div class="gp ib" ${A('power', 'shutdown')}>${ico('pow')}</div></div>`;
const ms = (ic, l, v, u, w) => `<div class="gc ms"><div class="ch">${ico(ic)}<b>${l}</b></div><div class="bn">${v}<i>${u}</i></div><div class="pb"><i style="--w:${clamp(w, 1, 100)}%"></i></div></div>`;

function mOv() {
  const s = S.sys;
  if (!s) return mtop() + loader;
  const m = s.mem, usedP = Math.round(100 * m.used / Math.max(1, m.total)), d0 = s.disks[0], [rx, rxu] = rate(s.rx_now), [tx, txu] = rate(s.tx_now);
  const connTag = RELAY_TX ? `<span class="tag ok">Relay E2EE</span>` : (s.vpn?.vpn_detected ? `<span class="tag ok">VPN (${esc(s.vpn.interfaces[0] || 'Tailscale')})</span>` : `<span class="tag ac">Local / Direct</span>`);
  const paTag = S.pa?.enabled ? `<span class="tag warn" ${A('go', 'pa')}>Public ON</span>` : `<span class="tag" ${A('go', 'pa')}>Public OFF</span>`;
  let b = '';
  if (S.hs === 'o') {
    b = `<div class="gc ph">
      <div class="row2" style="gap:6px;flex-wrap:wrap">${connTag}${paTag}</div>
      <div class="up"><div><div class="big">${esc(s.os.replace(/ LTS$/, ''))}</div><small>Linux ${esc(s.kernel.split('-')[0])} · ${esc(s.arch)}</small></div><div style="text-align:right"><small>Uptime</small><div class="big">${fup(s.uptime).split(' ').slice(0, 2).join(' ')}</div></div></div>
      <div class="mbtn p" ${A('go', 'rd')}>${ico('mon')}Open remote desktop</div>
      <div class="two"><div class="gp mbtn s" ${A('go', 'tm')}>${ico('term')}Terminal</div><div class="gp mbtn s" ${A('go', 'mo')}>${ico('act')}Monitor</div></div>
    </div>
    <div class="two">
      <div class="gc ms"><div class="ch">${ico('cpu')}<b>CPU</b><em>${s.cores}c</em></div><div class="bn">${Math.round(s.cpu_now)}<i>%</i></div>${area(s.cpu, 30, { op: .28 })}</div>
      ${ms('mem', 'Memory', (m.used / 1e9).toFixed(1), `GB · ${usedP}%`, usedP)}
      ${ms('hdd', 'Storage', d0 ? fb(d0.used, 0).replace(' GB', '') : '—', d0 ? 'GB' : '', d0 ? 100 * d0.used / d0.total : 0)}
      <div class="gc ms"><div class="ch">${ico('wifi')}<b>Network</b></div><div class="bn" style="font-size:21px">${rx}<i>${rxu}</i></div><small>↑ ${tx} ${txu}</small></div>
    </div>
    <div class="qs">${[['lock', 'Lock', 'lock'], ['vol', mutLbl(), 'mute'], ['moon', 'Sleep', 'sleep'], ['rst', 'Restart', 'restart'], ['pow', 'Shut down', 'shutdown']].map(([i, l, a]) => `<div class="gc qb${a === 'mute' && !AUD().available ? ' na' : ''}" ${A('qa', a)}>${ico(i)}${l}</div>`).join('')}</div>
    ${S.shortcuts.length ? `<div class="sec">App shortcuts</div><div class="qs-wrap">${S.shortcuts.map(x => `<div class="gc qb" ${A('launchsc', x.id)}>${ico('cmd')}${esc(x.name)}</div>`).join('')}</div>` : ''}`;
  } else if (S.hs === 's') {
    b = sessRows().map(([i, t, st, g]) => `<div class="gc mcard">${ico(i)}<div><b>${t}</b><em>${st}</em></div><span class="btn" ${A('go', g)}>Open</span></div>`).join('') + `<div class="sec">Recent activity</div><div class="gc cd">${evList(5)}</div>`;
  } else {
    b = `<div class="gc lst">${[['Hostname', s.hostname], ['Distribution', s.os], ['Kernel', s.kernel], ['Uptime', fup(s.uptime)], ['Memory', `${fb(m.used)} / ${fb(m.total)}`], ['Storage', d0 ? `${fb(d0.used, 0)} / ${fb(d0.total, 0)}` : '—'], ['Address', s.ip || '—']].map(x => `<div class="lr" style="min-height:44px"><div style="flex:1"><b style="font-weight:500">${x[0]}</b></div><span style="color:var(--t2);font-size:12.5px">${esc(x[1])}</span></div>`).join('')}</div><div class="sec">Top processes</div><div class="gc cd" style="padding:8px 14px">${procs(4)}</div>`;
  }
  return mtop() + seg('hs', [['o', 'Overview'], ['s', 'Sessions'], ['y', 'System']]).replace(/data-a="pref"/g, 'data-a="hs"') + b;
}

function mPf() {
  if (S.pfp) {
    const t = PC.find(x => x[0] === S.pfp);
    return `<div class="mhd"><div class="gp ib" ${A('pfp', '')}>${ico('back')}</div><b>${t[2]}</b>${mobNavBtn()}</div><div class="mt"><h1>${t[2]}</h1></div><div class="gc cd">${pfC(S.pfp)}</div>`;
  }
  return `<div class="mhd">${mobNavBtn()}<b>Settings</b><span style="width:40px"></span></div><div class="mt"><h1>Settings</h1></div>
    <div class="gc lst" style="padding:4px 14px"><div class="lr" style="min-height:70px" ${A('go', 'pr')}><div class="av" style="width:46px;height:46px;font-size:16px">${avatarImg(S.user)}</div><div><b>${esc(S.user.display)}</b><em>@${esc(S.user.username)} · Profile</em></div>${ico('chev')}</div></div>
    <div class="gc lst">${PC.map(x => lr(x[1], x[2], x[0] === 'ab' && S.updateInfo?.update_available ? 'Update available · v' + esc(S.updateInfo.latest_version) : '', 'pfp', x[0])).join('')}${lr('act', 'Monitoring', 'Processes, services & diagnostics', 'go', 'mo')}${lr('globe', 'Public access', S.pa?.enabled ? 'Enabled' : 'Off by default', 'go', 'pa')}${lr('devices', 'Sessions & devices', 'Active logins & trusted browsers', 'go', 'sd')}${lr('shield', 'Security', 'Password, MFA & Passkeys', 'go', 'se')}</div>
    <div class="gc lst">${lr('log', 'Sign out', 'This device', 'logout', '', 1)}</div>`;
}

function pageHTML() {
  const v = S.view;
  if (mob()) {
    if (v === 'ov') return mOv();
    if (v === 'pf') return mPf();
    if (v === 'pr') return `<div class="mhd"><div class="gp ib" ${A('go', 'pf')}>${ico('back')}</div><b>Profile</b>${mobNavBtn()}</div>` + prView();
    if (v === 'se') return `<div class="mhd"><div class="gp ib" ${A('go', 'pf')}>${ico('back')}</div><b>Security</b>${mobNavBtn()}</div>` + seView();
    if (v === 'sd') return `<div class="mhd"><div class="gp ib" ${A('go', 'pf')}>${ico('back')}</div><b>Sessions & devices</b>${mobNavBtn()}</div>` + sdView();
    if (v === 'mo') return `<div class="mhd"><div class="gp ib" ${A('go', 'pf')}>${ico('back')}</div><b>Monitoring</b>${mobNavBtn()}</div>` + moView();
    if (v === 'pa') return `<div class="mhd"><div class="gp ib" ${A('go', 'pf')}>${ico('back')}</div><b>Public access</b>${mobNavBtn()}</div>` + paView();
    return '';
  }
  if (v === 'ov') return ovD();
  if (v === 'mo') return moView();
  if (v === 'pa') return paView();
  if (v === 'sd') return sdView();
  if (v === 'se') return seView();
  if (v === 'pr') return prView();
  if (v === 'pf') return pfD();
  return '';
}

/* ---------------- Keys & Remote Desktop Controller ---------------- */
const KS = { Esc: 0xFF1B, Tab: 0xFF09, Enter: 0xFF0D, Back: 0xFF08, Del: 0xFFFF, Left: 0xFF51, Up: 0xFF52, Right: 0xFF53, Down: 0xFF54, Home: 0xFF50, End: 0xFF57, PgUp: 0xFF55, PgDn: 0xFF56, Ctrl: 0xFFE3, Alt: 0xFFE9, Shift: 0xFFE1, Super: 0xFFEB };
const KMAP = { Backspace: 'Back', Tab: 'Tab', Enter: 'Enter', Escape: 'Esc', Delete: 'Del', ArrowLeft: 'Left', ArrowUp: 'Up', ArrowRight: 'Right', ArrowDown: 'Down', Home: 'Home', End: 'End', PageUp: 'PgUp', PageDown: 'PgDn' };
const MODS = { Ctrl: 'ctrl', Alt: 'alt', Shift: 'shift', Super: 'sup' };
let kbTarget = null;
const QUAL_MAP = { low: [3, 7], balanced: [6, 3], high: [9, 0] };

class Pad {
  constructor(r) {
    this.r = r; this.el = $('.tpad', r.root); this.ring = $('.tap-ring', r.root);
    this.x = 160; this.y = 120; this.lastUp = 0; this.drag = false;
    this.bind();
  }
  canvas() { return this.r.mount.querySelector('canvas'); }
  rect() { return this.canvas()?.getBoundingClientRect(); }
  on() { return !this.r.isViewOnly() && touch() && P.pad === 'pad' && this.r.state === 'connected' && S.view === 'rd'; }
  sync() {
    const on = this.on();
    this.el.classList.toggle('on', on);
    const cm = P.cursorMode || 'most';
    this.r.mount.style.cursor = (on || cm === 'none') ? 'none' : '';
    if (this.r.rfb) this.r.rfb.showDotCursor = (!on && cm === 'none');
    if (on) this.place();
    else if (this.drag) { this.fire('mouseup', 0, 0); this.drag = false; }
  }
  off() {
    this.el.classList.remove('on');
    this.r.mount.style.cursor = '';
    if (this.drag) { this.fire('mouseup', 0, 0); this.drag = false; }
    this._reset?.();
  }
  ripple() {
    if (!this.ring) return;
    const s = this.r.stage.getBoundingClientRect(), c = this.rect(); if (!c) return;
    this.ring.style.left = (c.left - s.left + this.x) + 'px';
    this.ring.style.top = (c.top - s.top + this.y) + 'px';
    this.ring.classList.add('on');
    clearTimeout(this.ringT);
    this.ringT = setTimeout(() => this.ring.classList.remove('on'), 280);
  }
  place() {
    const s = this.r.stage.getBoundingClientRect(); let c = this.rect(); if (!c) return;
    this.x = clamp(this.x, 0, c.width); this.y = clamp(this.y, 0, c.height);
    const cx = c.left - s.left + this.x, cy = c.top - s.top + this.y;
    if (this.r.z > 1) {
      const M = 60, mx = (this.r.z - 1) * s.width, my = (this.r.z - 1) * s.height;
      let dx = 0, dy = 0;
      if (cx > s.width - M) dx = cx - (s.width - M); else if (cx < M) dx = cx - M;
      if (cy > s.height - M) dy = cy - (s.height - M); else if (cy < M) dy = cy - M;
      if (dx || dy) {
        const p = this.r.pan; p.x = clamp(p.x + dx, 0, mx); p.y = clamp(p.y + dy, 0, my);
        this.r.mount.style.transform = `translate(${-p.x}px,${-p.y}px)`;
      }
    }
  }
  fire(type, buttons = 0, button = 0) {
    const c = this.canvas(), r = this.rect();
    if (c && r) c.dispatchEvent(new MouseEvent(type, { clientX: r.left + this.x, clientY: r.top + this.y, button, buttons, bubbles: true, cancelable: true, view: window }));
  }
  click(btn) { const b = btn === 2 ? 2 : 1; this.fire('mousemove'); this.fire('mousedown', b, btn === 2 ? 2 : 0); this.fire('mouseup', 0, btn === 2 ? 2 : 0); }
  wheel(dy, dx = 0) { const c = this.canvas(), r = this.rect(); if (c && r) c.dispatchEvent(new WheelEvent('wheel', { clientX: r.left + this.x, clientY: r.top + this.y, deltaX: dx, deltaY: dy, deltaMode: 0, bubbles: true, cancelable: true })); }
  bind() {
    const el = this.el; let st = null, lp = null;
    const lpCancel = () => { if (lp) { clearTimeout(lp); lp = null; } };
    const reset = () => {
      lpCancel();
      st = null;
      if (this.drag) { this.fire('mouseup', 0, 0); this.drag = false; }
    };
    this._reset = reset;
    window.addEventListener('blur', reset);
    el.addEventListener('touchstart', e => {
      if (this.r.isViewOnly()) return;
      e.preventDefault(); const n = e.touches.length, now = Date.now();
      if (n === 1) {
        const t = e.touches[0];
        st = { n: 1, x: t.clientX, y: t.clientY, t0: now, moved: 0, two: false, lp: false };
        lp = setTimeout(() => { if (st && st.n === 1 && !st.two && st.moved < 12) { st.lp = true; this.ripple(); this.click(2); } }, 440);
      } else if (n === 2) {
        lpCancel();
        if (this.drag) { this.fire('mouseup', 0, 0); this.drag = false; }
        const dist0 = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        st = { n: 2, x: (e.touches[0].clientX + e.touches[1].clientX) / 2, y: (e.touches[0].clientY + e.touches[1].clientY) / 2, dist: dist0, t0: now, moved: 0, two: true };
      }
    }, { passive: false });
    el.addEventListener('touchmove', e => {
      if (this.r.isViewOnly()) return;
      e.preventDefault();
      if (!st && e.touches.length === 1) {
        const t = e.touches[0];
        st = { n: 1, x: t.clientX, y: t.clientY, t0: Date.now(), moved: 0, two: false, lp: false };
        return;
      }
      if (!st) return;
      if (e.touches.length === 1 && !st.two) {
        const t = e.touches[0], rawDx = t.clientX - st.x, rawDy = t.clientY - st.y;
        const gain = Math.hypot(rawDx, rawDy) > 10 ? 2.1 : 1.35;
        const dx = rawDx * gain, dy = rawDy * gain;
        st.x = t.clientX; st.y = t.clientY; st.moved += Math.abs(rawDx) + Math.abs(rawDy);
        if (st.moved > 10) lpCancel();
        const c = this.rect(); if (!c) return;
        this.x = clamp(this.x + dx, 0, c.width - 1); this.y = clamp(this.y + dy, 0, c.height - 1);
        this.place(); this.fire('mousemove', this.drag ? 1 : 0);
      } else if (e.touches.length === 2) {
        const dist = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        const mx = (e.touches[0].clientX + e.touches[1].clientX) / 2;
        const my = (e.touches[0].clientY + e.touches[1].clientY) / 2;
        const dx = mx - st.x, dy = my - st.y;
        st.x = mx; st.y = my; st.moved += Math.abs(dy) + Math.abs(dx); st.two = true;
        if (st.dist && Math.abs(dist - st.dist) > 42) {
          const step = dist > st.dist ? 0.5 : -0.5;
          const nextZ = clamp(Math.round((this.r.z + step) * 2) / 2, 1, 3);
          st.dist = dist;
          if (nextZ !== this.r.z) this.r.setZoom(nextZ);
        } else if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
          this.wheel(-dy * 2.4, -dx * 2.4);
        }
      }
    }, { passive: false });
    el.addEventListener('touchend', e => {
      if (this.r.isViewOnly()) { reset(); return; }
      e.preventDefault(); if (!st) return; const now = Date.now();
      if (this.drag) { this.fire('mouseup', 0, 0); this.drag = false; st = null; lpCancel(); return; }
      if (st.moved < 16 && now - st.t0 < 320 && !st.lp) {
        if (st.two) { this.ripple(); this.click(2); }
        else { this.ripple(); this.click(0); this.lastUp = now; }
      }
      lpCancel();
      if (e.touches.length === 0) st = null;
      else if (e.touches.length === 1) {
        const t = e.touches[0];
        st = { n: 1, x: t.clientX, y: t.clientY, t0: now, moved: 99, two: false, lp: true };
      }
    }, { passive: false });
    el.addEventListener('touchcancel', reset, { passive: true });
  }
}

class RemoteDesk {
  constructor(root) {
    this.root = root; this.rfb = null; this.state = 'idle'; this._connecting = false; this.tries = 0; this.manual = false; this.gen = 0; this.z = 1; this.pan = { x: 0, y: 0 };
    root.classList.toggle('kbar-open', !!P.kbarOpen);
    root.innerHTML = `<div class="stage"><div class="mount"></div><div class="tpad"></div><div class="tap-ring"></div><div class="ovl on"></div><button type="button" class="gp ib rd-kbar-tog" id="rd-kbar-tog" title="Toggle keyboard bar" ${A('rdkbar')}>${ico(P.kbarOpen ? 'adn' : 'aup')}</button></div>
      <div class="dtb-nub pos-${P.dtbPos || 'top'}" id="dtb-nub" title="Show remote tools" ${A('rdbar')}>${ico('set')}<span>Tools</span></div>
      <div class="dtb pos-${P.dtbPos || 'top'}" id="dtb">
        <div class="dtb-l">
          <div class="dtb-grip" id="dtb-grip" title="Drag to move toolbar to top, bottom, left, or right">${ico('grip')}</div>
          <div class="gp ib" title="Back to Overview" ${A('go', 'ov')}>${ico('back')}</div>
          <span class="gp st rs"></span>
        </div>
        <div class="dtb-c">
          <span class="gp bt" ${A('rdqual')} title="Cycle stream quality">Q: ${esc(P.qual[0].toUpperCase() + P.qual.slice(1))}</span>
          <span class="gp bt${P.pad === 'pad' ? ' on' : ''}" ${A('rdpad')} title="Switch between Touchpad and Direct touch">${P.pad === 'pad' ? 'Mode: Pad' : 'Mode: Direct'}</span>
          <span class="gp bt${this.z !== 1 ? ' on' : ''}" ${A('rdzoom')} title="Cycle zoom level">${this.z === 1 ? 'Zoom: Fit' : 'Zoom: ' + this.z + '×'}</span>
          <span class="gp bt${S.viewOnly ? ' on' : ''}" ${A('rdvo')} title="Toggle input control vs View-only">${S.viewOnly ? 'View Only' : 'Input: On'}</span>
        </div>
        <div class="dtb-r">
          <div class="gp ib" title="Virtual keys" ${A('rdkeys')}>${ico('kbd')}</div>
          <div class="gp ib" title="Type text to host" ${A('rdtext')}>${ico('edit')}</div>
          <div class="gp ib" title="Paste clipboard" ${A('rdpaste')}>${ico('paste')}</div>
          <div class="gp ib" title="Send Ctrl+Alt+Del" ${A('rdcad')}>${ico('key')}</div>
          <div class="gp ib" title="Move toolbar edge" ${A('rdpos')}>${ico('dock')}</div>
          <div class="gp ib" title="Fullscreen" ${A('rdfull')}>${ico('full')}</div>
          <div class="gp ib" title="Hide toolbar" ${A('rdhide')}>${ico('x')}</div>
          <button class="btn r" ${A('rddisc')}>Disconnect</button>
        </div>
      </div>
      <div class="dtb-keys${P.kbarOpen ? ' on' : ''}" id="dtb-keys"><div class="chp">${['Esc', 'Tab', 'Ctrl', 'Alt', 'Super', 'Del'].map(k => `<i ${A('rk', k)}>${k}</i>`).join('')}<i ${A('rkb')}>Keyboard</i></div></div>`;
    this.mount = $('.mount', root); this.ovl = $('.ovl', root); this.stage = $('.stage', root);
    this.dtb = $('#dtb', root); this.nub = $('#dtb-nub', root); this.dtbKeys = $('#dtb-keys', root);
    this.pad = new Pad(this); this._bindDirectTouch();
    new ResizeObserver(() => { if (this.state === 'connected' && !$('#app')?.classList.contains('sb-anim')) this.pad.sync(); }).observe(this.stage);
    this.stage.addEventListener('mousemove', e => {
      if (this.state !== 'connected' && this.state !== 'connecting') return;
      const r = this.stage.getBoundingClientRect(), pos = P.dtbPos || 'top';
      if ((pos === 'top' && e.clientY - r.top < 28) || (pos === 'bottom' && r.bottom - e.clientY < 28) ||
          (pos === 'left' && e.clientX - r.left < 28) || (pos === 'right' && r.right - e.clientX < 28)) this.showToolbar();
    });
    this.dtb.addEventListener('mouseleave', () => { if (!this.dtb.classList.contains('dragging')) this.hideToolbarDelayed(); });
    this._bindDrag();
    this.setState('idle');
  }
  isViewOnly() { return !!(S.userViewOnly || S.viewOnly || S.sys?.desktop?.view_only || S.sys?.desktop?.locked); }
  syncPos() {
    const pos = P.dtbPos || 'top';
    for (const el of [this.dtb, this.nub]) {
      if (!el) continue;
      el.classList.remove('pos-top', 'pos-bottom', 'pos-left', 'pos-right');
      el.classList.add('pos-' + pos);
    }
  }
  _bindDrag() {
    const grip = $('#dtb-grip', this.root);
    if (!grip) return;
    let dragging = false;
    grip.addEventListener('pointerdown', e => {
      e.preventDefault(); dragging = true;
      this.dtb.classList.add('dragging');
      clearTimeout(this.tbT);
      grip.setPointerCapture?.(e.pointerId);
    });
    const finish = e => {
      if (!dragging) return;
      dragging = false;
      this.dtb.classList.remove('dragging');
      const r = this.root.getBoundingClientRect();
      const nx = (e.clientX - r.left) / Math.max(1, r.width);
      const ny = (e.clientY - r.top) / Math.max(1, r.height);
      const d = { top: ny, bottom: 1 - ny, left: nx, right: 1 - nx };
      const best = Object.entries(d).sort((a, b) => a[1] - b[1])[0][0];
      if (best !== P.dtbPos) { P.dtbPos = best; savePrefs(); this.syncPos(); toast('Toolbar docked ' + best); }
    };
    grip.addEventListener('pointerup', finish);
    grip.addEventListener('pointercancel', finish);
  }
  showToolbar() { this.dtb.classList.add('on'); this.nub.classList.add('hidden'); clearTimeout(this.tbT); }
  hideToolbar() { clearTimeout(this.tbT); this.dtb.classList.remove('on'); this.nub.classList.remove('hidden'); }
  hideToolbarDelayed() { clearTimeout(this.tbT); this.tbT = setTimeout(() => { if (!this.dtb.matches(':hover')) this.hideToolbar(); }, 2500); }
  setState(st, msg = '') {
    this.state = st;
    const host = S.sys?.hostname || RELAY_HOST || 'computer';
    const rs = $('.rs', this.root);
    const verBadge = (RELAY_TX && RELAY_TX.e2ee?.hostVerified) ? ` · Verified` : '';
    const rttNow = S.rtt.length ? S.rtt[S.rtt.length - 1] : 0;
    const dotCol = rttNow > 150 ? '#ff5a52' : rttNow > 60 ? '#f2b740' : '#34d27b';
    if (rs) rs.innerHTML = (st === 'connected' ? `<i style="width:7px;height:7px;border-radius:50%;background:${dotCol};display:inline-block"></i>` : '') + (st === 'connected' ? `${esc(host)}${verBadge}${rttNow ? ' · ' + rttNow + 'ms' : ''}` : st);
    this.syncLockOverlay();
    this.ovl.classList.toggle('on', st !== 'connected' || !!S.sys?.desktop?.locked);
    if (st === 'approval_pending') {
      this.ovl.innerHTML = `<div class="box"><div class="spin"></div><b>Waiting for host approval</b><p>${esc(msg || 'Approve this connection on the host’s RemotelyDEX dashboard or Security page.')}</p><button class="btn" ${A('rdcancel')}>Cancel</button></div>`;
    }
    else if (st === 'connecting' || st === 'reconnecting') {
      const reconMsg = st === 'reconnecting' ? `Reconnecting… (attempt ${this.tries}/5)` : 'Connecting to your desktop…';
      this.ovl.innerHTML = `<div class="box"><div class="spin"></div><b>${reconMsg}</b>${st === 'reconnecting' ? `<button class="btn" ${A('rdretry')}>Retry now</button>` : ''}</div>`;
    }
    else if (st === 'error') this.ovl.innerHTML = `<div class="box">${ico('mon')}<b>Desktop unavailable</b><p>${esc(msg)}</p><button class="btn" ${A('rdconn')}>Try again</button></div>`;
    else if (st === 'idle' || st === 'closed') this.ovl.innerHTML = `<div class="box">${ico('mon')}<b>${st === 'closed' ? 'Session ended' : 'Remote desktop'}</b><p>Control the computer’s real desktop with adaptive quality, clipboard sync, and touch/trackpad controls.</p><button class="btn" ${A('rdconn')}>${st === 'closed' ? 'Reconnect' : 'Connect'}</button></div>`;
    if (st === 'connected' && S.sys?.desktop?.locked) this.syncLockOverlay();
    $$('.chp i', this.root).forEach(i => i.classList.toggle('on', !!S.mods[MODS[i.dataset.v]]));
  }
  syncLockOverlay() {
    if (!this.ovl) return;
    if (this.state === 'connected' && S.sys?.desktop?.locked) {
      this.ovl.classList.add('on');
      if (!this.ovl.querySelector('#rd-ul-pw')) {
        this.ovl.innerHTML = `<div class="box">${ico('lock')}<b>Remote desktop is locked</b><p>Host idle lock or manual lock is active. Enter your password${S.user?.totp_enabled ? ' and 2FA code' : ''} to resume control.</p><div class="form" style="width:100%;max-width:280px;margin-top:8px">${pwInp('rd-ul-pw', 'Account password', 'current-password')}${S.user?.totp_enabled ? '<input class="inp" id="rd-ul-totp" inputmode="numeric" maxlength="16" placeholder="6-digit 2FA or recovery code" autocomplete="one-time-code">' : ''}<div class="er" id="rd-ul-er"></div><button class="btn" ${A('rdunlock')}>Unlock desktop</button></div></div>`;
      }
    } else if (this.state === 'connected') {
      this.ovl.classList.remove('on');
    }
  }
  _scheduleReconnect(msg = '') {
    clearTimeout(this._recT);
    if (!this.manual && P.rec && this.tries < 5 && S.view === 'rd') {
      this.tries++;
      this.setState('reconnecting', msg);
      const delay = Math.min(15000, 1000 * Math.pow(2, Math.max(0, this.tries - 1)));
      this._recT = setTimeout(() => { if (!this.manual && S.view === 'rd') this.connect(); }, delay);
    } else {
      this.setState('error', msg || 'The connection was lost.');
    }
  }
  _bindDirectTouch() {
    let st = null, lp = null;
    const lpCancel = () => { if (lp) { clearTimeout(lp); lp = null; } };
    const isDirect = () => !this.isViewOnly() && touch() && P.pad !== 'pad' && this.state === 'connected' && S.view === 'rd';
    const canvasAt = (cx, cy) => {
      const c = this.mount.querySelector('canvas');
      if (!c) return null;
      const r = c.getBoundingClientRect();
      return { c, x: clamp(cx, r.left, r.right - 1), y: clamp(cy, r.top, r.bottom - 1), r };
    };
    const fire = (type, cx, cy, buttons = 0, button = 0) => {
      const hit = canvasAt(cx, cy);
      if (hit) hit.c.dispatchEvent(new MouseEvent(type, { clientX: hit.x, clientY: hit.y, button, buttons, bubbles: true, cancelable: true, view: window }));
    };
    const rippleAt = (cx, cy) => {
      if (!this.pad?.ring) return;
      const s = this.stage.getBoundingClientRect();
      this.pad.ring.style.left = (cx - s.left) + 'px';
      this.pad.ring.style.top = (cy - s.top) + 'px';
      this.pad.ring.classList.add('on');
      clearTimeout(this.pad.ringT);
      this.pad.ringT = setTimeout(() => this.pad.ring.classList.remove('on'), 280);
    };
    this.mount.addEventListener('touchstart', e => {
      if (!isDirect()) return;
      e.preventDefault();
      const now = Date.now();
      if (e.touches.length === 1) {
        const t = e.touches[0];
        st = { n: 1, x: t.clientX, y: t.clientY, x0: t.clientX, y0: t.clientY, t0: now, moved: 0, down: false, lp: false, two: false };
        lp = setTimeout(() => {
          if (st && st.n === 1 && !st.two && st.moved < 14) {
            st.lp = true;
            rippleAt(st.x, st.y);
            fire('mousemove', st.x, st.y, 0, 0);
            fire('mousedown', st.x, st.y, 2, 2);
            fire('mouseup', st.x, st.y, 0, 2);
          }
        }, 440);
      } else if (e.touches.length === 2) {
        lpCancel();
        if (st?.down) { fire('mouseup', st.x, st.y, 0, 0); st.down = false; }
        const dist0 = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        st = { n: 2, x: (e.touches[0].clientX + e.touches[1].clientX) / 2, y: (e.touches[0].clientY + e.touches[1].clientY) / 2, dist: dist0, t0: now, moved: 0, two: true };
      }
    }, { passive: false });
    this.mount.addEventListener('touchmove', e => {
      if (!isDirect() || !st) return;
      e.preventDefault();
      if (e.touches.length === 1 && !st.two) {
        const t = e.touches[0];
        const dx = t.clientX - st.x, dy = t.clientY - st.y;
        st.x = t.clientX; st.y = t.clientY;
        st.moved += Math.abs(dx) + Math.abs(dy);
        if (st.moved > 12) {
          lpCancel();
          if (!st.down && !st.lp) {
            st.down = true;
            fire('mousemove', st.x0, st.y0, 0, 0);
            fire('mousedown', st.x0, st.y0, 1, 0);
          }
          if (st.down) fire('mousemove', st.x, st.y, 1, 0);
        }
      } else if (e.touches.length === 2) {
        const dist = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        const mx = (e.touches[0].clientX + e.touches[1].clientX) / 2;
        const my = (e.touches[0].clientY + e.touches[1].clientY) / 2;
        const dx = mx - st.x, dy = my - st.y;
        st.x = mx; st.y = my; st.moved += Math.abs(dx) + Math.abs(dy); st.two = true;
        if (st.dist && Math.abs(dist - st.dist) > 42) {
          const step = dist > st.dist ? 0.5 : -0.5;
          const nextZ = clamp(Math.round((this.z + step) * 2) / 2, 1, 3);
          st.dist = dist;
          if (nextZ !== this.z) this.setZoom(nextZ);
        } else if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
          const hit = canvasAt(mx, my);
          if (hit) hit.c.dispatchEvent(new WheelEvent('wheel', { clientX: hit.x, clientY: hit.y, deltaX: -dx * 2.4, deltaY: -dy * 2.4, deltaMode: 0, bubbles: true, cancelable: true }));
        }
      }
    }, { passive: false });
    this.mount.addEventListener('touchend', e => {
      if (!isDirect() || !st) return;
      e.preventDefault();
      lpCancel();
      const now = Date.now();
      if (st.down) {
        fire('mouseup', st.x, st.y, 0, 0);
      } else if (!st.lp && st.moved < 16 && now - st.t0 < 320) {
        if (st.two) {
          rippleAt(st.x, st.y);
          fire('mousemove', st.x, st.y, 0, 0);
          fire('mousedown', st.x, st.y, 2, 2);
          fire('mouseup', st.x, st.y, 0, 2);
        } else {
          rippleAt(st.x, st.y);
          fire('mousemove', st.x, st.y, 0, 0);
          fire('mousedown', st.x, st.y, 1, 0);
          fire('mouseup', st.x, st.y, 0, 0);
        }
      }
      if (e.touches.length === 0) st = null;
    }, { passive: false });
  }
  syncToolbar() {
    if (!this.root) return;
    const ql = P.qual ? P.qual[0].toUpperCase() + P.qual.slice(1) : 'Balanced';
    const q = $('[data-a="rdqual"]', this.root); if (q) q.textContent = 'Q: ' + ql;
    const p = $('[data-a="rdpad"]', this.root); if (p) { p.textContent = P.pad === 'pad' ? 'Mode: Pad' : 'Mode: Direct'; p.classList.toggle('on', P.pad === 'pad'); }
    const z = $('[data-a="rdzoom"]', this.root); if (z) { z.textContent = this.z === 1 ? 'Zoom: Fit' : 'Zoom: ' + this.z + '×'; z.classList.toggle('on', this.z !== 1); }
    const isVo = this.isViewOnly(); this.stage?.classList.toggle('view-only', isVo && this.state === 'connected'); const vo = $('[data-a="rdvo"]', this.root); if (vo) { vo.textContent = isVo ? 'View Only' : 'Input: On'; vo.classList.toggle('on', isVo); }
  }
  _armConnTimeout(g) {
    clearTimeout(this._connT);
    this._connT = setTimeout(() => {
      if (g !== this.gen || !this._connecting) return;
      this._connecting = false;
      if (this.rfb) { try { this.rfb.disconnect(); } catch {} this.rfb = null; }
      this._scheduleReconnect('Desktop connection timed out.');
    }, 15000);
  }
  async connect() {
    if (this._connecting) return;
    if (this.rfb) {
      const rs = this.rfb._sock?.readyState;
      if (!rs || rs === 'unused' || rs === 'connecting' || rs === 'open') return;
      try { this.rfb.disconnect(); } catch {}
      this.rfb = null;
    }
    clearTimeout(this._recT);
    clearTimeout(this._connT);
    clearTimeout(this._idleGraceT);
    this._connecting = true;
    this.manual = false; const g = ++this.gen; this.setState('connecting');
    if (this._stopP) { await this._stopP.catch(() => {}); this._stopP = null; }
    try {
      this.mount.innerHTML = '';
      this._approvalErr = '';
      if (RELAY_TX) {
        this._armConnTimeout(g);
        RELAY_TX.onapproval = ev => {
          if (g !== this.gen) return;
          if (ev.status === 'pending') { clearTimeout(this._connT); this.setState('approval_pending', ev.message); }
          else if (ev.status === 'approved') { this.setState('connecting'); this._armConnTimeout(g); }
          else if (ev.status === 'rejected' || ev.status === 'expired') { clearTimeout(this._connT); this._approvalErr = ev.message || 'Connection request denied'; }
        };
        const rfb = this.rfb = new RFB(this.mount, 'rdx-e2ee://desktop');
        rfb.addEventListener('credentialsrequired', () => {
          if (g === this.gen && this.rfb === rfb && RELAY_TX._vncSock?._vncPassword) rfb.sendCredentials({ password: RELAY_TX._vncSock._vncPassword });
        });
      } else {
        let r;
        try {
          r = await api('vnc/desktop/start', { method: 'POST', body: {} });
        } catch (err) {
          if (!/approval/i.test(err?.message || '')) throw err;
          const reqId = err?.data?.request_id || '';
          this.setState('approval_pending', err.message);
          const deadline = Date.now() + 62000;
          while (Date.now() < deadline && !this.manual && g === this.gen) {
            await new Promise(res => setTimeout(res, 1500));
            if (this.manual || g !== this.gen) { this._connecting = false; return; }
            if (reqId) {
              const st = await api(`vnc/desktop/approval/${encodeURIComponent(reqId)}`).catch(() => null);
              if (st?.status === 'approved') {
                r = await api('vnc/desktop/start', { method: 'POST', body: {} });
                break;
              }
              if (st?.status === 'rejected' || st?.status === 'expired' || st?.status === 'cancelled') {
                throw new Error('Desktop approval request ' + st.status);
              }
            } else {
              try {
                r = await api('vnc/desktop/start', { method: 'POST', body: {} });
                break;
              } catch (e2) {
                if (!/approval/i.test(e2?.message || '')) throw e2;
              }
            }
          }
          if (!r) throw new Error('Desktop approval request timed out');
        }
        if (g !== this.gen) { this._connecting = false; return; }
        this.setState('connecting');
        this._armConnTimeout(g);
        const tk = await api('ws-ticket?scope=vnc');
        if (g !== this.gen) { clearTimeout(this._connT); this._connecting = false; return; }
        this.rfb = new RFB(this.mount, wsurl('ws/vnc/desktop?ticket=' + encodeURIComponent(tk.ticket)), { credentials: { password: r.password || '' }, wsProtocols: ['binary'] });
      }
      const rfb = this.rfb;
      const q = QUAL_MAP[P.qual] || QUAL_MAP.balanced;
      rfb.scaleViewport = true; rfb.clipViewport = false; rfb.showDotCursor = false;
      rfb.focusOnClick = !touch(); rfb.background = '#050709';
      rfb.qualityLevel = q[0]; rfb.compressionLevel = q[1];
      rfb.viewOnly = this.isViewOnly();
      rfb.addEventListener('connect', () => {
        if (g !== this.gen || this.rfb !== rfb) return;
        clearTimeout(this._connT);
        this._connecting = false;
        this.tries = 0; this.setState('connected'); this.syncToolbar(); this.pad.sync();
        if (!touch()) rfb.focus();
        try { navigator.wakeLock?.request('screen').then(wl => { this._wl = wl; }).catch(() => {}); } catch {}
      });
      rfb.addEventListener('clipboard', e => { if (g === this.gen && this.rfb === rfb && P.clip && e.detail?.text) navigator.clipboard?.writeText(e.detail.text).catch(() => {}); });
      rfb.addEventListener('disconnect', e => {
        if (g !== this.gen || this.rfb !== rfb) return;
        clearTimeout(this._connT);
        this._connecting = false;
        this.rfb = null;
        try { this._wl?.release?.(); this._wl = null; } catch {}
        if (this.manual) return this.setState('closed');
        if (this._approvalErr) { const m = this._approvalErr; this._approvalErr = ''; return this.setState('error', m); }
        if (e.detail?.clean) return this.setState('closed');
        this._scheduleReconnect('The connection was lost.');
      });
      rfb.addEventListener('securityfailure', e => {
        if (g !== this.gen || this.rfb !== rfb) return;
        clearTimeout(this._connT);
        this._connecting = false;
        this.rfb = null;
        this.setState('error', 'Security check failed: ' + (e.detail?.reason || ''));
      });
    } catch (ex) {
      if (g !== this.gen) return;
      clearTimeout(this._connT);
      this._connecting = false;
      this.rfb = null;
      const msg = ex?.message || 'Connection failed';
      if (/Not signed in|401|403|approval|x11vnc|Wayland|No desktop session/i.test(msg)) {
        this.setState('error', msg);
      } else {
        this._scheduleReconnect(msg);
      }
    }
  }
  disconnect() {
    this.manual = true; this._connecting = false; this.gen++; clearTimeout(this._recT); clearTimeout(this._connT); clearTimeout(this._idleGraceT);
    if (this.rfb) { try { this.rfb.disconnect(); } catch {} this.rfb = null; }
    try { this._wl?.release?.(); this._wl = null; } catch {}
    this.pad.off(); this.setState('closed');
    if (!RELAY_TX) this._stopP = api('vnc/desktop/stop', { method: 'POST', body: {} }).catch(() => {});
  }
  destroy() {
    this.manual = true; this._connecting = false; this.gen++; clearTimeout(this._recT); clearTimeout(this._connT); clearTimeout(this._idleGraceT);
    if (this.rfb) { try { this.rfb.disconnect(); } catch {} this.rfb = null; }
    try { this._wl?.release?.(); this._wl = null; } catch {}
    this.pad?.off();
  }
  keyDown(name, down) { const ks = KS[name]; if (this.rfb && ks && !this.isViewOnly()) this.rfb.sendKey(ks, null, down); }
  modWrap(fn) {
    if (this.isViewOnly()) return;
    const active = Object.entries(MODS).filter(([, k]) => S.mods[k]);
    active.forEach(([n]) => this.keyDown(n, true));
    fn();
    active.reverse().forEach(([n]) => this.keyDown(n, false));
    if (active.length) { Object.keys(S.mods).forEach(k => { S.mods[k] = 0; }); syncMods(); }
  }
  key(name) { if (this.rfb && !this.isViewOnly()) this.modWrap(() => { this.keyDown(name, true); this.keyDown(name, false); }); }
  char(ch) {
    if (!this.rfb || this.isViewOnly()) return;
    const cp = ch.codePointAt(0);
    const ks = (ch === '\n' || ch === '\r') ? KS.Enter : ch === '\t' ? KS.Tab : cp < 0x100 ? cp : 0x01000000 + cp;
    this.modWrap(() => { this.rfb.sendKey(ks, null, true); this.rfb.sendKey(ks, null, false); });
  }
  text(s) { for (const ch of String(s).replace(/\r\n/g, '\n')) this.char(ch); }
  setZoom(nextZ) {
    this.z = clamp(nextZ, 1, 3);
    if (this.z > 1 && P.pad !== 'pad' && touch()) { P.pad = 'pad'; savePrefs(); }
    this.pan = { x: 0, y: 0 };
    this.mount.style.cssText = this.z === 1 ? '' : `inset:auto;left:0;top:0;width:${this.z * 100}%;height:${this.z * 100}%;transform:translate(0,0);transform-origin:0 0`;
    toast(this.z === 1 ? 'Fit to screen' : `Zoom ${this.z}×`);
    setTimeout(() => this.pad.sync(), 120);
  }
  zoom() { this.setZoom(this.z >= 3 ? 1 : this.z + 1); }
}

const kbin = $('#kbin') || document.body.appendChild(Object.assign(document.createElement('textarea'), { id: 'kbin' }));
kbin.addEventListener('beforeinput', e => {
  const t = kbTarget; if (!t) return; e.preventDefault();
  if (e.inputType === 'insertText' && e.data) t.text(e.data);
  else if (e.inputType === 'insertLineBreak' || e.inputType === 'insertParagraph') t.key('Enter');
  else if (e.inputType.startsWith('deleteContent')) t.key('Back');
});
kbin.addEventListener('keydown', e => {
  const t = kbTarget; if (!t) return;
  const n = KMAP[e.key];
  if (n && !['Backspace', 'Enter'].includes(e.key)) { e.preventDefault(); t.key(n); }
});
function syncMods() { $$('.chp i[data-v]').forEach(i => i.classList.toggle('on', !!S.mods[MODS[i.dataset.v]])); }

/* ---------------- Terminal Controller ---------------- */
const TERM_INST = {};
let _termRenderSeq = 0;
function disposeTermInst(tid) {
  const inst = TERM_INST[tid];
  if (!inst) return;
  try { inst.ro?.disconnect?.(); } catch {}
  try { inst.ws?.close?.(); } catch {}
  try { inst.term?.dispose?.(); } catch {}
  try { inst.el?.remove?.(); } catch {}
  delete TERM_INST[tid];
}
const _termEnc = new TextEncoder();
function bindTerminalStageUX(stage) {
  if (!stage || stage._uxBound) return;
  stage._uxBound = true;
  const ovl = $('#tm-sel-ovl', stage);
  let t2 = null;

  // 2-finger swipe scroll (normal scrollback AND alternate-screen TUIs like OpenCode)
  stage.addEventListener('touchstart', e => {
    if (S.tmSelect) return;
    if (e.touches.length === 2) {
      e.preventDefault();
      const my = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      t2 = { y: my, acc: 0 };
    } else {
      t2 = null;
    }
  }, { passive: false });
  stage.addEventListener('touchmove', e => {
    if (S.tmSelect) return;
    if (e.touches.length === 2 && t2) {
      e.preventDefault();
      const inst = S.tab && TERM_INST[S.tab];
      if (!inst) return;
      try { inst.term.textarea?.blur(); } catch {}
      const my = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      const dy = t2.y - my;
      t2.y = my;
      const scr = inst.el.querySelector('.xterm-screen');
      const lineH = Math.max(12, ((scr?.getBoundingClientRect().height || 360) / Math.max(1, inst.term.rows)));
      t2.acc += dy;
      const lines = Math.trunc(t2.acc / lineH);
      if (lines !== 0) {
        t2.acc -= lines * lineH;
        if (inst.term.buffer?.active?.type === 'alternate') {
          const btn = lines > 0 ? 65 : 64;
          const col = Math.max(1, Math.floor(inst.term.cols / 2));
          const row = Math.max(1, Math.floor(inst.term.rows / 2));
          const seq = `\x1b[<${btn};${col};${row}M`.repeat(Math.min(6, Math.abs(lines)));
          if (inst.ws?.readyState === 1) inst.ws.send(_termEnc.encode(seq));
        } else {
          inst.term.scrollLines(lines);
        }
      }
    } else if (e.touches.length === 1) {
      // Prevent 1-finger drag on terminal from scrolling the outer website
      e.preventDefault();
    }
  }, { passive: false });
  stage.addEventListener('touchend', e => { if (e.touches.length < 2) t2 = null; }, { passive: true });

  // Prevent mouse clicks/drags or touch scrolls from popping up iPadOS soft keyboard
  stage.addEventListener('pointerdown', e => {
    const inst = S.tab && TERM_INST[S.tab];
    const ta = inst?.term?.textarea;
    if (!ta) return;
    if (e.pointerType !== 'touch') {
      ta.inputMode = 'none';
      $('#tm-kb-btn')?.classList.remove('on');
    }
  }, true);
  let tTap = null;
  stage.addEventListener('touchstart', e => {
    if (S.tmSelect) return;
    const inst = S.tab && TERM_INST[S.tab];
    if (inst?.term?.textarea && document.activeElement !== inst.term.textarea) {
      inst.term.textarea.inputMode = 'none';
    }
    if (e.touches.length === 1) {
      tTap = { x: e.touches[0].clientX, y: e.touches[0].clientY, moved: 0, multi: false };
    } else if (tTap) {
      tTap.multi = true;
    }
  }, { capture: true, passive: true });
  stage.addEventListener('touchmove', e => {
    if (!tTap) return;
    if (e.touches.length !== 1) { tTap.multi = true; return; }
    tTap.moved += Math.abs(e.touches[0].clientX - tTap.x) + Math.abs(e.touches[0].clientY - tTap.y);
    tTap.x = e.touches[0].clientX; tTap.y = e.touches[0].clientY;
  }, { capture: true, passive: true });
  stage.addEventListener('touchend', e => {
    if (!tTap) return;
    const okTap = !S.tmSelect && !tTap.multi && tTap.moved < 10 && e.touches.length === 0;
    tTap = null;
    if (okTap) {
      const inst = S.tab && TERM_INST[S.tab];
      if (inst?.term?.textarea) {
        inst.term.textarea.inputMode = 'text';
        inst.term.focus();
        $('#tm-kb-btn')?.classList.add('on');
      }
    }
  }, { passive: true });

  // Universal touch + mouse rectangular selection overlay when Select mode is ON
  if (ovl) {
    let sel = null;
    const ensureBox = () => {
      let bx = ovl.querySelector('.tm-sel-box');
      if (!bx) { bx = document.createElement('div'); bx.className = 'tm-sel-box'; ovl.appendChild(bx); }
      return bx;
    };
    const cellAt = (inst, cx, cy) => {
      const scr = inst.el.querySelector('.xterm-screen');
      if (!scr) return null;
      const r = scr.getBoundingClientRect();
      const sr = stage.getBoundingClientRect();
      const cw = r.width / Math.max(1, inst.term.cols);
      const ch = r.height / Math.max(1, inst.term.rows);
      const col = clamp(Math.floor((cx - r.left) / cw), 0, inst.term.cols - 1);
      const vrow = clamp(Math.floor((cy - r.top) / ch), 0, inst.term.rows - 1);
      const absRow = (inst.term.buffer?.active?.viewportY || 0) + vrow;
      return { col, vrow, absRow, r, sr, cw, ch };
    };
    const applySel = (inst, a, b) => {
      const c1 = Math.min(a.col, b.col), c2 = Math.max(a.col, b.col);
      const r1 = Math.min(a.absRow, b.absRow), r2 = Math.max(a.absRow, b.absRow);
      const vr1 = Math.min(a.vrow, b.vrow), vr2 = Math.max(a.vrow, b.vrow);
      const bx = ensureBox();
      bx.style.left = ((a.r.left - a.sr.left) + c1 * a.cw) + 'px';
      bx.style.top = ((a.r.top - a.sr.top) + vr1 * a.ch) + 'px';
      bx.style.width = Math.max(a.cw, (c2 - c1 + 1) * a.cw) + 'px';
      bx.style.height = Math.max(a.ch, (vr2 - vr1 + 1) * a.ch) + 'px';
      bx.style.display = 'block';
      const buf = inst.term.buffer?.active;
      const lines = [];
      if (buf) {
        for (let row = r1; row <= r2; row++) {
          const line = buf.getLine(row);
          if (line) lines.push(line.translateToString(true, c1, c2 + 1).replace(/\s+$/, ''));
        }
      }
      S.tmSelText = lines.join('\n').trimEnd();
    };
    const startAt = (cx, cy) => {
      const inst = S.tab && TERM_INST[S.tab];
      if (!inst) return;
      try { inst.term.textarea?.blur(); } catch {}
      const pt = cellAt(inst, cx, cy);
      if (!pt) return;
      sel = { start: pt };
      applySel(inst, pt, pt);
    };
    const moveAt = (cx, cy) => {
      if (!sel) return;
      const inst = S.tab && TERM_INST[S.tab];
      if (!inst) return;
      const pt = cellAt(inst, cx, cy);
      if (!pt) return;
      if (cy < pt.r.top + 12) inst.term.scrollLines(-1);
      else if (cy > pt.r.bottom - 12) inst.term.scrollLines(1);
      const cur = cellAt(inst, cx, cy) || pt;
      applySel(inst, sel.start, cur);
    };
    const endAt = () => { sel = null; };

    ovl.addEventListener('touchstart', e => {
      if (e.touches.length !== 1) return;
      e.preventDefault();
      startAt(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: false });
    ovl.addEventListener('touchmove', e => {
      if (!sel || e.touches.length !== 1) return;
      e.preventDefault();
      moveAt(e.touches[0].clientX, e.touches[0].clientY);
    }, { passive: false });
    ovl.addEventListener('touchend', e => { e.preventDefault(); endAt(); }, { passive: false });
    ovl.addEventListener('touchcancel', endAt, { passive: true });

    ovl.addEventListener('mousedown', e => {
      if (e.button !== 0) return;
      e.preventDefault();
      startAt(e.clientX, e.clientY);
    });
    window.addEventListener('mousemove', e => { if (sel) moveAt(e.clientX, e.clientY); });
    window.addEventListener('mouseup', () => { if (sel) endAt(); });
  }
}

async function toggleAppFullscreen() {
  const isFs = !!document.fullscreenElement || document.documentElement.classList.contains('fs');
  if (isFs) {
    document.documentElement.classList.remove('fs');
    try { if (document.fullscreenElement) await document.exitFullscreen?.(); } catch {}
  } else if (document.documentElement.requestFullscreen) {
    try { await document.documentElement.requestFullscreen(); } catch {}
    document.documentElement.classList.add('fs');
  } else {
    document.documentElement.classList.add('fs');
  }
  setTimeout(() => {
    if (RD_INST) RD_INST.pad.sync();
    if (S.tab && TERM_INST[S.tab]) { try { TERM_INST[S.tab].fit.fit(); } catch {} }
    window.dispatchEvent(new Event('resize'));
  }, 120);
  setTimeout(() => window.dispatchEvent(new Event('resize')), 280);
}

async function renderTerminal(root) {
  const seq = ++_termRenderSeq;
  if (!S.terms.length) {
    try { S.terms = await api('terminals'); } catch { S.terms = []; }
    if (seq !== _termRenderSeq) return;
    if (!S.terms.length && !S.tmClosed) {
      try { const t = await api('terminals', { method: 'POST', body: {} }); S.terms = [t]; S.tab = t.id; } catch {}
      if (seq !== _termRenderSeq) return;
    } else if (S.terms.length && (!S.tab || !S.terms.some(t => t.id === S.tab))) {
      S.tab = S.terms[0].id;
    }
  } else if (!S.tab || !S.terms.some(t => t.id === S.tab)) {
    S.tab = S.terms[0].id;
  }

  if (!$('.tm-stage', root)) {
    root.innerHTML = `<div class="tmtop">
      ${mob() ? `<div class="gp ib" title="Back to Overview" ${A('go', 'ov')}>${ico('back')}</div>` : ''}
      <div class="tabsw"></div>
      <div class="tm-tools">
        <span class="gp bt${S.tmSelect ? ' on' : ''}" id="tm-sel-btn" title="Toggle touch/mouse text selection" ${A('tmselect')}>${ico('ptr')}Select</span>
        <span class="gp bt" id="tm-copy-btn" title="Copy selected text" ${A('tmcopy')}>${ico('clip')}Copy</span>
        <span class="gp ib" title="Paste clipboard" ${A('tmpaste')}>${ico('paste')}</span>
        <span class="gp ib" id="tm-kb-btn" title="Toggle keyboard" ${A('tmkeyb')}>${ico('kbd')}</span>
        <span class="gp ib" title="Fullscreen" ${A('tmfs')}>${ico('full')}</span>
        <button class="btn r" id="tm-disc-btn" style="height:32px;padding:0 12px" title="Close all terminals" ${A('tmdisc')}>Disconnect</button>
      </div>
    </div>
    <div class="tm-stage${S.tmSelect ? ' sel-on' : ''}"><div class="tm-sel-ovl" id="tm-sel-ovl"></div><div class="tm-empty hide" id="tm-empty"><div class="box">${ico('term')}<b>Terminal disconnected</b><p>No shell sessions are running on the host.</p><button class="btn" ${A('tmnew')}>Start terminal</button></div></div></div>
    <div class="tkeys"><div class="chp">${['Esc', 'Tab', 'Ctrl', 'Alt', 'Ctrl+C', 'PgUp', 'PgDn', 'Up', 'Down', 'Left', 'Right'].map(k => `<i ${A('tkey', k)}>${k}</i>`).join('')}</div></div>`;
    bindTerminalStageUX($('.tm-stage', root));
  } else {
    const backBtn = $('.tmtop [data-a="go"]', root);
    if (mob() && !backBtn) $('.tmtop', root)?.insertAdjacentHTML('afterbegin', `<div class="gp ib" title="Back to Overview" ${A('go', 'ov')}>${ico('back')}</div>`);
    if (!mob() && backBtn) backBtn.remove();
    $('#tm-sel-btn', root)?.classList.toggle('on', !!S.tmSelect);
    $('.tm-stage', root)?.classList.toggle('sel-on', !!S.tmSelect);
  }

  const tabsw = $('.tabsw', root);
  if (tabsw) {
    tabsw.innerHTML = `${S.terms.map(t => `<div class="tb${t.id === S.tab ? ' on' : ''}" ${A('tmtab', t.id)}><span>${esc(t.name || t.title || 'Terminal')}</span><u title="Close" ${A('tmdel', t.id)}>${ico('x')}</u></div>`).join('')}
      <span class="gp bt" style="height:32px;padding:0 12px" ${A('tmnew')}>${ico('plus')}New</span>`;
  }

  const stage = $('.tm-stage', root);
  if (!stage) return;
  const emptyEl = $('#tm-empty', stage);
  const discBtn = $('#tm-disc-btn', root);
  if (discBtn) discBtn.style.display = S.terms.length ? '' : 'none';
  if (emptyEl) emptyEl.classList.toggle('hide', S.terms.length > 0);

  const openIds = new Set(S.terms.map(t => t.id));
  for (const tid of Object.keys(TERM_INST)) {
    if (!openIds.has(tid)) disposeTermInst(tid);
  }
  $$('.tmw[data-tid]', stage).forEach(el => {
    const active = el.dataset.tid === S.tab;
    el.classList.toggle('on', active);
    el.classList.toggle('sol', P.tbg === 's');
  });

  if (!S.tab) return;
  const targetTid = S.tab;
  let inst = TERM_INST[targetTid];
  if (!inst) {
    const st = document.createElement('div');
    st.className = `tmw on${P.tbg === 's' ? ' sol' : ''}`;
    st.dataset.tid = targetTid;
    stage.appendChild(st);
    const light = eff() === 'lt' && P.tbg === 's';
    const term = new Terminal({
      fontFamily: "'SF Mono', 'SFMono-Regular', Menlo, Consolas, 'Geist Mono', ui-monospace, monospace",
      fontSize: Math.round(P.fs || 13),
      lineHeight: 1.0,
      letterSpacing: 0,
      cursorStyle: P.cur === 'l' ? 'bar' : 'block',
      smoothScrollDuration: 0,
      scrollSensitivity: 1,
      fastScrollSensitivity: 3,
      allowTransparency: false,
      customGlyphs: true,
      rescaleOverlappingGlyphs: true,
      theme: {
        background: light ? '#fbfcfe' : '#080b10',
        foreground: light ? '#1c2430' : '#e6ebf2',
        cursor: P.ac,
        selectionBackground: 'rgba(77, 141, 255, 0.42)',
      },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(st);
    try { fit.fit(); } catch {}
    const ro = new ResizeObserver(() => { if (st.classList.contains('on') && !$('#app')?.classList.contains('sb-anim')) { try { fit.fit(); } catch {} } });
    ro.observe(st);
    inst = { term, fit, ws: null, el: st, ro };
    TERM_INST[targetTid] = inst;
    try {
      const tk = await api('ws-ticket?scope=term');
      if (!TERM_INST[targetTid] || TERM_INST[targetTid] !== inst) return;
      const ws = new WebSocket(wsurl(`ws/term/${targetTid}?cols=${term.cols}&rows=${term.rows}&ticket=${encodeURIComponent(tk.ticket)}`));
      ws.binaryType = 'arraybuffer';
      ws.onmessage = ev => { if (ev.data instanceof ArrayBuffer) term.write(new Uint8Array(ev.data)); };
      term.onData(d => { if (ws.readyState === 1) ws.send(_termEnc.encode(d)); });
      term.onResize(({ cols, rows }) => { if (ws.readyState === 1) ws.send(JSON.stringify({ t: 'resize', cols, rows })); });
      inst.ws = ws;
    } catch {}
  } else {
    if (inst.el.parentElement !== stage) stage.appendChild(inst.el);
    inst.el.classList.add('on');
    inst.el.classList.toggle('sol', P.tbg === 's');
  }
  requestAnimationFrame(() => {
    const cur = TERM_INST[S.tab];
    if (cur && cur.el.classList.contains('on')) {
      try { cur.fit.fit(); if (!touch()) cur.term.focus(); } catch {}
    }
  });
}

/* ---------------- Main Render & Modals ---------------- */
function syncHeaderLayer() {
  const mainIn = $('#main-in'), mainHd = $('#main-hd'), ct = $('.ct');
  if (!mainIn || !mainHd || !ct) return;
  if (mob()) {
    const existing = mainHd.querySelector('.hd');
    if (existing) mainIn.prepend(existing);
    mainHd.innerHTML = '';
    mainHd.style.display = 'none';
    ct.style.removeProperty('--hdh');
    return;
  }
  const hd = mainIn.querySelector('.hd') || mainHd.querySelector('.hd');
  if (hd) {
    if (hd.parentElement !== mainHd) {
      mainHd.innerHTML = '';
      mainHd.appendChild(hd);
    }
    mainHd.style.display = '';
    const hdh = (mainHd.offsetHeight || 84) + 'px';
    if (ct.style.getPropertyValue('--hdh') !== hdh) ct.style.setProperty('--hdh', hdh);
  } else {
    mainHd.innerHTML = '';
    mainHd.style.display = 'none';
    ct.style.removeProperty('--hdh');
  }
}

let RD_INST = null;
let _renderedView = null;
function destroyWorkspaceInstances() {
  if (RD_INST) { RD_INST.destroy(); RD_INST = null; }
  for (const k of Object.keys(TERM_INST)) {
    disposeTermInst(k);
  }
}
function ensureBgLayers(root) {
  let wpi = root.querySelector(':scope > .bgs.wpi');
  let dimv = root.querySelector(':scope > .bgs.dimv');
  if (!wpi) { wpi = document.createElement('div'); wpi.className = 'bgs wpi'; root.prepend(wpi); }
  if (!dimv) { dimv = document.createElement('div'); dimv.className = 'bgs dimv'; wpi.after(dimv); }
}
function render() {
  DV = calcDV();
  const root = $('#app');
  root.classList.toggle('mob', mob());
  root.classList.toggle('touch', touch());
  root.classList.toggle('pl', DV === 'pl');

  if (S.auth === 'boot') {
    destroyWorkspaceInstances();
    _renderedView = null;
    ensureBgLayers(root);
    root.querySelector('.bd')?.remove();
    root.querySelector('.auth')?.remove();
    if (!root.querySelector('.boot')) {
      const b = document.createElement('div'); b.className = 'boot'; b.innerHTML = '<div class="spin"></div>'; root.appendChild(b);
    }
    applyTheme();
    return;
  }
  if (S.auth === 'setup' || S.auth === 'login') {
    destroyWorkspaceInstances();
    _renderedView = null;
    ensureBgLayers(root);
    root.querySelector('.bd')?.remove();
    root.querySelector('.boot')?.remove();
    root.querySelector('.auth')?.remove();
    root.insertAdjacentHTML('beforeend', authView(S.auth === 'setup'));
    applyTheme();
    return;
  }

  const isWs = WS.includes(S.view);
  const existingBd = root.querySelector(':scope > .bd');
  const prevMainIn = $('#main-in');
  const preserveScroll = (_renderedView === S.view && !isWs && prevMainIn) ? prevMainIn.scrollTop : 0;
  _renderedView = S.view;
  root.classList.toggle('wsv', isWs);

  if (!existingBd) {
    root.querySelector('.boot')?.remove();
    root.querySelector('.auth')?.remove();
    ensureBgLayers(root);
    root.insertAdjacentHTML('beforeend', `<div class="bd"><div class="sb-scrim" ${A('mob-sb-close')}></div><div class="app">
        <aside class="gl sb" aria-label="Primary navigation">
          <div class="logo"><span class="lgo">${brandImg()}</span><span class="lab">RemotelyDEX</span><button type="button" class="sb-tog" ${A('sb-tog')} aria-label="${mob() ? 'Close navigation menu' : (P.sb === 'i' ? 'Expand sidebar' : 'Collapse sidebar')}" aria-expanded="${mob() ? !!S.sbOpen : P.sb !== 'i'}" title="${mob() ? 'Close menu' : (P.sb === 'i' ? 'Expand sidebar' : 'Collapse sidebar')}">${ico(mob() ? 'x' : 'sbar')}</button></div>
          ${NAV_GROUPS.map(([grp, items]) => `<div class="grl">${grp}</div>${items.map(([id, ic, lbl]) => `<div class="ni${S.view === id ? ' on' : ''}" ${A('go', id)} tabindex="0" role="button" aria-label="${esc(lbl)}" title="${esc(lbl)}" data-tip="${esc(lbl)}"${S.view === id ? ' aria-current="page"' : ''}>${ico(ic)}<span class="lab">${lbl}</span>${id === 'pf' && S.updateInfo?.update_available ? '<span class="upd-dot" title="Update available"></span>' : ''}</div>`).join('')}`).join('')}
          <div class="gap"></div>
          <div class="usr" ${A('go', 'pr')} tabindex="0" role="button" aria-label="Profile" title="Profile" data-tip="Profile">
            <div class="av">${avatarImg(S.user)}</div>
            <div><b>${esc(S.user?.display || '')}</b><em>@${esc(S.user?.username || '')}</em></div>
          </div>
        </aside>
        <main class="gl ct">
          <div id="main-hd"></div>
          <div class="in${isWs ? ' hide' : ''}" id="main-in">${isWs ? '' : pageHTML()}</div>
          <div class="wk${S.view === 'rd' ? ' on' : ''}" id="w-rd"></div>
          <div class="wk${S.view === 'tm' ? ' on' : ''}" id="w-tm"></div>
        </main>
      </div>
      <nav class="gl mtb">
        ${[['ov', 'dash', 'Home'], ['rd', 'mon', 'Desktop'], ['tm', 'term', 'Terminal'], ['pa', 'globe', 'Public'], ['pf', 'set', 'Settings']].map(([id, ic, lbl]) => `<div class="${S.view === id ? ' on' : ''}" ${A('go', id)}>${ico(ic)}<span>${lbl}</span></div>`).join('')}
      </nav><div id="sb-tip" class="gl" role="tooltip" aria-hidden="true"></div></div>`);
    const mhd = $('#main-hd'), mct = $('.ct');
    if (mhd && mct && typeof ResizeObserver !== 'undefined') {
      new ResizeObserver(() => {
        if (mhd.style.display !== 'none') mct.style.setProperty('--hdh', (mhd.offsetHeight || 84) + 'px');
      }).observe(mhd);
    }
    const mainIn = $('#main-in');
    if (mainIn) {
      let scRaf = 0;
      mainIn.addEventListener('scroll', () => {
        scrollQuiet = Date.now() + 2500;
        if (scRaf) return;
        scRaf = requestAnimationFrame(() => {
          scRaf = 0;
          const top = mainIn.scrollTop;
          const next = S.sc ? top > 2 : top > 12;
          if (next !== S.sc) { S.sc = next; root.classList.toggle('sc', next); }
        });
      }, { passive: true });
    }
  } else {
    $$('.sb .ni[data-a="go"]', existingBd).forEach(el => {
      const on = el.dataset.v === S.view;
      el.classList.toggle('on', on);
      if (on) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current');
    });
    $$('.mtb > div[data-a="go"]', existingBd).forEach(el => el.classList.toggle('on', el.dataset.v === S.view));
    const usr = $('.sb .usr', existingBd);
    if (usr) {
      const av = $('.av', usr); if (av) av.innerHTML = avatarImg(S.user);
      const b = $('b', usr); if (b) b.textContent = S.user?.display || '';
      const em = $('em', usr); if (em) em.textContent = '@' + (S.user?.username || '');
    }
    const mainIn = $('#main-in');
    if (mainIn) {
      mainIn.classList.toggle('hide', isWs);
      if (isWs) {
        mainIn.innerHTML = '';
        $('#main-hd').innerHTML = '';
        $('#main-hd').style.display = 'none';
      } else {
        mainIn.innerHTML = pageHTML();
      }
    }
    $('#w-rd')?.classList.toggle('on', S.view === 'rd');
    $('#w-tm')?.classList.toggle('on', S.view === 'tm');
  }

  syncHeaderLayer();
  applyTheme();

  const mainIn = $('#main-in');
  if (mainIn && !isWs && preserveScroll > 0) {
    mainIn.scrollTop = preserveScroll;
    S.sc = preserveScroll > 12;
    root.classList.toggle('sc', S.sc);
  } else {
    S.sc = false;
    root.classList.remove('sc');
  }
  if (S.view === 'rd') {
    const wrd = $('#w-rd');
    if (!RD_INST || !wrd.hasChildNodes()) RD_INST = new RemoteDesk(wrd);
    else {
      RD_INST.syncToolbar();
      RD_INST.pad?.sync();
      if (RD_INST.state === 'connected' && !touch() && RD_INST.rfb) RD_INST.rfb.focus();
    }
  } else if (S.view === 'tm') {
    renderTerminal($('#w-tm'));
  }
  if (S.dlg) renderModal();
}

function renderModal() {
  $('#rdx-mod')?.remove();
  if (!S.dlg) return;
  const d = S.dlg;
  const m = document.createElement('div');
  m.id = 'rdx-mod';
  if (d.type === 'cp') {
    m.className = 'mod tp';
    const items = [
      ['mon', 'Open remote desktop', 'go', 'rd'],
      ['term', 'Open terminal', 'go', 'tm'],
      ['act', 'System monitoring', 'go', 'mo'],
      ['globe', 'Public access settings', 'go', 'pa'],
      ['devices', 'Sessions & trusted devices', 'go', 'sd'],
      ['shield', 'Security, MFA & Passkeys', 'go', 'se'],
      ['set', 'Preferences & appearance', 'go', 'pf'],
      ['user', 'Edit profile', 'go', 'pr'],
      ['lock', 'Lock computer', 'qa', 'lock'],
    ];
    m.innerHTML = `<div class="gl cpl"><div class="in2">${ico('srch')}<input id="cp-q" placeholder="Jump to view or action…" autofocus><kbd>ESC</kbd></div>
      <div class="ct2">COMMANDS</div>
      <div id="cp-list">${items.map(([ic, lbl, a, v]) => `<div class="ri" ${A(a, v)}>${ico(ic)}<span>${lbl}</span></div>`).join('')}</div>
    </div>`;
    m.addEventListener('click', e => { if (e.target === m) closeDlg(); });
    const inp = $('#cp-q', m);
    inp?.addEventListener('input', () => {
      const q = inp.value.toLowerCase();
      $$('.ri', m).forEach(r => { r.style.display = r.textContent.toLowerCase().includes(q) ? '' : 'none'; });
    });
    setTimeout(() => inp?.focus(), 20);
  } else if (d.type === 'power') {
    m.className = 'mod';
    m.innerHTML = `<div class="gl dlg">
      <div class="ico">${ico(d.action === 'restart' ? 'rst' : d.action === 'sleep' ? 'moon' : 'pow')}</div>
      <h5>Confirm ${esc(d.action)}</h5>
      <p>Enter your password${S.user?.totp_enabled ? ' and 2FA code' : ''} to ${esc(d.action)} the host computer.</p>
      <div class="form">${pwInp('pw-conf', 'Current password', 'current-password')}
      ${S.user?.totp_enabled ? '<input class="inp" id="pw-totp" inputmode="numeric" maxlength="16" placeholder="6-digit 2FA or recovery code" autocomplete="one-time-code">' : ''}
      <div class="er" id="pw-er"></div>
      <div class="rw"><button class="btn r" ${A('confpower', d.action)}>Confirm ${esc(d.action)}</button><span class="gp bt" ${A('closedlg')}>Cancel</span></div></div>
    </div>`;
    m.addEventListener('click', e => { if (e.target === m) closeDlg(); });
  } else if (d.type === 'update') {
    m.className = 'mod';
    const ver = d.version ? 'v' + esc(d.version) : 'the latest version';
    m.innerHTML = `<div class="gl dlg">
      <div class="ico">${ico('info')}</div>
      <h5>Update RemotelyDEX</h5>
      <p>Install ${ver} from GitHub? Your settings, accounts, and database are preserved, and the service will restart briefly (~15 seconds).</p>
      <div class="rw"><button class="btn" ${A('confupdate')}>Update now</button><span class="gp bt" ${A('closedlg')}>Cancel</span></div>
    </div>`;
    m.addEventListener('click', e => { if (e.target === m) closeDlg(); });
  }
  $('#app')?.appendChild(m);
}

/* ---------------- Data Fetching ---------------- */
let scrollQuiet = 0;
let _refreshSeq = 0;
let _refreshInFlight = false;
function syncQuickActions() {
  const aud = AUD();
  const lbl = mutLbl();
  $$('[data-a="qa"][data-v="mute"]').forEach(btn => {
    btn.classList.toggle('na', !aud.available);
    const txt = [...btn.childNodes].find(n => n.nodeType === 3);
    if (txt) txt.nodeValue = lbl;
    else btn.appendChild(document.createTextNode(lbl));
  });
}
let _refreshTick = 0;
function _patchSvgArea(svg, arr, h) {
  if (!svg) return;
  const a = arr && arr.length > 1 ? arr : [0, 0];
  const n = a.length;
  const pts = a.map((v, i) => (i * 300 / (n - 1)).toFixed(1) + ',' + (h - clamp(v, 0, 100) * h / 100).toFixed(1)).join(' ');
  const poly = svg.querySelector('polygon');
  const line = svg.querySelector('polyline');
  if (poly) poly.setAttribute('points', `0,${h} ${pts} 300,${h}`);
  if (line) line.setAttribute('points', pts);
}

function patchLiveView(mainIn) {
  const s = S.sys;
  if (!s || !mainIn) return false;
  if (mob()) {
    const mtopEl = $('.mtop', mainIn);
    if (!mtopEl) return false;
    const mttSmall = $('.mtt small', mtopEl);
    if (mttSmall) mttSmall.textContent = S.off ? 'Offline' : 'Connected · ' + rtt() + ' ms';
    if (S.hs === 'o') {
      const m = s.mem || { used: 0, total: 1 }, usedP = Math.round(100 * m.used / Math.max(1, m.total));
      const [rx, rxu] = rate(s.rx_now), [tx, txu] = rate(s.tx_now);
      const upBig = $('.ph .up > div:last-child .big', mainIn);
      if (upBig) upBig.textContent = fup(s.uptime).split(' ').slice(0, 2).join(' ');
      const tiles = $$('.two > .ms', mainIn);
      if (tiles.length >= 4) {
        const cpuBn = $('.bn', tiles[0]);
        if (cpuBn) cpuBn.innerHTML = `${Math.round(s.cpu_now)}<i>%</i>`;
        _patchSvgArea($('svg.chart', tiles[0]), s.cpu, 30);
        const memBn = $('.bn', tiles[1]);
        if (memBn) memBn.innerHTML = `${(m.used / 1e9).toFixed(1)}<i>GB · ${usedP}%</i>`;
        const memPb = $('.pb i', tiles[1]);
        if (memPb) memPb.style.setProperty('--w', `${clamp(usedP, 1, 100)}%`);
        const netBn = $('.bn', tiles[3]);
        if (netBn) netBn.innerHTML = `${rx}<i>${rxu}</i>`;
        const netSm = $('small', tiles[3]);
        if (netSm) netSm.textContent = `↑ ${tx} ${txu}`;
      }
      syncQuickActions();
      return true;
    }
    return false;
  }

  const gd = $('.gd', mainIn);
  if (!gd) return false;
  const m = s.mem || { used: 0, total: 1, cached: 0, swap_total: 0, swap_used: 0 };
  const usedP = Math.round(100 * m.used / Math.max(1, m.total));
  const [rx, rxu] = rate(s.rx_now), [tx, txu] = rate(s.tx_now);

  if (S.view === 'ov') {
    const cp = $('.g-cp', gd);
    if (cp) {
      const upB = $$('.dl div b', cp)[2];
      if (upB) upB.textContent = fup(s.uptime);
    }
    const cu = $('.g-cu', gd);
    if (cu) {
      const bn = $('.bn', cu); if (bn) bn.innerHTML = `${Math.round(s.cpu_now)}<i>%</i>`;
      const sm = $('small', cu); if (sm) sm.textContent = `Load ${(s.load || []).map(x => x.toFixed(2)).join(' ')}`;
      _patchSvgArea($('svg.chart', cu), s.cpu, 56);
      const bars = $$('.cores i', cu);
      const pc = s.per_core || [];
      if (bars.length === pc.length) pc.forEach((h, i) => bars[i].style.setProperty('--h', `${clamp(h, 2, 100)}%`));
    }
    const mm = $('.g-mm', gd);
    if (mm) {
      const dn = $('.dn1', mm);
      if (dn) {
        const c2 = dn.querySelectorAll('circle')[1];
        if (c2) c2.setAttribute('stroke-dasharray', `${usedP} 100`);
        const b = $('b', dn); if (b) b.innerHTML = `${usedP}<i>%</i>`;
      }
      const mt2 = $('.mt2 .bn', mm);
      if (mt2) mt2.innerHTML = `${(m.used / 1e9).toFixed(1)}<i>GB</i>`;
      const lg = $$('.lgd1 div b', mm);
      if (lg[0]) lg[0].textContent = fb(m.used);
      if (lg[1]) lg[1].textContent = fb(m.cached);
      if (lg[2]) lg[2].textContent = m.swap_total ? fb(m.swap_used) : '—';
    }
    const nw = $('.g-nw', gd);
    if (nw) {
      const nrs = $$('.nr', nw);
      if (nrs[0]) { const b = $('.nm2 b', nrs[0]); if (b) b.innerHTML = `${rx}<i>${rxu}</i>`; _patchSvgArea($('svg.chart', nrs[0]), norm(s.rx), 30); }
      if (nrs[1]) { const b = $('.nm2 b', nrs[1]); if (b) b.innerHTML = `${tx}<i>${txu}</i>`; _patchSvgArea($('svg.chart', nrs[1]), norm(s.tx), 30); }
      if (nrs[2]) { const b = $('.nm2 b', nrs[2]); if (b) b.innerHTML = `${rtt()}<i>ms</i>`; _patchSvgArea($('svg.chart', nrs[2]), norm(S.rtt), 30); }
    }
    const se = $('.g-se', gd);
    if (se) {
      const sr = sessRows();
      const em = $('.ch em', se);
      if (em) em.textContent = `${sr.filter(r => !/Not running|^0 /.test(r[2])).length} running`;
      const rowEms = $$('.rows .sr em', se);
      sr.forEach((r, i) => { if (rowEms[i]) rowEms[i].textContent = r[2]; });
    }
    const pr = $('.g-pr', gd);
    if (pr) {
      const pt = $('.pt', pr);
      if (pt) {
        const tmp = document.createElement('div');
        tmp.innerHTML = procs(6);
        const nextPt = tmp.firstElementChild;
        if (nextPt) pt.replaceWith(nextPt);
      }
    }
    const ac = $('.g-ac', gd);
    if (ac && S.events.length) {
      const evWrap = $('.tl2, .empty', ac);
      if (evWrap) {
        const tmp = document.createElement('div');
        tmp.innerHTML = evList(4);
        if (tmp.firstElementChild) evWrap.replaceWith(tmp.firstElementChild);
      }
    }
    syncQuickActions();
    return true;
  }

  if (S.view === 'mo') {
    const cards = $$('.gd > .cd', mainIn);
    if (cards.length < 5) return false;
    const cu = cards[0], mm = cards[1], nw = cards[2], pr = cards[4];
    if (cu) {
      const bn = $('.bn', cu); if (bn) bn.innerHTML = `${Math.round(s.cpu_now)}<i>%</i>`;
      const sm = $('small', cu); if (sm) sm.textContent = `Load ${(s.load || []).map(x => x.toFixed(2)).join(' ')}`;
      _patchSvgArea($('svg.chart', cu), s.cpu, 48);
      const bars = $$('.cores i', cu);
      const pc = s.per_core || [];
      if (bars.length === pc.length) pc.forEach((h, i) => bars[i].style.setProperty('--h', `${clamp(h, 2, 100)}%`));
    }
    if (mm) {
      const dn = $('.dn1', mm);
      if (dn) {
        const c2 = dn.querySelectorAll('circle')[1];
        if (c2) c2.setAttribute('stroke-dasharray', `${usedP} 100`);
        const b = $('b', dn); if (b) b.innerHTML = `${usedP}<i>%</i>`;
      }
      const mt2 = $('.mt2 .bn', mm); if (mt2) mt2.innerHTML = `${(m.used / 1e9).toFixed(1)}<i>GB</i>`;
      const lg = $$('.lgd1 div b', mm);
      if (lg[0]) lg[0].textContent = fb(m.used);
      if (lg[1]) lg[1].textContent = fb(m.cached);
      if (lg[2]) lg[2].textContent = m.swap_total ? fb(m.swap_used) : '—';
    }
    if (nw) {
      const dls = $$('.dl div b', nw);
      if (dls[0]) dls[0].textContent = `${rx} ${rxu}`;
      if (dls[1]) dls[1].textContent = `${tx} ${txu}`;
      if (dls[2]) dls[2].textContent = `${rtt()} ms`;
      const svgs = $$('svg.chart', nw);
      if (svgs[0]) _patchSvgArea(svgs[0], norm(s.rx), 38);
      if (svgs[1]) _patchSvgArea(svgs[1], norm(s.tx), 38);
    }
    if (pr) {
      const pt = $('.pt', pr);
      if (pt) {
        const tmp = document.createElement('div');
        tmp.innerHTML = procs(8);
        if (tmp.firstElementChild) pt.replaceWith(tmp.firstElementChild);
      }
    }
    return true;
  }
  return false;
}

async function refreshData({ force = false } = {}) {
  if (RELAY_HOST) return;
  if (_refreshInFlight && !force) return;
  _refreshInFlight = true;
  const seq = ++_refreshSeq;
  const tick = _refreshTick++;
  try {
    const pt0 = performance.now();
    const [pingRes, sysRes] = await Promise.allSettled([
      api('ping'),
      api('system?view=' + encodeURIComponent(S.view || 'ov')),
    ]);
    const rttMs = Math.round(performance.now() - pt0);
    if (seq !== _refreshSeq) return;
    if (pingRes.status === 'fulfilled') {
      S.rtt.push(rttMs);
      if (S.rtt.length > 20) S.rtt.shift();
      if (pingRes.value?.desktop && S.sys) S.sys.desktop = pingRes.value.desktop;
    }
    if (sysRes.status === 'fulfilled') {
      S.sys = sysRes.value;
      if (S.sys?.desktop) S.viewOnly = !!S.sys.desktop.view_only;
      S.off = false;
    } else {
      S.off = true;
    }
    if (force || tick % 4 === 0) {
      const [evRes, paRes] = await Promise.allSettled([api('events'), api('public-access')]);
      if (seq !== _refreshSeq) return;
      if (evRes.status === 'fulfilled') S.events = evRes.value;
      if (paRes.status === 'fulfilled') S.pa = paRes.value;
    }
    if (seq !== _refreshSeq) return;
    syncQuickActions();
    if (RD_INST) { RD_INST.syncToolbar(); RD_INST.syncLockOverlay(); }
  } finally {
    _refreshInFlight = false;
  }
  if ((S.view === 'ov' || S.view === 'mo') && !S.dlg) {
    const mainIn = $('#main-in');
    if (!mainIn) { render(); return; }
    const mainHd = $('#main-hd');
    const stPill = mainHd?.querySelector('.st em');
    if (stPill && !S.off) stPill.textContent = rtt() + ' ms';
    if (!force && Date.now() < scrollQuiet) return;
    if (mainIn.contains(document.activeElement) && /^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName)) return;
    if (patchLiveView(mainIn)) return;
    const prevScroll = mainIn.scrollTop;
    mainIn.innerHTML = pageHTML();
    syncHeaderLayer();
    if (prevScroll > 0) mainIn.scrollTop = prevScroll;
  }
}

async function loadViewData(v) {
  if (RELAY_HOST) return;
  if (v === 'mo') {
    S.services = (await api('services')).services || [];
    S.diag = await api('diagnostics').catch(() => S.diag);
  }
  if (v === 'sd') {
    S.sessions = await api('sessions');
    S.trusted = await api('trusted-devices');
    S.history = await api('login-history');
  }
  if (v === 'pa') { S.pa = await api('public-access'); }
  if (v === 'se') {
    const m = await api('mfa/status');
    S.mfa = { ...S.mfa, ...m };
    S.checkup = await api('security/checkup').catch(() => S.checkup);
    S.approvals = (await api('desktop/approvals').catch(() => ({ approvals: [] }))).approvals || [];
    S.notif = await api('notifications/settings').catch(() => S.notif);
    S.passkeys = await api('webauthn/credentials');
  }
  if (v === 'ov' || v === 'pf') {
    const sc = await api('shortcuts');
    S.shortcuts = sc.shortcuts || [];
    S.shortcutSuggestions = sc.suggestions || [];
  }
  if (v === 'pf') {
    if (!S.updateInfo && !S.updateChecking) checkUpdates(false, true);
    api('system/update-status').then(st => {
      S.updateStatus = st;
      if (st?.state === 'running' && !_updatePollTimer) { S.updateBusy = true; startUpdatePoll(); }
      if (S.view === 'pf') render();
    }).catch(() => {});
  }
}

/* ---------------- Event Listeners ---------------- */
function showSbTip(el) {
  const tip = $('#sb-tip');
  const app = $('#app');
  if (!tip || !app || !app.classList.contains('rail') || mob()) return;
  const txt = el?.dataset?.tip;
  if (!txt) return;
  const r = el.getBoundingClientRect();
  tip.textContent = txt;
  tip.style.left = (r.right + 10) + 'px';
  tip.style.top = (r.top + r.height / 2) + 'px';
  tip.setAttribute('aria-hidden', 'false');
  tip.classList.add('on');
}
function hideSbTip() {
  const tip = $('#sb-tip');
  if (!tip) return;
  tip.classList.remove('on');
  tip.setAttribute('aria-hidden', 'true');
}

document.addEventListener('mouseover', e => {
  const t = e.target.closest('.sb [data-tip]');
  if (t) showSbTip(t);
});
document.addEventListener('mouseout', e => {
  const t = e.target.closest('.sb [data-tip]');
  if (t && !t.contains(e.relatedTarget)) hideSbTip();
});
document.addEventListener('focusin', e => {
  const t = e.target.closest('.sb [data-tip]');
  if (t) showSbTip(t);
});
document.addEventListener('focusout', e => {
  const t = e.target.closest('.sb [data-tip]');
  if (t) hideSbTip();
});

document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k' && S.auth === 'app') {
    e.preventDefault();
    if (S.dlg?.type === 'cp') closeDlg(); else openDlg({ type: 'cp' });
  } else if (e.key === 'Escape') {
    if (S.dlg) closeDlg();
    else if (S.sbOpen) { S.sbOpen = false; applyTheme(); }
  } else if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-a][role="button"]')) {
    e.preventDefault();
    e.target.click();
  }
});

document.addEventListener('input', e => {
  const el = e.target;
  if (el.dataset.i === 'rng') { P[el.dataset.k] = Number(el.value); savePrefs(); applyTheme(); }
  if (el.dataset.i === 'acc') { P.ac = el.value; savePrefs(); applyTheme(); const c = el.parentElement?.querySelector('code'); if (c) c.textContent = el.value.toUpperCase(); }
  if (el.dataset.i === 'meter') { const m = $('#se-meter'); if (m) m.innerHTML = meter(el.value); }
  if (el.dataset.i === 'un') { const r = $('#pf-pwr'); if (r) r.style.display = el.value.trim() !== S.user?.username ? '' : 'none'; }
});

document.addEventListener('click', async e => {
  const el = e.target.closest('[data-a]');
  if (!el) return;
  const a = el.dataset.a, v = el.dataset.v, k = el.dataset.k;

  if (a === 'closedlg') { closeDlg(); return; }
  if (a === 'cp') { openDlg({ type: 'cp' }); return; }
  if (a === 'sb-tog') {
    const fr = $('#app');
    if (mob()) { S.sbOpen = !S.sbOpen; syncSidebarState(fr); return; }
    if (fr) {
      fr.classList.add('sb-anim');
      clearTimeout(fr._sbAnimT);
      fr._sbAnimT = setTimeout(() => { fr.classList.remove('sb-anim'); syncHeaderLayer(); RD_INST?.pad?.sync(); if (S.tab && TERM_INST[S.tab]) { try { TERM_INST[S.tab].fit.fit(); } catch {} } }, 240);
    }
    if (fr && fr.clientWidth > 0 && fr.clientWidth <= 899) { S.tbExp = !S.tbExp; syncSidebarState(fr); hideSbTip(); }
    else { P.sb = P.sb === 'i' ? 'l' : 'i'; savePrefs(); syncSidebarState(fr); hideSbTip(); }
    return;
  }
  if (a === 'mob-sb') {
    S.sbOpen = !S.sbOpen;
    applyTheme();
    if (S.sbOpen) setTimeout(() => $('.sb .sb-tog')?.focus(), 40);
    return;
  }
  if (a === 'mob-sb-close') { S.sbOpen = false; applyTheme(); return; }
  if (a === 'go') { _renderedView = null; if (RD_INST) { if (v !== 'rd' && RD_INST.state === 'connected') { clearTimeout(RD_INST._idleGraceT); RD_INST._idleGraceT = setTimeout(() => { if (S.view !== 'rd' && RD_INST?.state === 'connected') RD_INST.disconnect(); }, 60000); } else if (v === 'rd') { clearTimeout(RD_INST._idleGraceT); } } if (v !== 'rd' && v !== 'tm' && document.documentElement.classList.contains('fs')) { document.documentElement.classList.remove('fs'); try { if (document.fullscreenElement) document.exitFullscreen?.()?.catch?.(() => {}); } catch {} } closeDlg(); S.sbOpen = false; hideSbTip(); S.view = v; S.pfp = ''; await loadViewData(v).catch(() => {}); render(); return; }
  if (a === 'hs') { S.hs = v; render(); return; }
  if (a === 'pfc') { S.pfc = v; render(); return; }
  if (a === 'pfp') { _renderedView = null; S.pfp = v; render(); return; }
  if (a === 'pref') { P[k] = isNaN(v) || String(v).startsWith('#') ? v : Number(v); savePrefs(); applyTheme(); render(); return; }
  if (a === 'tog') { P[k] = !P[k]; savePrefs(); applyTheme(); render(); return; }
  if (a === 'resetp') { P = { ...D }; savePrefs(); applyTheme(); render(); toast('Appearance reset'); return; }

  if (a === 'wpup') {
    const inp = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/jpeg,image/png,image/webp,image/*' });
    inp.onchange = async () => {
      const f = inp.files?.[0]; if (!f) return;
      const upBtn = $('.wp .up');
      upBtn?.classList.add('busy');
      try {
        let payload = f;
        const okMime = ['image/jpeg', 'image/png', 'image/webp'].includes((f.type || '').toLowerCase());
        if (!okMime || f.size > 5_500_000) {
          try {
            let bmp = null, objUrl = '';
            if (typeof createImageBitmap === 'function') bmp = await createImageBitmap(f);
            else {
              objUrl = URL.createObjectURL(f);
              bmp = await new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = rej; im.src = objUrl; });
            }
            const sw = bmp.width || bmp.naturalWidth, sh = bmp.height || bmp.naturalHeight;
            const scale = Math.min(1, 3840 / Math.max(1, sw, sh));
            const cw = Math.max(1, Math.round(sw * scale)), ch = Math.max(1, Math.round(sh * scale));
            const cv = document.createElement('canvas');
            cv.width = cw; cv.height = ch;
            cv.getContext('2d').drawImage(bmp, 0, 0, cw, ch);
            bmp.close?.();
            if (objUrl) URL.revokeObjectURL(objUrl);
            let blob = await new Promise(res => cv.toBlob(res, 'image/jpeg', 0.9));
            if (blob && blob.size > 5_500_000) blob = await new Promise(res => cv.toBlob(res, 'image/jpeg', 0.78));
            if (blob) payload = blob;
          } catch {}
        }
        const r = await api('wallpaper', { method: 'PUT', raw: payload });
        const ver = r?.v ?? r?.ts;
        if (!ver) throw new Error('Wallpaper was not saved by server');
        _wpLoadedUrl = '';
        _wpLoadingUrl = '';
        P.wpv = ver; P.wp = UPI;
        await savePrefs(true);
        render();
        toast('Wallpaper updated');
      } catch (ex) {
        toast(ex.message || 'Wallpaper upload failed', true);
      } finally {
        $('.wp .up')?.classList.remove('busy');
      }
    };
    inp.click(); return;
  }
  if (a === 'wprm') {
    try {
      await api('wallpaper', { method: 'DELETE' });
      _wpLoadedUrl = '';
      _wpLoadingUrl = '';
      P.wpv = 0; P.wp = 0;
      await savePrefs(true);
      render();
      toast('Wallpaper removed');
    } catch (ex) { toast(ex.message || 'Could not remove wallpaper', true); }
    return;
  }

  if (a === 'avatar') {
    const inp = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/*' });
    inp.onchange = async () => {
      const f = inp.files?.[0]; if (!f) return;
      try { const r = await api('profile/avatar', { method: 'PUT', raw: f }); S.user.avatar = r.avatar; render(); toast('Profile photo updated'); }
      catch (ex) { toast(ex.message, true); }
    };
    inp.click(); return;
  }
  if (a === 'avrm') { await api('profile/avatar', { method: 'DELETE' }); S.user.avatar = 0; render(); toast('Profile photo removed'); return; }
  if (a === 'saveprof') {
    try {
      const r = await api('profile', { method: 'PATCH', body: { display: $('#pf-dn').value, username: $('#pf-un').value, password: $('#pf-pw')?.value || '' } });
      S.user = r.user; render(); toast('Profile saved');
    } catch (ex) { const er = $('#pf-er'); if (er) er.textContent = ex.message; }
    return;
  }

  if (a === 'dosetup' || a === 'dologin') {
    await runAuthSubmit(a);
    return;
  }
  if (a === 'walogin') {
    try {
      const opts = await api('webauthn/login/options', { method: 'POST', body: { username: $('#au-un')?.value || '' } });
      const challengeStr = opts.challenge;
      opts.challenge = b64uToBuf(challengeStr);
      if (opts.allowCredentials) opts.allowCredentials = opts.allowCredentials.map(c => ({ ...c, id: b64uToBuf(c.id) }));
      const cred = await navigator.credentials.get({ publicKey: opts });
      const authData = bufToB64u(cred.response.authenticatorData);
      const clientData = bufToB64u(cred.response.clientDataJSON);
      const sig = bufToB64u(cred.response.signature);
      const userHandle = cred.response.userHandle ? bufToB64u(cred.response.userHandle) : null;
      await api('webauthn/login/verify', { method: 'POST', body: {
        challenge: challengeStr,
        id: cred.id, rawId: bufToB64u(cred.rawId), type: cred.type,
        authenticatorData: authData, clientDataJSON: clientData, signature: sig, userHandle,
        response: { authenticatorData: authData, clientDataJSON: clientData, signature: sig, userHandle },
      } });
      await boot();
    } catch (ex) { $('#au-er').textContent = ex.message || 'Passkey sign-in failed'; }
    return;
  }
  if (a === 'logout') { await api('logout', { method: 'POST' }); S.auth = 'login'; S.user = null; render(); return; }

  if (a === 'qa') {
    if (v === 'logout') { await api('logout', { method: 'POST' }); S.auth = 'login'; S.user = null; render(); return; }
    if (v === 'lock' || v === 'mute') {
      if (v === 'mute' && !AUD().available) return;
      try {
        const r = await api('action/' + v, { method: 'POST' });
        if (v === 'mute' && r?.audio) {
          S.sys = S.sys || {};
          S.sys.audio = r.audio;
          syncQuickActions();
        }
        toast(v === 'lock' ? 'Computer locked' : (AUD().muted ? 'Audio muted' : 'Audio unmuted'));
        refreshData({ force: true });
      } catch (ex) { toast(ex.message, true); }
      return;
    }
    openDlg({ type: 'power', action: v }); return;
  }
  if (a === 'power') { openDlg({ type: 'power', action: v || 'shutdown' }); return; }
  if (a === 'confpower') {
    try {
      const pw = $('#pw-conf').value;
      const totp_code = $('#pw-totp')?.value || '';
      const tk = await api(`power/${v}/token`, { method: 'POST' });
      await api(`power/${v}`, { method: 'POST', body: { password: pw, totp_code, token: tk.token } });
      closeDlg(); toast(`${v} requested`);
    } catch (ex) { const er = $('#pw-er'); if (er) er.textContent = ex.message; }
    return;
  }

  if (a === 'rundiag') { S.diag = await api('diagnostics'); render(); toast('Diagnostics updated'); return; }
  if (a === 'padiag') { S.pa.diagnostics = await api('public-access/diagnose', { method: 'POST', body: {} }); render(); toast('Network check complete'); return; }
  if (a === 'paddns') { try { await api('public-access/ddns-update', { method: 'POST' }); toast('DDNS update triggered'); } catch (ex) { toast(ex.message, true); } return; }
  if (a === 'copyurl') { navigator.clipboard?.writeText(v).then(() => toast('Public URL copied')); return; }
  if (a === 'patog') { el.classList.toggle('on'); return; }
  if (a === 'pasave') {
    try {
      const enabled = $('#pa-en').classList.contains('on');
      const dom = $('#pa-dom').value.trim();
      const ddns = $('#pa-ddns').value;
      const body = {
        enabled, mode: $('#pa-mode').value, ddns_provider: ddns,
        custom_domain: ddns === 'none' ? dom : '', ddns_domain: ddns !== 'none' ? dom : '',
        relay_url: $('#pa-rel').value.trim(), password: $('#pa-pw').value,
      };
      if ($('#pa-tok').value) body.ddns_token = $('#pa-tok').value;
      S.pa = await api('public-access', { method: 'PUT', body });
      render(); toast('Public Access settings saved');
    } catch (ex) { $('#pa-er').textContent = ex.message; }
    return;
  }

  if (a === 'savepw') {
    if ($('#se-new').value !== $('#se-cf').value) { $('#se-er').textContent = 'Passwords do not match'; return; }
    try { await api('password', { method: 'POST', body: { current: $('#se-cur').value, new: $('#se-new').value } }); toast('Password updated'); }
    catch (ex) { $('#se-er').textContent = ex.message; }
    return;
  }
  if (a === 'mfasetup') { S.mfa.setup = await api('mfa/setup', { method: 'POST' }); render(); return; }
  if (a === 'mfacancel') { S.mfa.setup = null; render(); return; }
  if (a === 'mfaenable') {
    try {
      const r = await api('mfa/enable', { method: 'POST', body: { code: $('#mfa-code').value } });
      S.mfa = { enabled: true, backup_codes_remaining: r.backup_codes.length, setup: null, backupCodes: r.backup_codes };
      render(); toast('Two-factor authentication enabled');
    } catch (ex) { toast(ex.message, true); }
    return;
  }
  if (a === 'mfadisable') {
    try {
      await api('mfa/disable', { method: 'POST', body: { password: $('#mfa-dpw').value, totp_code: $('#mfa-dtotp')?.value || '' } });
      S.mfa = { enabled: false, backup_codes_remaining: 0, setup: null, backupCodes: null };
      render(); toast('Two-factor authentication disabled');
    } catch (ex) { toast(ex.message, true); }
    return;
  }
  if (a === 'addpk') {
    try {
      const opts = await api('webauthn/register/options', { method: 'POST', body: {} });
      const challengeStr = opts.challenge;
      opts.challenge = b64uToBuf(challengeStr);
      opts.user.id = b64uToBuf(opts.user.id);
      if (opts.excludeCredentials) opts.excludeCredentials = opts.excludeCredentials.map(c => ({ ...c, id: b64uToBuf(c.id) }));
      const cred = await navigator.credentials.create({ publicKey: opts });
      const attObj = bufToB64u(cred.response.attestationObject);
      const clientData = bufToB64u(cred.response.clientDataJSON);
      await api('webauthn/register/verify', { method: 'POST', body: {
        challenge: challengeStr,
        name: navigator.userAgentData?.platform || navigator.platform || 'Passkey',
        id: cred.id, rawId: bufToB64u(cred.rawId), type: cred.type,
        attestationObject: attObj, clientDataJSON: clientData,
        response: { attestationObject: attObj, clientDataJSON: clientData },
      } });
      await loadViewData('se'); render(); toast('Passkey registered');
    } catch (ex) { toast(ex.message || 'Passkey registration cancelled', true); }
    return;
  }
  if (a === 'delpk') { await api('webauthn/credentials/' + v, { method: 'DELETE' }); await loadViewData('se'); render(); toast('Passkey removed'); return; }
  if (a === 'trustthis') { await api('trusted-devices', { method: 'POST', body: {} }); await loadViewData('sd'); render(); toast('Browser trusted'); return; }
  if (a === 'revoketrust') { await api('trusted-devices/' + v, { method: 'DELETE' }); await loadViewData('sd'); render(); toast('Trusted device revoked'); return; }
  if (a === 'revokesess') { await api('sessions/' + v, { method: 'DELETE' }); await loadViewData('sd'); render(); toast('Session signed out'); return; }
  if (a === 'revokeall') { await api('sessions/revoke-others', { method: 'POST' }); await loadViewData('sd'); render(); toast('Signed out other devices'); return; }
  if (a === 'addsc') { await api('shortcuts', { method: 'POST', body: { name: k, cmd: v } }); await loadViewData('pf'); render(); toast('Shortcut added'); return; }
  if (a === 'createsc') { await api('shortcuts', { method: 'POST', body: { name: $('#sc-name').value, cmd: $('#sc-cmd').value } }); await loadViewData('pf'); render(); toast('Shortcut created'); return; }
  if (a === 'delsc') { await api('shortcuts/' + v, { method: 'DELETE' }); await loadViewData('pf'); render(); return; }
  if (a === 'launchsc') { try { await api(`shortcuts/${v}/launch`, { method: 'POST' }); toast('Launched'); } catch (ex) { toast(ex.message, true); } return; }
  if (a === 'chkupdate') { checkUpdates(true, false); return; }
  if (a === 'doupdate') { openDlg({ type: 'update', version: S.updateInfo?.latest_version || '' }); return; }
  if (a === 'confupdate') { await startSelfUpdate(); return; }

  /* Remote Desktop actions */
  if (a === 'rdconn' && RD_INST) { RD_INST.connect(); return; }
  if (a === 'rdunlock' && RD_INST) {
    try {
      const res = await api('desktop/unlock', { method: 'POST', body: { password: $('#rd-ul-pw')?.value || '', totp_code: $('#rd-ul-totp')?.value || '' } });
      if (S.sys && res?.desktop) S.sys.desktop = res.desktop;
      RD_INST.syncLockOverlay();
      RD_INST.syncToolbar();
      toast('Remote desktop unlocked');
    } catch (ex) {
      const er = $('#rd-ul-er'); if (er) er.textContent = ex.message || 'Unlock failed';
    }
    return;
  }
  if (a === 'rddisc' && RD_INST) { RD_INST.disconnect(); return; }
  if (a === 'pwvis') {
    const inp = $('#' + v);
    if (inp) {
      const show = inp.type === 'password';
      inp.type = show ? 'text' : 'password';
      el.innerHTML = ico(show ? 'eye-off' : 'eye');
    }
    return;
  }
  if (a === 'rdbar' && RD_INST) { if (RD_INST.dtb.classList.contains('on')) RD_INST.hideToolbar(); else RD_INST.showToolbar(); return; }
  if (a === 'rdhide' && RD_INST) { RD_INST.hideToolbar(); return; }
  if (a === 'rdpos') {
    const order = ['top', 'right', 'bottom', 'left'];
    P.dtbPos = order[(order.indexOf(P.dtbPos || 'top') + 1) % order.length];
    savePrefs(); RD_INST?.syncPos(); toast('Toolbar docked ' + P.dtbPos); return;
  }
  if (a === 'rdkeys' && RD_INST) { P.kbarOpen = RD_INST.dtbKeys.classList.toggle('on'); RD_INST.root.classList.toggle('kbar-open', P.kbarOpen); savePrefs(); return; }
  if (a === 'rdkbar' && RD_INST) { P.kbarOpen = !P.kbarOpen; savePrefs(); RD_INST.dtbKeys.classList.toggle('on', P.kbarOpen); RD_INST.root.classList.toggle('kbar-open', P.kbarOpen); const btn = $('#rd-kbar-tog', RD_INST.root); if (btn) btn.innerHTML = ico(P.kbarOpen ? 'adn' : 'aup'); setTimeout(() => RD_INST.pad.sync(), 80); return; }
  if (a === 'perftest') {
    toast('Running performance test…');
    const rtts = [];
    let last = null;
    for (let i = 0; i < 5; i++) {
      const t0 = performance.now();
      last = await api('performance/test');
      rtts.push(Math.round(performance.now() - t0));
    }
    const minR = Math.min(...rtts), maxR = Math.max(...rtts);
    const avgR = Math.round(rtts.reduce((a, b) => a + b, 0) / rtts.length);
    const jitter = Math.round(rtts.reduce((a, b) => a + Math.abs(b - avgR), 0) / rtts.length);
    S.perf = { ...last, rtt_samples_ms: rtts, rtt_min_ms: minR, rtt_max_ms: maxR, rtt_avg_ms: avgR, jitter_ms: jitter };
    render(); toast('Performance test complete'); return;
  }
  if (a === 'perfdl' && S.perf) {
    const blob = new Blob([JSON.stringify(S.perf, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    Object.assign(document.createElement('a'), { href: url, download: 'remotelydex-perf-report.json' }).click();
    URL.revokeObjectURL(url); return;
  }
  if (a === 'app_ok') {
    const pw = prompt('Enter your password to approve desktop access:');
    if (pw === null) return;
    let totp = '';
    if (S.user?.totp_enabled) {
      const t = prompt('Enter your 6-digit 2FA code:');
      if (t === null) return;
      totp = t;
    }
    try {
      await api(`desktop/approvals/${v}/approve`, { method: 'POST', body: { password: pw, totp_code: totp } });
      await loadViewData('se'); render(); toast('Desktop access approved');
    } catch (ex) { toast(ex.message, true); }
    return;
  }
  if (a === 'app_no') { await api(`desktop/approvals/${v}/reject`, { method: 'POST' }); await loadViewData('se'); render(); toast('Desktop access rejected'); return; }
  if (a === 'desklock') { await api('desktop/lock', { method: 'POST' }); await refreshData({ force: true }); render(); toast('Remote desktop locked'); return; }
  if (a === 'nf_tog') { el.classList.toggle('on'); return; }
  if (a === 'notifsave') {
    try {
      S.notif = await api('notifications/settings', { method: 'PUT', body: {
        notify_new_device: $('#nf-new')?.classList.contains('on'),
        notify_failed_login: $('#nf-fail')?.classList.contains('on'),
        ntfy_url: $('#nf-ntfy')?.value || '',
        alert_webhook: $('#nf-hook')?.value || '',
      } });
      render(); toast('Notification settings saved');
    } catch (ex) { toast(ex.message, true); }
    return;
  }
  if (a === 'deskset') {
    const cur = S.sys?.desktop || {};
    const body = {};
    if (v === 'view_only') body.view_only = !cur.view_only;
    if (v === 'require_approval') body.require_approval = !cur.require_approval;
    if (v === 'idle_lock') { const opts = [0, 5, 15, 30, 60]; body.idle_lock_min = opts[(opts.indexOf(cur.idle_lock_min ?? 15) + 1) % opts.length]; }
    try {
      let res;
      try {
        res = await api('vnc/desktop/settings', { method: 'POST', body });
      } catch (ex) {
        if (ex.status !== 403) throw ex;
        const pw = prompt('Enter your password to relax desktop protection:');
        if (!pw) return;
        body.password = pw;
        if (S.user?.totp_enabled) {
          const code = prompt('Enter your 6-digit 2FA or recovery code:');
          if (!code) return;
          body.totp_code = code;
        }
        res = await api('vnc/desktop/settings', { method: 'POST', body });
      }
      if (S.sys) S.sys.desktop = res.desktop;
      S.viewOnly = !!(S.userViewOnly || res.desktop?.view_only);
      if (RD_INST?.rfb) RD_INST.rfb.viewOnly = RD_INST.isViewOnly();
      RD_INST?.pad?.sync();
      RD_INST?.syncToolbar();
      render(); toast('Desktop protection updated');
    } catch (ex) {
      toast(ex?.message || 'Could not update desktop protection', true);
    }
    return;
  }
  if (a === 'rdpad' && RD_INST) { P.pad = P.pad === 'pad' ? 'direct' : 'pad'; savePrefs(); RD_INST.pad.sync(); RD_INST.syncToolbar(); return; }
  if (a === 'rdzoom' && RD_INST) { RD_INST.zoom(); RD_INST.syncToolbar(); return; }
  if (a === 'rdqual') {
    const order = ['low', 'balanced', 'high'];
    P.qual = order[(order.indexOf(P.qual) + 1) % order.length];
    savePrefs();
    if (!RELAY_TX) api('vnc/desktop/profile', { method: 'POST', body: { profile: P.qual } }).catch(() => {});
    if (RD_INST?.rfb) {
      const q = QUAL_MAP[P.qual] || QUAL_MAP.balanced;
      RD_INST.rfb.qualityLevel = q[0]; RD_INST.rfb.compressionLevel = q[1];
    }
    RD_INST?.syncToolbar();
    toast(`Quality: ${P.qual}`); return;
  }
  if (a === 'rdfull') {
    await toggleAppFullscreen();
    if (RD_INST) RD_INST.hideToolbar();
    return;
  }
  if (a === 'rdcancel' && RD_INST) { RD_INST.disconnect(); return; }
  if (a === 'rdretry' && RD_INST) { clearTimeout(RD_INST._recT); RD_INST.tries = 0; RD_INST.connect(); return; }
  if (a === 'rdvo') {
    if (S.sys?.desktop?.view_only) {
      toast('Host view-only protection is enabled in Preferences', true);
      return;
    }
    S.userViewOnly = !S.userViewOnly;
    S.viewOnly = S.userViewOnly;
    if (RD_INST?.rfb) RD_INST.rfb.viewOnly = RD_INST.isViewOnly();
    RD_INST?.pad?.sync();
    RD_INST?.syncToolbar();
    toast(S.viewOnly ? 'Viewer view-only mode ON' : 'Interactive control ON');
    return;
  }
  if (a === 'rdtext' && RD_INST) {
    if (RD_INST.isViewOnly()) { toast('View-only mode is active', true); return; }
    const txtIn = prompt('Type text to send to the remote desktop:');
    if (txtIn) { RD_INST.text(txtIn); toast('Text sent'); }
    return;
  }
  if (a === 'lockdown') {
    try {
      await api('security/lockdown', { method: 'POST', body: { password: $('#lk-pw')?.value || '', totp_code: $('#lk-totp')?.value || '' } });
      location.reload();
    } catch (ex) { const er = $('#lk-er'); if (er) er.textContent = ex.message; }
    return;
  }
  if (a === 'bkexport') {
    const data = await api('backup/export');
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    Object.assign(document.createElement('a'), { href: url, download: 'remotelydex-settings-backup.json' }).click();
    URL.revokeObjectURL(url);
    toast('Settings backup downloaded');
    return;
  }
  if (a === 'bkimport') {
    const inp = Object.assign(document.createElement('input'), { type: 'file', accept: 'application/json' });
    inp.onchange = async () => {
      const f = inp.files?.[0]; if (!f) return;
      try {
        const obj = JSON.parse(await f.text());
        await api('backup/restore', { method: 'POST', body: obj });
        if (obj.prefs) { P = { ...D, ...obj.prefs }; savePrefs(); applyTheme(); }
        render(); toast('Settings backup restored');
      } catch (ex) { toast(ex.message || 'Invalid backup file', true); }
    };
    inp.click();
    return;
  }
  if (a === 'rdcad' && RD_INST?.rfb) { if (RD_INST.isViewOnly()) { toast('View-only mode is active', true); return; } RD_INST.rfb.sendCtrlAltDel(); toast('Sent Ctrl+Alt+Del'); return; }
  if (a === 'rdpaste' && RD_INST?.rfb) { if (RD_INST.isViewOnly()) { toast('View-only mode is active', true); return; } navigator.clipboard?.readText().then(t => { RD_INST.rfb.clipboardPasteFrom(t); toast('Pasted'); }).catch(() => toast('Clipboard unavailable', true)); return; }
  if (a === 'rk' && RD_INST) {
    if (RD_INST.isViewOnly()) { toast('View-only mode is active', true); return; }
    if (MODS[v]) { S.mods[MODS[v]] = S.mods[MODS[v]] ? 0 : 1; syncMods(); } else RD_INST.key(v);
    return;
  }
  if (a === 'rkb' && RD_INST) { if (RD_INST.isViewOnly()) { toast('View-only mode is active', true); return; } kbTarget = RD_INST; kbin.focus({ preventScroll: true }); return; }

  /* Terminal tabs & keys */
  if (a === 'tmtab') { S.tab = v; renderTerminal($('#w-tm')); return; }
  if (a === 'tmnew') { S.tmClosed = false; const t = await api('terminals', { method: 'POST', body: {} }); S.terms.push(t); S.tab = t.id; renderTerminal($('#w-tm')); return; }
  if (a === 'tmdel') {
    e.stopPropagation();
    const idx = S.terms.findIndex(x => x.id === v);
    await api('terminals/' + v, { method: 'DELETE' }).catch(() => {});
    disposeTermInst(v);
    S.terms = S.terms.filter(x => x.id !== v);
    if (S.tab === v) S.tab = S.terms[Math.min(idx, S.terms.length - 1)]?.id || null;
    if (!S.terms.length) S.tmClosed = true;
    renderTerminal($('#w-tm'));
    return;
  }
  if (a === 'tmdisc') {
    const ids = S.terms.map(x => x.id);
    await Promise.all(ids.map(id => api('terminals/' + id, { method: 'DELETE' }).catch(() => {})));
    ids.forEach(id => disposeTermInst(id));
    S.terms = [];
    S.tab = null;
    S.tmClosed = true;
    S.tmSelect = false;
    renderTerminal($('#w-tm'));
    toast('Terminal disconnected');
    return;
  }
  if (a === 'tmselect') {
    S.tmSelect = !S.tmSelect;
    $('#tm-sel-btn')?.classList.toggle('on', S.tmSelect);
    $('.tm-stage')?.classList.toggle('sel-on', S.tmSelect);
    if (S.tmSelect) {
      S.tmSelText = '';
      const bx = $('#tm-sel-ovl .tm-sel-box'); if (bx) bx.style.display = 'none';
      try { TERM_INST[S.tab]?.term?.textarea?.blur(); } catch {}
      toast('Select mode: drag box over text, then tap Copy');
    } else {
      S.tmSelText = '';
      const bx = $('#tm-sel-ovl .tm-sel-box'); if (bx) bx.style.display = 'none';
    }
    return;
  }
  if (a === 'tmcopy') {
    const inst = S.tab && TERM_INST[S.tab];
    const txt = (S.tmSelect && S.tmSelText) ? S.tmSelText : (inst?.term?.getSelection?.() || S.tmSelText || '');
    if (!txt) { toast('Select text first (tap Select then drag)'); return; }
    try {
      await navigator.clipboard.writeText(txt);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); } catch {}
      ta.remove();
    }
    toast('Copied to clipboard');
    return;
  }
  if (a === 'tmpaste') {
    const inst = S.tab && TERM_INST[S.tab];
    if (!inst || inst.ws?.readyState !== 1) return;
    try {
      const txt = await navigator.clipboard.readText();
      if (txt) inst.ws.send(new TextEncoder().encode(txt));
    } catch {
      toast('Clipboard read blocked by browser');
    }
    return;
  }
  if (a === 'tmkeyb') {
    const inst = S.tab && TERM_INST[S.tab];
    if (!inst) return;
    const ta = inst.term.textarea;
    if (ta && document.activeElement === ta && ta.inputMode !== 'none') {
      ta.inputMode = 'none';
      ta.blur();
      $('#tm-kb-btn')?.classList.remove('on');
    } else {
      S.tmSelect = false;
      $('#tm-sel-btn')?.classList.remove('on');
      $('.tm-stage')?.classList.remove('sel-on');
      if (ta) ta.inputMode = 'text';
      inst.term.focus();
      $('#tm-kb-btn')?.classList.add('on');
    }
    return;
  }
  if (a === 'tmfs') {
    await toggleAppFullscreen();
    return;
  }
  if (a === 'tkey' && S.tab && TERM_INST[S.tab]) {
    const seq = { Esc: '\x1b', Tab: '\t', 'Ctrl+C': '\x03', PgUp: '\x1b[5~', PgDn: '\x1b[6~', Up: '\x1b[A', Down: '\x1b[B', Right: '\x1b[C', Left: '\x1b[D' }[v];
    if (seq && TERM_INST[S.tab].ws?.readyState === 1) TERM_INST[S.tab].ws.send(new TextEncoder().encode(seq));
    return;
  }
});

window.addEventListener('resize', () => { if (S.auth === 'app' && DV !== calcDV()) render(); });

async function boot() {
  applyTheme();
  if (RELAY_HOST) { S.auth = 'login'; render(); return; }
  const st = await api('state');
  if (st.setup) { S.auth = 'setup'; render(); return; }
  if (!st.authed) { S.auth = 'login'; render(); return; }
  S.auth = 'app';
  S.user = st.user;
  try { const pr = await api('prefs'); P = { ...D, ...pr }; } catch {}
  await loadViewData('ov').catch(() => {});
  await refreshData();
  render();
  if (!RELAY_HOST) setTimeout(() => { checkUpdates(false, true); }, 1800);
}

let _updatePollTimer = null;
function stopUpdatePoll() {
  if (_updatePollTimer) { clearInterval(_updatePollTimer); _updatePollTimer = null; }
}
async function checkUpdates(force = false, silent = true) {
  if (RELAY_HOST || S.updateChecking) return;
  S.updateChecking = true;
  if (!silent && S.view === 'pf') render();
  try {
    const res = await api('system/update-check' + (force ? '?force=1' : ''));
    S.updateInfo = res;
    if (!silent) {
      if (res.update_available) toast('Update available: v' + res.latest_version);
      else if (res.ok) toast('RemotelyDEX is up to date');
      else toast(res.error || 'Could not check for updates', true);
    }
  } catch (ex) {
    if (!silent) toast(ex.message || 'Could not check for updates', true);
  } finally {
    S.updateChecking = false;
    if (!silent || S.updateInfo?.update_available || S.view === 'pf') render();
  }
}
function startUpdatePoll() {
  stopUpdatePoll();
  let sawRestart = false;
  _updatePollTimer = setInterval(async () => {
    try {
      const st = await api('system/update-status');
      S.updateStatus = st;
      if (st?.state === 'completed' || (sawRestart && st?.state !== 'running' && st?.state !== 'failed')) {
        stopUpdatePoll();
        S.updateBusy = false;
        toast('RemotelyDEX updated! Reloading…');
        setTimeout(() => location.reload(), 900);
        return;
      }
      if (st?.state === 'failed') {
        stopUpdatePoll();
        S.updateBusy = false;
        if (S.view === 'pf') render();
        toast(st.error || 'Update failed', true);
        return;
      }
      if (S.view === 'pf') render();
    } catch {
      sawRestart = true;
      S.updateStatus = { ...(S.updateStatus || {}), state: 'restarting' };
      if (S.view === 'pf') render();
      try {
        const h = await fetch(new URL('api/health', document.baseURI).href, { cache: 'no-store' });
        if (h.ok) {
          const j = await h.json().catch(() => null);
          if (j?.ok) {
            stopUpdatePoll();
            S.updateBusy = false;
            toast('RemotelyDEX updated! Reloading…');
            setTimeout(() => location.reload(), 900);
          }
        }
      } catch {}
    }
  }, 1500);
}
async function startSelfUpdate() {
  closeDlg();
  if (S.updateBusy) return;
  S.updateBusy = true;
  try {
    const res = await api('system/update', { method: 'POST', body: { target_version: S.updateInfo?.latest_version || '' } });
    S.updateStatus = res?.status || { state: 'running' };
    if (S.view === 'pf') render();
    if (S.updateStatus?.state === 'completed') {
      S.updateBusy = false;
      toast('RemotelyDEX updated!');
      return;
    }
    startUpdatePoll();
  } catch (ex) {
    S.updateBusy = false;
    toast(ex.message || 'Could not start update', true);
    if (S.view === 'pf') render();
  }
}

boot();
let _pollTimer = null;
async function _pollTick() {
  if (document.hidden || S.auth !== 'app') return;
  if (S.view === 'ov' || S.view === 'mo') {
    await refreshData();
  } else if (S.view === 'rd' && !RELAY_HOST) {
    try {
      const pr = await api('ping');
      if (pr?.desktop) {
        if (!S.sys) S.sys = {};
        S.sys.desktop = pr.desktop;
        S.viewOnly = !!(S.userViewOnly || pr.desktop.view_only);
        if (RD_INST) {
          if (RD_INST.rfb) RD_INST.rfb.viewOnly = RD_INST.isViewOnly();
          RD_INST.pad?.sync();
          RD_INST.syncToolbar();
          RD_INST.syncLockOverlay();
        }
      }
    } catch {}
  }
}
function _armPoll() {
  if (_pollTimer) return;
  _pollTimer = setInterval(_pollTick, 3000);
}
function _disarmPoll() {
  if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null; }
}
_armPoll();
export { E2EEClient };


let _authBusy = false;
async function runAuthSubmit(a) {
  if (_authBusy) return;
  _authBusy = true;
  const btn = $('#au-submit');
  if (btn) btn.disabled = true;
  try {
    if (a === 'dosetup') {
      await api('setup', { method: 'POST', body: { setup_secret: $('#au-sec').value, display: $('#au-dn').value, username: $('#au-un').value, password: $('#au-pw').value } });
      S.mfaTicket = ''; S.loginUser = ''; S.loginPass = '';
      await boot();
      return;
    }
    const un = $('#au-un')?.value ?? S.loginUser ?? '';
    const pw = $('#au-pw')?.value ?? S.loginPass ?? '';
    S.loginUser = un;
    S.loginPass = pw;
    if (RELAY_HOST) {
      if (!RELAY_TX) { RELAY_TX = new E2EERelayTransport(); RELAY_SAS = await RELAY_TX.connect(RELAY_HOST); }
      const r = await RELAY_TX.authenticate(un, pw, $('#au-totp')?.value || '');
      if (r.mfa_required) {
        S.mfaTicket = 'relay-mfa';
        render();
        setTimeout(() => $('#au-totp')?.focus(), 30);
        return;
      }
      if (!r.ok) throw new Error(r.error || 'Authentication failed');
      S.auth = 'app'; S.user = r.user; S.view = 'rd';
      S.mfaTicket = ''; S.loginUser = ''; S.loginPass = '';
      render();
      return;
    }
    const body = { username: un, password: pw };
    if (S.mfaTicket && $('#au-totp')) {
      body.mfa_ticket = S.mfaTicket;
      body.totp_code = $('#au-totp').value;
    }
    const r = await api('login', { method: 'POST', body });
    if (r.mfa_required) {
      S.mfaTicket = r.mfa_ticket;
      render();
      setTimeout(() => $('#au-totp')?.focus(), 30);
      return;
    }
    S.mfaTicket = ''; S.loginUser = ''; S.loginPass = '';
    await boot();
  } catch (ex) {
    const er = $('#au-er');
    if (er) er.textContent = ex.message;
  } finally {
    _authBusy = false;
    const b = $('#au-submit');
    if (b) b.disabled = false;
  }
}

document.addEventListener('submit', e => {
  if (e.target && e.target.id === 'au-form') {
    e.preventDefault();
    runAuthSubmit(S.auth === 'setup' ? 'dosetup' : 'dologin');
  }
});

document.addEventListener('fullscreenchange', () => {
  if (!document.fullscreenElement) document.documentElement.classList.remove('fs');
});

// Idle auto sign-out
let _lastActivity = Date.now();
for (const evName of ['pointerdown', 'keydown', 'scroll']) {
  document.addEventListener(evName, () => { _lastActivity = Date.now(); }, { passive: true });
}
setInterval(() => {
  if (S.auth === 'app' && P.idleMin > 0 && !RELAY_HOST && (Date.now() - _lastActivity > P.idleMin * 60 * 1000)) {
    api('logout', { method: 'POST' }).catch(() => {}).finally(() => location.reload());
  }
}, 15000);

// Pause polling when tab is hidden (preserve arguments like { force: true })
const _origRefreshData = refreshData;
refreshData = async function (...args) {
  if (document.hidden) return;
  return _origRefreshData(...args);
};

window.addEventListener('online', () => {
  if (S.view === 'rd' && RD_INST && !RD_INST.manual && (RD_INST.state === 'reconnecting' || RD_INST.state === 'error')) {
    RD_INST.tries = 0; RD_INST.connect();
  }
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { _disarmPoll(); } else { _armPoll(); _pollTick(); }
  if (!document.hidden && S.view === 'rd' && RD_INST && !RD_INST.manual) {
    const st = RD_INST.rfb?._sock?.readyState;
    const deadSock = st === 'closing' || st === 'closed' || st === 'unknown';
    if (deadSock) {
      try { RD_INST.rfb.disconnect(); } catch {}
      RD_INST.rfb = null;
      RD_INST.tries = 0;
      RD_INST.connect();
    } else if (RD_INST.state === 'reconnecting' || RD_INST.state === 'error') {
      RD_INST.tries = 0;
      RD_INST.connect();
    } else if (st === 'open') {
      if (!RELAY_TX) {
        api('ping').catch(() => {
          if (RD_INST && !RD_INST.manual && S.view === 'rd') {
            try { RD_INST.rfb?.disconnect(); } catch {}
            RD_INST.rfb = null;
            RD_INST.tries = 0;
            RD_INST.connect();
          }
        });
      }
      if (!RD_INST._wl) {
        try { navigator.wakeLock?.request('screen').then(wl => { if (RD_INST) RD_INST._wl = wl; }).catch(() => {}); } catch {}
      }
    }
  }
});

if ('serviceWorker' in navigator && !RELAY_HOST) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}
