// ---- Rail core: a port of rail.py (Huxley / Darwin adapter). No DOM. ----
const API = 'https://hux.azurewebsites.net';
const LIMIT = 150;
const HHMM = /^([01]\d|2[0-3]):([0-5]\d)$/;
const ukFmt = new Intl.DateTimeFormat('en-GB', {timeZone: 'Europe/London', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'});
function ukParts(ms) {
  const o = {}; for (const p of ukFmt.formatToParts(new Date(ms))) o[p.type] = +p.value;
  return o;
}
function ukOffset(ms) { const p = ukParts(ms); return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - Math.floor(ms / 1000) * 1000; }
function ukClock(ms) { const p = ukParts(ms); return String(p.hour).padStart(2, '0') + ':' + String(p.minute).padStart(2, '0'); }
function ukDay(ms) { const p = ukParts(ms); return p.year * 10000 + p.month * 100 + p.day; }
function plain(v) {
  if (v == null) return '';
  let s = String(v).replace(/<(br|p|div|li)\b[^>]*>/gi, ' ').replace(/<[^>]*>/g, '');
  s = s.replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;|&#x27;/g, "'");
  return s.split(/\s+/).filter(Boolean).join(' ').slice(0, 4000);
}
function epoch(v) { if (typeof v !== 'string' || !/[zZ]|[+-]\d\d:?\d\d$/.test(v)) return null; const t = Date.parse(v.replace(/(\.\d{3})\d+/, '$1')); return isNaN(t) ? null : t; }
function actualTime(v, sched) { v = plain(v); if (v.toLowerCase() === 'on time') v = plain(sched); return HHMM.test(v) ? v : ''; }
// Resolve a UK wall-clock HH:mm to the instant nearest the anchor (ms).
function railTime(v, anchor) {
  const m = HHMM.exec(String(v || '')); if (!m) return null;
  const h = +m[1], mi = +m[2], b = ukParts(anchor);
  let best = null;
  for (const dd of [-1, 0, 1]) {
    const naive = Date.UTC(b.year, b.month - 1, b.day + dd, h, mi);
    let t = naive - ukOffset(naive); t = naive - ukOffset(t);
    if (best === null || Math.abs(t - anchor) < Math.abs(best - anchor)) best = t;
  }
  return best;
}
function lc(v) { return String(v || '').toLowerCase(); }
function normalise(raw, dest, anchor, mode = 'train', platforms = true) {
  const std = railTime(raw.std, anchor);
  const etd = String(raw.etd || '');
  let expected = railTime(etd, std || anchor);
  const cancelled = raw.isCancelled === true || lc(etd) === 'cancelled';
  let removed = raw.filterLocationCancelled === true;
  const calls = [], groups = raw.subsequentCallingPoints;
  for (const g of groups || []) for (const p of (g && g.callingPoint) || []) calls.push({name: plain(p.locationName), crs: p.crs || '', st: p.st || '', et: p.et || p.at || '', cancelled: p.isCancelled === true});
  const tc = calls.filter(p => p.crs === dest);
  if (groups != null && (!tc.length || tc.every(p => p.cancelled))) removed = true;
  let delay = null, status;
  if (cancelled) status = 'Cancelled';
  else if (removed) status = 'No longer calls at ' + dest;
  else if (lc(etd) === 'on time') { status = 'On time'; expected = std; }
  else if (expected != null) { delay = std == null ? null : Math.round((expected - std) / 60000); status = 'Expected ' + etd; }
  else if (lc(etd) === 'delayed') status = 'Delayed, time unknown';
  else status = etd ? plain(etd) : 'No live estimate';
  const departed = !!actualTime(raw.atd, raw.std) || ['departed', 'cancelled'].includes(lc(etd));
  const dests = raw.destination || [];
  const notices = [plain(raw.cancelReason || raw.delayReason)];
  for (const a of raw.adhocAlerts || []) notices.push(plain(a));
  if (dests.length > 1 || (groups || []).length > 1) notices.push('This service divides. Check which portion calls at your destination before boarding.');
  for (const d of dests) if (d.via) notices.push(plain(d.via));
  if (raw.futureCancellation) notices.push('A later cancellation is reported. Check calling points.');
  const ident = raw.serviceID || raw.rsid || (String(raw.std) + plain(raw.operator) + JSON.stringify(dests));
  return {id: ident + ':' + (std ? ukDay(std) : 'x'), scheduled: raw.std || '—', std, expected, etd, delay, status, cancelled, removed,
    eligible: !(cancelled || removed || departed) && mode === 'train', departed,
    destination: dests.map(d => plain(d.locationName)).join(' / ') || dest,
    platform: platforms ? plain(raw.platform) : '', operator: plain(raw.operator), mode, calls,
    notices: notices.filter(Boolean), tomorrow: std != null && ukDay(std) > ukDay(anchor)};
}
function callingPoint(raw, boarding = false, destination = false) {
  const st = plain(raw.st), at = plain(raw.at), et = plain(raw.et);
  const act = actualTime(at, st), cancelled = raw.isCancelled === true;
  let timing;
  if (cancelled) timing = 'Cancelled';
  else if (act) timing = 'Actual ' + act;
  else if (lc(et) === 'on time') timing = 'Expected ' + st + ' · on time';
  else if (HHMM.test(et)) timing = 'Expected ' + et;
  else timing = et || 'No timing report';
  return {name: plain(raw.locationName), crs: raw.crs || '', st, et, actual: act, reported: !!act && !cancelled, cancelled, timing, boarding, destination, lastReported: false, nextStop: false, heading: false};
}
class RailError extends Error { constructor(msg, kind = 'provider', retry = 30) { super(msg); this.kind = kind; this.retry = retry; } }
function serviceLookupId(raw) {
  if (raw.serviceIdUrlSafe) return raw.serviceIdUrlSafe;
  if (!raw.serviceID) return '';
  try { return btoa(String(raw.serviceID)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); } catch (e) { return ''; }
}
// get(path, params) -> Promise<object> ; supplied by the host (curl / fetch / demo)
async function fetchBoard(get, origin, dest, offset, now) {
  if (![origin, dest].every(x => /^[A-Z]{3}$/.test(x)) || origin === dest) throw new RailError('Choose two different stations.', 'config');
  if (![-120, -60, 0, 60].includes(offset)) throw new RailError('Only two hours back and one hour ahead are available.', 'config');
  const data = await get(`/departures/${origin}/to/${dest}/${LIMIT}`, {expand: 'true', timeOffset: offset, timeWindow: 120});
  if (data.crs !== origin || data.filtercrs !== dest) throw new RailError('Huxley returned a board for a different route.');
  if (data.areServicesAvailable === false) throw new RailError('National Rail departure data is temporarily unavailable.');
  const gen = epoch(data.generatedAt);
  if (gen == null) throw new RailError('Huxley returned a board without a valid update time.');
  const start = now + offset * 60000, end = start + 120 * 60000;
  const rows = new Map(), notices = [];
  let complete = true;
  for (const n of data.nrccMessages || []) notices.push(plain(n && typeof n === 'object' ? n.value : n));
  for (const [field, mode] of [['trainServices', 'train'], ['busServices', 'bus'], ['ferryServices', 'ferry']]) {
    const list = data[field] || [];
    if (list.length >= LIMIT) { complete = false; notices.push('The result limit was reached; some services may be missing.'); }
    for (const raw of list) {
      const row = normalise(raw, dest, gen + offset * 60000, mode, data.platformAvailable === true);
      const ts = row.std;
      if (ts == null) { complete = false; continue; }
      if (ts >= end) continue;
      if (start >= now && ts < now && !(row.eligible && (row.expected == null || row.expected >= now))) continue;
      if (start !== now && ts < start) continue;
      row.earlier = ts < now && start < now;
      if (row.earlier && row.status === 'On time') row.status = 'Scheduled earlier';
      const id = serviceLookupId(raw);
      row.lookup = id ? {id, crs: origin, dep: raw.std} : null;
      const tl = [callingPoint({locationName: data.locationName, crs: origin, st: raw.std, et: raw.etd, at: raw.atd, isCancelled: raw.isCancelled}, true)];
      const groups = raw.subsequentCallingPoints || [];
      groups.forEach((g, i) => {
        if (groups.length > 1) tl.push({heading: true, name: 'Onward portion ' + (i + 1)});
        for (const p of (g && g.callingPoint) || []) tl.push(callingPoint(p, false, p.crs === dest));
      });
      row.timeline = tl; row.progress = 'Calling points from the board · live progress not loaded yet';
      rows.set(row.id, row);
    }
  }
  if (start > now) { complete = false; notices.push('Later window: National Rail may not have published every departure this far ahead yet.'); }
  return {ok: true, rows: [...rows.values()].sort((a, b) => a.std - b.std), generatedAt: gen, fetchedAt: now, complete,
    notices: [...new Set(notices.filter(Boolean))], origin: plain(data.locationName), destName: plain(data.filterLocationName),
    window: ukClock(start) + '–' + ukClock(end), demo: false};
}
async function serviceDetails(get, lookup, dest) {
  if (!lookup || !/^[A-Za-z0-9_-]{1,200}$/.test(String(lookup.id || ''))) throw new RailError('Invalid service identifier.', 'config');
  let raw;
  try { raw = await get('/service/' + lookup.id); }
  catch (e) { if (e.kind === 'provider' && /HTTP 5/.test(e.message)) throw new RailError('Full journey progress is unavailable for this train right now. Showing the calling points from the board.', 'details', 60); throw e; }
  if (raw.crs !== lookup.crs || raw.std !== lookup.dep) throw new RailError('These service details no longer match this departure. Refresh the board.');
  const gen = epoch(raw.generatedAt);
  if (gen == null) throw new RailError('Service details have no valid update time.');
  const row = normalise(raw, dest, gen);
  const prev = raw.previousCallingPoints || [], next = raw.subsequentCallingPoints || [];
  const split = prev.length > 1 || next.length > 1, tl = [];
  const add = (groups, prefix) => groups.forEach((g, i) => {
    const pts = (g && g.callingPoint) || [];
    if (groups.length > 1) tl.push({heading: true, name: prefix + ' portion ' + (i + 1) + ' · ' + (pts.length ? plain(pts[pts.length - 1].locationName) : 'Unknown')});
    for (const p of pts) tl.push(callingPoint(p, false, p.crs === dest));
  });
  add(prev, 'Incoming');
  if (split) tl.push({heading: true, name: 'Your boarding station'});
  const dep = actualTime(raw.atd, raw.std), arr = actualTime(raw.ata, raw.sta || raw.std);
  const b = callingPoint({locationName: raw.locationName, crs: raw.crs, st: raw.std, et: raw.etd, at: dep || arr, isCancelled: raw.isCancelled}, true);
  if (b.reported) b.timing = (dep ? 'Departed ' : 'Arrived ') + b.actual;
  tl.push(b);
  add(next, 'Onward');
  const pts = tl.filter(p => !p.heading), rep = pts.map((p, i) => p.reported ? i : -1).filter(i => i >= 0);
  let progress;
  if (split) progress = 'Several train portions · timing reports shown for each stop';
  else if (rep.length) {
    const last = rep[rep.length - 1]; pts[last].lastReported = true;
    progress = 'Last reported at ' + pts[last].name + ', ' + pts[last].actual;
    const nx = pts.slice(last + 1).find(p => !p.cancelled); if (nx) nx.nextStop = true;
  } else progress = 'No confirmed station report yet';
  if (raw.overdueMessage) row.notices.push(plain(raw.overdueMessage));
  return Object.assign(row, {timeline: tl, progress, progressCount: split ? '' : rep.length + ' of ' + pts.length + ' stops reported', generatedAt: gen, departed: !!dep});
}
function demoBoard(origin, dest, names, offset, now) {
  const base = now + offset * 60000, rows = [];
  for (let i = 0, m = 6; m < 120; i++, m += 17) {
    const ts = base + m * 60000, std = ukClock(ts);
    const raw = {std, etd: 'On time', serviceID: 'demo' + i, operator: 'Example Rail', destination: [{locationName: names[dest] || dest}], platform: String(2 + i % 4),
      subsequentCallingPoints: [{callingPoint: [{crs: 'XMP', locationName: 'Example Junction', st: ukClock(ts + 900000), et: 'On time'}, {crs: dest, locationName: names[dest] || dest, st: ukClock(ts + 2400000), et: 'On time'}]}]};
    if (i === 0) Object.assign(raw, {etd: ukClock(ts + 480000), delayReason: 'Example: a late-running inbound service.'});
    if (i === 1) Object.assign(raw, {isCancelled: true, etd: 'Cancelled', cancelReason: 'Example cancellation.'});
    if (i === 3) Object.assign(raw, {etd: 'Delayed', platform: ''});
    const row = normalise(raw, dest, now);
    row.timeline = [callingPoint({locationName: names[origin] || origin, crs: origin, st: std, et: raw.etd}, true), ...raw.subsequentCallingPoints[0].callingPoint.map(p => callingPoint(p, false, p.crs === dest))];
    row.progress = 'Demo calling points'; row.lookup = null;
    rows.push(row);
  }
  return {ok: true, rows, generatedAt: now, fetchedAt: now, complete: true, demo: true, notices: ['Fictional sample departures. Do not use these times for travel.'], window: ukClock(base) + '–' + ukClock(base + 7200000)};
}
