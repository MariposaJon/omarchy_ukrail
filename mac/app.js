{
const $ = s => document.querySelector(s);
const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const NAMES = {}; const STATIONS = document.getElementById('stations').textContent.split(';').map(s => { const [c, n] = s.split('|'); NAMES[c] = n; return {c, n}; });
const nameOf = c => NAMES[c] || c;
const KEY = 'ukrail.mac.v1';
const DIR = '~/Library/Application Support/UK Rail', FILE = DIR + '/settings.json';
const S = {journeys: [], sel: 0, live: false, demo: false, notify: false, ...load()};
const V = {view: S.journeys.length ? 'board' : 'settings', offset: 0, editId: '', expanded: '', notices: false, busy: false, err: '', backoff: 0, nextPoll: 0, lastManual: 0, paused: false};
const cache = new Map(), details = new Map(), seen = new Map();
let desktop = null, perms = {}, trayOK = false, now = Date.now();

function load() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } }
function save() {
  const json = JSON.stringify(S);
  try { localStorage.setItem(KEY, json); } catch (e) {}
  if (desktop?.fs && perms['full-access'] === 'granted') desktop.fs.mkdir(DIR, {recursive: true}).then(() => desktop.fs.writeFile(FILE, json, 'utf8')).catch(() => {});
}
const J = () => S.journeys[S.sel] || null;
const route = j => j ? (j.ret ? [j.dest, j.origin] : [j.origin, j.dest]) : null;
const live = () => !!(desktop?.childProcess && perms['full-access'] === 'granted');
const ckey = () => { const r = route(J()); return r ? r.join('-') + ':' + V.offset + (S.demo ? ':demo' : '') : ''; };

// ---- Data access: curl through the Mac app (the page itself cannot reach other hosts) ----
async function get(path, params) {
  if (!/^\/[A-Za-z0-9/_-]+$/.test(path)) throw new RailError('Invalid API request.', 'config');
  const qs = params ? '?' + Object.entries(params).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&') : '';
  const url = API + path + qs;
  if (!/^[A-Za-z0-9:/._?=&%-]+$/.test(url)) throw new RailError('Invalid API request.', 'config');
  let r;
  try { r = await desktop.childProcess.exec(`/usr/bin/curl -sS --max-time 8 --proto =https --max-redirs 0 -H 'Accept: application/json' -A 'UKRailMac/1.0' -w '\\n%{http_code}' '${url}'`, {timeout: 10000}); }
  catch (e) { if (/^EPERM/.test(e.message)) throw new RailError('Network access needs permission. Open Settings to allow it.', 'perm', 30); throw new RailError('Unable to reach Huxley. Check your connection.', 'network'); }
  if (r.truncated) throw new RailError('The response was too large.');
  const out = r.stdout || '', cut = out.lastIndexOf('\n'), code = +out.slice(cut + 1).trim(), body = out.slice(0, cut);
  if (r.code !== 0 || !code) throw new RailError('Unable to reach Huxley. Check your connection.', 'network');
  if (code === 429) throw new RailError('Huxley rate limit reached. Retrying later.', 'rate', 120);
  if (code === 404) throw new RailError('Huxley could not find this station or service.');
  if (code !== 200) throw new RailError(`Huxley is unavailable (HTTP ${code}).`);
  try { const d = JSON.parse(body); if (d && typeof d === 'object' && !Array.isArray(d)) return d; } catch (e) {}
  throw new RailError('Huxley returned an unreadable response.');
}

async function refresh(manual) {
  const j = J(); if (!j || V.busy) return;
  if (manual && Date.now() - V.lastManual < 10000) return;
  if (manual) V.lastManual = Date.now();
  if (!S.demo && !live()) { V.err = ''; render(); return; }
  const key = ckey(), [o, d] = route(j);
  V.busy = true; render();
  try {
    const b = S.demo ? demoBoard(o, d, NAMES, V.offset, Date.now()) : await fetchBoard(get, o, d, V.offset, Date.now());
    cache.set(key, b); V.err = ''; V.backoff = 0;
    watch(b, key);
  } catch (e) {
    V.err = e.message; V.backoff = Math.min(300, Math.max(e.retry || 30, V.backoff * 2 || 30));
  }
  V.busy = false; V.nextPoll = Date.now() + (V.backoff ? V.backoff * 1000 : pollMs());
  render(); tray();
  if (V.expanded) loadDetails(false);
}
const pollMs = () => document.visibilityState === 'visible' ? 30000 : 60000;

async function loadDetails(force) {
  const b = cache.get(ckey()), row = b?.rows.find(r => r.id === V.expanded);
  if (!row || !row.lookup || S.demo || !live()) return;
  const cur = details.get(row.id);
  if (!force && cur && (Date.now() < cur.next)) return;
  details.set(row.id, {...cur, busy: true, next: Date.now() + 30000}); render();
  try { const data = await serviceDetails(get, row.lookup, route(J())[1]); details.set(row.id, {data, at: Date.now(), next: Date.now() + 30000}); }
  catch (e) { details.set(row.id, {data: cur?.data, err: e.message, at: cur?.at, next: Date.now() + Math.max(30, e.retry || 60) * 1000}); }
  render();
}

// ---- Notifications for the next train on the selected route ----
function nextTrain(b) { return b?.rows.find(r => r.eligible && !r.earlier) || null; }
function watch(b, key) {
  if (b.demo || V.offset !== 0) return;
  const n = nextTrain(b); if (!n) return;
  const prev = seen.get(n.id);
  seen.set(n.id, {status: n.status, plat: n.platform, delay: n.delay || 0, cancelled: n.cancelled});
  if (!prev || !S.notify || !desktop?.notification) return;
  const say = [];
  if (n.platform && n.platform !== prev.plat) say.push(`Platform ${n.platform}` + (prev.plat ? ` (was ${prev.plat})` : ''));
  if ((n.delay || 0) >= 5 && (n.delay || 0) - prev.delay >= 3) say.push(`now expected ${n.etd}, ${n.delay} min late`);
  if (n.status !== prev.status && /Delayed/.test(n.status)) say.push('delayed, no estimate yet');
  if (say.length) desktop.notification.show({body: `${n.scheduled} to ${n.destination}: ${say.join(', ')}.`.slice(0, 300)}).catch(() => {});
  // A cancelled "next" train drops out of eligibility, so check the previous one too.
  for (const r of b.rows) { const p = seen.get(r.id); if (p && !p.cancelled && r.cancelled && S.notify) { p.cancelled = true; desktop.notification.show({body: `${r.scheduled} to ${r.destination} is cancelled.`}).catch(() => {}); } }
}

// ---- Menu bar item ----
let trayKey = '';
function tray() {
  if (!trayOK || !desktop?.tray) return;
  const j = J(), b = cache.get(ckey()), n = V.offset === 0 ? nextTrain(b) : null;
  const stale = !b || Date.now() - b.fetchedAt > 600000;
  const title = !j ? 'Rail' : stale || !n ? '—' : n.scheduled + (n.delay > 0 ? ' +' + n.delay : '') + (n.platform ? ' · P' + n.platform : '');
  const r = route(j);
  const up = (b?.rows || []).filter(x => !x.earlier).slice(0, 5);
  const menu = [
    {label: j ? nameOf(r[0]) + ' → ' + nameOf(r[1]) : 'No journey saved', enabled: false},
    ...up.map(x => ({label: `${x.scheduled}  ${x.destination}  ·  ${x.cancelled ? 'Cancelled' : x.delay > 0 ? '+' + x.delay + ' min' : x.status}${x.platform ? '  ·  P' + x.platform : ''}`, click: () => { V.view = 'board'; V.expanded = x.id; show(); loadDetails(true); }})),
    {type: 'separator'},
    ...S.journeys.map((x, i) => ({label: x.label || nameOf(x.origin) + ' ⇄ ' + nameOf(x.dest), type: 'radio', checked: i === S.sel, click: () => pick(i)})),
    {label: j?.ret ? 'Show outbound' : 'Show return', enabled: !!j, click: () => swap()},
    {label: 'Refresh now', click: () => refresh(true)},
    {type: 'separator'},
    {label: 'Open UK Rail', click: show}
  ];
  const k = JSON.stringify([title, menu.map(m => [m.label, m.checked])]);
  if (k === trayKey) return; trayKey = k;
  desktop.tray.set({icon: drawMark(36, false), title, toolTip: j ? nameOf(r[0]) + ' to ' + nameOf(r[1]) : 'UK Rail', menu}).catch(() => { trayOK = false; });
}
function show() { desktop?.window.show().catch(() => {}); render(); }

// ---- Actions ----
function pick(i) { if (!S.journeys[i]) return; S.sel = i; V.offset = 0; V.expanded = ''; save(); V.view = 'board'; render(); tray(); if (!cache.get(ckey())) refresh(); }
function swap() { const j = J(); if (!j) return; j.ret = !j.ret; V.offset = 0; V.expanded = ''; save(); render(); tray(); refresh(); }
function shift(o) { V.offset = o; V.expanded = ''; render(); refresh(); }
function code(text) {
  const t = String(text || '').trim(), m = /\(([A-Za-z]{3})\)\s*$/.exec(t);
  if (m && NAMES[m[1].toUpperCase()]) return m[1].toUpperCase();
  if (/^[A-Za-z]{3}$/.test(t) && NAMES[t.toUpperCase()]) return t.toUpperCase();
  const hit = STATIONS.find(s => s.n.toLowerCase() === t.toLowerCase());
  return hit ? hit.c : '';
}
async function enableLive() {
  if (!desktop?.permissions) return;
  try { perms = await desktop.permissions.request(['full-access', 'menu-bar']); } catch (e) { V.err = 'Could not ask for permission: ' + e.message; }
  if (perms['full-access'] === 'denied') { V.err = 'Network access was refused. Use “Manage permissions” to allow it.'; }
  S.live = perms['full-access'] === 'granted'; if (S.live) S.demo = false;
  save(); await startTray(); render(); refresh();
}
async function startTray() {
  if (!desktop?.tray || perms['menu-bar'] !== 'granted') return;
  trayOK = true; trayKey = ''; tray();
}

// ---- Rendering ----
function ago(ms) { const m = Math.floor((now - ms) / 60000); return m < 1 ? 'just now' : m === 1 ? '1 min ago' : m + ' min ago'; }
function render() {
  now = Date.now();
  document.body.dataset.view = V.view;
  const j = J();
  $('#tabs').innerHTML = S.journeys.map((x, i) => `<button class="tab" role="tab" aria-selected="${i === S.sel && V.view === 'board'}" data-pick="${i}">${esc(x.label || x.origin + ' ⇄ ' + x.dest)}</button>`).join('');
  $('#gear').setAttribute('aria-pressed', V.view === 'settings');
  if (V.view === 'settings') return renderSettings();
  if (!j) { $('#route').textContent = 'Add a journey to begin'; $('#board').innerHTML = ''; $('#state').textContent = ''; return; }
  const [o, d] = route(j), b = cache.get(ckey());
  $('#route').innerHTML = `${esc(nameOf(o))} <span class="arr">→</span> ${esc(nameOf(d))}`;
  $('#dir-out').setAttribute('aria-pressed', !j.ret); $('#dir-ret').setAttribute('aria-pressed', !!j.ret);
  for (const [id, o2] of [['#earlier', V.offset - 60], ['#later', V.offset + 60]]) $(id).disabled = ![-120, -60, 0, 60].includes(o2);
  $('#now').disabled = V.offset === 0;
  let st = '', cls = '';
  if (!S.demo && !live()) { st = desktop?.childProcess ? 'Live departures are off. Turn them on in Settings, or preview with demo data.' : 'Live departures work in the installed Mac app. Showing nothing until then; try demo data in Settings.'; cls = 'warn'; }
  else if (S.demo) { st = 'Demo · fictional times, do not use for travel'; cls = 'warn'; }
  else if (V.err) { st = V.err + (b ? ' Showing the last board from ' + ago(b.fetchedAt) + '.' : ''); cls = 'bad'; }
  else if (b) { const age = now - b.generatedAt; st = `${b.window} UK · updated ${ago(b.generatedAt)}` + (age > 120000 ? ' · may be out of date' : '') + (b.complete ? '' : ' · some departures may be missing'); cls = age > 120000 ? 'warn' : ''; }
  else if (V.busy) st = 'Loading departures…';
  $('#state').textContent = st; $('#state').className = 'state ' + cls;
  const rows = b?.rows || [];
  $('#board').innerHTML = rows.length ? rows.map(rowHTML).join('') :
    `<p class="empty">${V.busy ? 'Loading departures…' : b ? 'No departures in this window. Check National Rail if you expect a service.' : 'Your departures will appear here.'}</p>`;
  const notes = b?.notices || [];
  $('#notes-btn').textContent = `Notices (${notes.length})`; $('#notes-btn').hidden = !notes.length;
  $('#notes').hidden = !V.notices || !notes.length;
  $('#notes').innerHTML = notes.map(n => `<p>${esc(n)}</p>`).join('');
  $('#refresh').textContent = V.busy ? 'Loading…' : 'Refresh';
  $('#nr').href = `https://www.nationalrail.co.uk/live-trains/departures/${encodeURIComponent(o)}/${encodeURIComponent(d)}`;
  const badge = V.offset === 0 && nextTrain(b)?.delay > 0 ? '+' + nextTrain(b).delay : '';
  if (desktop?.app && badge !== V.badge) { V.badge = badge; desktop.app.dock.setBadge(badge).catch(() => {}); }
}
function rowHTML(r) {
  const open = V.expanded === r.id, det = details.get(r.id), data = det?.data;
  const tl = (data || r).timeline || [];
  const late = r.delay > 0, bad = r.cancelled || r.removed;
  const status = data?.departed ? 'Departed' : r.status;
  const tone = bad ? 'bad' : late || /Delayed/.test(r.status) ? 'late' : r.status === 'On time' ? 'ok' : '';
  return `<article class="row ${open ? 'open' : ''} ${bad ? 'gone' : ''}">
  <button class="sum" data-row="${esc(r.id)}" aria-expanded="${open}">
    <span class="t"><b>${esc(r.scheduled)}</b>${r.tomorrow ? '<small>Tomorrow</small>' : ''}</span>
    <span class="mid"><span class="dest">${esc(r.destination)}</span>
      <span class="st ${tone}">${esc(status)}${late ? ` <em>+${r.delay} min</em>` : ''}</span>
      <span class="op">${r.mode !== 'train' ? esc(r.mode.toUpperCase()) + ' · ' : ''}${esc(r.operator)}</span></span>
    <span class="plat ${r.platform ? '' : 'tba'}"><small>Plat</small>${esc(r.platform || 'TBA')}</span>
  </button>
  ${open ? `<div class="detail">
    ${(data || r).notices.map(n => `<p class="notice">${esc(n)}</p>`).join('')}
    <p class="prog"><b>${esc(det?.err && !data ? 'Calling points from the board' : (data || r).progress)}</b>${data?.progressCount ? ' · ' + esc(data.progressCount) : ''}</p>
    ${det?.err ? `<p class="small bad">${esc(det.err)}</p>` : ''}
    ${det?.busy && !data ? '<p class="small">Loading journey progress…</p>' : ''}
    <ol class="tl">${tl.map(p => p.heading ? `<li class="h">${esc(p.name)}</li>` :
      `<li class="${p.reported ? 'done' : ''} ${p.lastReported ? 'last' : ''} ${p.cancelled ? 'x' : ''} ${p.boarding || p.destination ? 'key' : ''}">
        <span class="s">${esc(p.st)}</span><span class="n">${esc(p.name)}${p.boarding ? ' <i>board here</i>' : p.destination ? ' <i>your stop</i>' : ''}</span>
        <span class="tm">${esc(p.timing)}${p.lastReported ? ' · last report' : p.nextStop ? ' · next stop' : ''}</span></li>`).join('')}</ol>
    <p class="small">${data ? 'Progress updated ' + ago(data.generatedAt) + ' · station reports, not GPS position' : r.lookup && live() && !S.demo ? '' : 'Live progress is not available for this departure.'}</p>
  </div>` : ''}
</article>`;
}
function renderSettings() {
  const e = S.journeys.find(x => x.id === V.editId);
  $('#jlist').innerHTML = S.journeys.length ? S.journeys.map((x, i) => `<li><span><b>${esc(x.label || 'Journey ' + (i + 1))}</b><br>${esc(nameOf(x.origin))} ⇄ ${esc(nameOf(x.dest))}</span>
    <button data-mv="${i},-1" ${i ? '' : 'disabled'} aria-label="Move up">↑</button><button data-mv="${i},1" ${i < S.journeys.length - 1 ? '' : 'disabled'} aria-label="Move down">↓</button>
    <button data-edit="${esc(x.id)}">Edit</button><button data-del="${esc(x.id)}" aria-label="Delete">Delete</button></li>`).join('') : '<li class="small">No journeys yet. Add your usual commute below.</li>';
  $('#form-title').textContent = e ? 'Edit journey' : S.journeys.length >= 3 ? 'Three journeys saved' : 'New journey';
  $('#save').disabled = !e && S.journeys.length >= 3;
  const lv = live();
  $('#live-btn').textContent = lv ? 'Live departures are on' : 'Enable live departures';
  $('#live-btn').disabled = lv || !desktop?.permissions;
  $('#live-note').textContent = !desktop?.childProcess ? 'Live departures need the installed Mac app, which fetches data with your Mac’s own network connection. Use “Install as Mac app” above.' : perms['full-access'] === 'denied' ? 'Network access was refused for this app.' : lv ? 'Fetching from hux.azurewebsites.net through your Mac.' : 'The app will ask once to run commands, which it uses only to call curl for departure data.';
  $('#manage').hidden = !desktop?.permissions;
  $('#demo-btn').textContent = S.demo ? 'Turn off demo data' : 'Preview with demo data';
  $('#notify').checked = !!S.notify; $('#notify').disabled = !desktop?.notification;
  $('#notify-note').textContent = desktop?.notification ? 'Get a notification when the next train’s platform is announced, it runs 5+ minutes late, or a train on the board is cancelled.' : 'Notifications work in the installed Mac app.';
}

// ---- Events ----
document.addEventListener('click', ev => {
  const t = ev.target.closest('button'); if (!t) return;
  const ds = t.dataset;
  if (ds.pick) pick(+ds.pick);
  else if (ds.row) { V.expanded = V.expanded === ds.row ? '' : ds.row; render(); if (V.expanded) loadDetails(true); }
  else if (ds.mv) { const [i, k] = ds.mv.split(',').map(Number), a = S.journeys, cur = J(); [a[i], a[i + k]] = [a[i + k], a[i]]; S.sel = a.indexOf(cur); save(); render(); }
  else if (ds.edit) { const x = S.journeys.find(y => y.id === ds.edit); V.editId = x.id; $('#f-label').value = x.label; $('#f-from').value = `${nameOf(x.origin)} (${x.origin})`; $('#f-to').value = `${nameOf(x.dest)} (${x.dest})`; render(); $('#f-from').focus(); }
  else if (ds.del) { const i = S.journeys.findIndex(y => y.id === ds.del); const cur = J(); S.journeys.splice(i, 1); S.sel = Math.max(0, S.journeys.indexOf(cur)); if (V.editId === ds.del) clearForm(); save(); render(); tray(); }
  else switch (t.id) {
    case 'gear': V.view = V.view === 'settings' ? 'board' : 'settings'; render(); if (V.view === 'board') refresh(); break;
    case 'done': V.view = 'board'; render(); refresh(); break;
    case 'dir-out': if (J()?.ret) swap(); break;
    case 'dir-ret': if (J() && !J().ret) swap(); break;
    case 'earlier': shift(V.offset - 60); break;
    case 'later': shift(V.offset + 60); break;
    case 'now': shift(0); break;
    case 'refresh': refresh(true); break;
    case 'notes-btn': V.notices = !V.notices; render(); break;
    case 'clear': clearForm(); break;
    case 'live-btn': enableLive(); break;
    case 'manage': desktop.permissions.manage().then(async () => { perms = await desktop.permissions.state(); S.live = live(); save(); await startTray(); render(); }).catch(() => {}); break;
    case 'demo-btn': S.demo = !S.demo; cache.clear(); details.clear(); save(); render(); refresh(); break;
    case 'install-btn': installClick(); break;
  }
});
function clearForm() { V.editId = ''; for (const id of ['#f-label', '#f-from', '#f-to']) $(id).value = ''; $('#f-msg').textContent = ''; render(); }
$('#jform').addEventListener('submit', ev => {
  ev.preventDefault();
  const o = code($('#f-from').value), d = code($('#f-to').value), label = $('#f-label').value.trim().slice(0, 40);
  const msg = !o ? 'Choose the “From” station from the list.' : !d ? 'Choose the “To” station from the list.' : o === d ? 'Choose two different stations.' : '';
  $('#f-msg').textContent = msg; if (msg) return;
  const e = S.journeys.find(x => x.id === V.editId);
  if (e) Object.assign(e, {label, origin: o, dest: d, ret: false});
  else if (S.journeys.length < 3) { S.journeys.push({id: 'j' + Date.now().toString(36), label, origin: o, dest: d, ret: false}); S.sel = S.journeys.length - 1; }
  cache.clear(); save(); clearForm(); V.view = 'board'; V.offset = 0; render(); tray(); refresh();
});
$('#notify').addEventListener('change', async ev => {
  S.notify = ev.target.checked; save();
  if (S.notify && desktop?.permissions) {
    const st = await desktop.permissions.request(['notifications']).catch(() => ({}));
    if (st.notifications !== 'granted') { S.notify = false; ev.target.checked = false; $('#notify-note').textContent = 'Notifications were not allowed. Use “Manage permissions” to change that.'; save(); }
  }
});
document.addEventListener('keydown', ev => {
  if (ev.target.closest('input') || ev.metaKey || ev.ctrlKey || ev.altKey || V.view !== 'board') return;
  if (/^[1-3]$/.test(ev.key)) pick(+ev.key - 1);
  else if (ev.key === 'r') refresh(true);
  else if (ev.key === 'd') swap();
  else if (ev.key === '[' && !$('#earlier').disabled) shift(V.offset - 60);
  else if (ev.key === ']' && !$('#later').disabled) shift(V.offset + 60);
});
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && Date.now() > V.nextPoll - 15000) refresh(); });
setInterval(() => {
  if (!V.busy && Date.now() >= V.nextPoll) refresh(); else if (V.view === 'board') render();
  if (V.expanded && document.visibilityState === 'visible') loadDetails(false);
  tray();
}, 5000);

// ---- Icons: British Rail double arrow ----
const ARROW = 'M 47 0 H 105 L 179 38 H 250 V 64 H 179 L 123 94 H 250 V 120 H 132 L 204 158 H 146 L 73 120 H 0 V 94 H 72 L 129 64 H 0 V 38 H 119 Z';
function drawMark(size, tile) {
  const c = document.createElement('canvas'); c.width = c.height = size; const x = c.getContext('2d');
  if (tile) {
    const m = size * 0.1, r = size * 0.18, w = size - 2 * m;
    x.fillStyle = '#c8241c'; x.beginPath(); x.roundRect(m, m, w, w, r); x.fill();
    x.fillStyle = '#fff'; x.translate(size * 0.22, size * 0.5 - size * 0.56 * 158 / 250 / 2); x.scale(size * 0.56 / 250, size * 0.56 / 250);
  } else { x.fillStyle = '#000'; x.translate(0, size / 2 - size * 158 / 250 / 2); x.scale(size / 250, size / 250); }
  x.fill(new Path2D(ARROW));
  return c.toDataURL('image/png');
}

// ---- Startup ----
async function installClick() {
  const st = await desktop?.install?.state().catch(() => 'unavailable');
  const r = st === 'installed' && desktop.install.open ? await desktop.install.open() : await desktop?.install?.request();
  $('#install-note').textContent = r === 'installed' ? 'Installing… open UK Rail from your Applications or Dock when it’s ready.' : r === 'cancelled' ? '' : 'Install is available from the Claude desktop app.';
}
async function boot() {
  render();
  desktop = await claude.use('desktop').catch(() => null);
  if (!desktop?.fs) {
    const st = await desktop?.install?.state().catch(() => 'unavailable');
    $('#install').hidden = false;
    $('#install-btn').hidden = !(st === 'available' || st === 'installed');
    $('#install-btn').textContent = st === 'installed' ? 'Open the Mac app' : 'Install as Mac app';
    if (!$('#install-btn').hidden) $('#install-note').textContent = st === 'installed' ? 'UK Rail is installed on this Mac.' : 'Adds UK Rail to your Mac with a menu bar item showing your next train.';
    desktop = null; render(); if (S.demo) refresh(); return;
  }
  desktop.app.dock.setIcon(drawMark(512, true)).catch(() => {});
  desktop.window.setOptions({titleBarStyle: 'hiddenInset', dragHeight: 52, width: 460, height: 760, minWidth: 360, minHeight: 480}).catch(() => {});
  desktop.Menu.setApplicationMenu([{role: 'editMenu'}, {label: 'View', submenu: [
    {label: 'Refresh', accelerator: 'CmdOrCtrl+R', click: () => refresh(true)},
    {label: 'Swap direction', accelerator: 'CmdOrCtrl+D', click: () => swap()},
    {type: 'separator'},
    {label: 'Earlier', accelerator: 'CmdOrCtrl+[', click: () => !$('#earlier').disabled && shift(V.offset - 60)},
    {label: 'Now', accelerator: 'CmdOrCtrl+0', click: () => shift(0)},
    {label: 'Later', accelerator: 'CmdOrCtrl+]', click: () => !$('#later').disabled && shift(V.offset + 60)},
    {type: 'separator'},
    ...[1, 2, 3].map(n => ({label: 'Journey ' + n, accelerator: 'CmdOrCtrl+' + n, click: () => pick(n - 1)})),
    {label: 'Journeys and settings…', accelerator: 'CmdOrCtrl+E', click: () => { V.view = 'settings'; render(); }}
  ]}]).catch(() => {});
  perms = await desktop.permissions.state().catch(() => ({}));
  if (perms['full-access'] === 'granted') {
    try { const saved = JSON.parse(await desktop.fs.readFile(FILE, 'utf8')); if (saved && Array.isArray(saved.journeys) && !S.journeys.length) { Object.assign(S, saved); V.view = S.journeys.length ? 'board' : 'settings'; } } catch (e) {}
  }
  await startTray();
  render(); refresh();
}
boot();
}
