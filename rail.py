#!/usr/bin/python3 -I
"""No-registration Huxley / Darwin adapter. JSON requests over stdin/stdout."""
from __future__ import annotations
import base64
import concurrent.futures
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

UK = ZoneInfo('Europe/London')
HERE = Path(__file__).resolve().parent
API_BASE = 'https://hux.azurewebsites.net'
BOARD_LIMIT = 150

class RailError(Exception):
    def __init__(self, message, kind='provider', retry=30):
        super().__init__(message)
        self.kind, self.retry = kind, retry

class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []
    def handle_data(self, data): self.parts.append(data)
    def handle_starttag(self, tag, attrs):
        if tag in ('br', 'p', 'div', 'li'): self.parts.append(' ')

def plain(value):
    p = PlainText(); p.feed(str(value or ''))
    return ' '.join(unescape(''.join(p.parts)).split())[:4000]

def epoch(value):
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return d.timestamp() if d.tzinfo else None
    except (ValueError, TypeError, AttributeError): return None

def actual_time(value, scheduled):
    """Only a clock time or an on-time report confirms an actual event."""
    value = plain(value)
    if value.lower() == 'on time':
        value = plain(scheduled)
    return value if re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value) else ''

def rail_time(value, anchor):
    """Resolve HH:mm near a dated query; flag repeated/nonexistent local times."""
    if not re.fullmatch(r'\d{2}:\d{2}', str(value)): return None, False
    h, m = map(int, value.split(':'))
    if h > 23 or m > 59: return None, False
    base = datetime.fromtimestamp(anchor, UK)
    # Choose the service date by wall-clock proximity before resolving DST.
    dates = [(base + timedelta(days=day)).date() for day in (-1, 0, 1)]
    date = min(dates, key=lambda date: abs((datetime(date.year, date.month, date.day, h, m)-base.replace(tzinfo=None)).total_seconds()))
    candidates = set()
    for fold in (0, 1):
        d = datetime(date.year, date.month, date.day, h, m, tzinfo=UK, fold=fold)
        ts = d.timestamp()
        back = datetime.fromtimestamp(ts, UK)
        if back.date() == date and back.hour == h and back.minute == m:
            candidates.add(ts)
    if not candidates: return None, True
    best = min(candidates, key=lambda v: abs(v-anchor))
    date = datetime.fromtimestamp(best, UK).date()
    ambiguous = sum(datetime.fromtimestamp(v, UK).date() == date for v in candidates) > 1
    return best, ambiguous

def normalise(raw, destination, anchor, mode='train', platforms=True):
    std, ambiguous = rail_time(raw.get('std'), anchor)
    etd = str(raw.get('etd') or '')
    expected, expected_ambiguous = rail_time(etd, std or anchor)
    cancelled = raw.get('isCancelled') is True or etd.lower() == 'cancelled'
    removed = raw.get('filterLocationCancelled') is True
    calls = []
    groups = raw.get('subsequentCallingPoints')
    for group in groups or []:
        for p in group.get('callingPoint', []) or []:
            calls.append({'name': plain(p.get('locationName')), 'crs': p.get('crs', ''),
                          'scheduled': p.get('st', ''), 'expected': p.get('et') or p.get('at') or '',
                          'cancelled': p.get('isCancelled') is True})
    target_calls = [p for p in calls if p['crs'] == destination]
    if groups is not None and (not target_calls or all(p['cancelled'] for p in target_calls)):
        removed = True
    delay = None
    if cancelled: status = 'Cancelled'
    elif removed: status = 'No longer calls at ' + destination
    elif etd.lower() == 'on time':
        status = 'On time'; expected = std
    elif expected is not None:
        delay = None if ambiguous or expected_ambiguous or std is None else round((expected-std)/60)
        status = 'Expected ' + etd + (f' · +{delay} min' if delay and delay > 0 else '')
    elif etd.lower() == 'delayed': status = 'Delayed — time unknown'
    else: status = 'No live estimate' if not etd else plain(etd)
    departed = bool(actual_time(raw.get('atd'), raw.get('std'))) or etd.lower() in ('departed', 'cancelled')
    destinations = raw.get('destination') or []
    notices = [plain(raw.get('cancelReason') or raw.get('delayReason'))]
    notices.extend(plain(x) for x in raw.get('adhocAlerts') or [])
    if len(destinations) > 1 or len(groups or []) > 1:
        notices.append('This service divides. Check which portion calls at your destination before boarding.')
    for d in destinations:
        if d.get('via'): notices.append(plain(d['via']))
    if raw.get('futureCancellation'): notices.append('A later cancellation is reported. Check calling points.')
    if ambiguous or expected_ambiguous: notices.append('Clock-change ambiguity: confirm the departure time with National Rail.')
    identity = raw.get('serviceID') or raw.get('rsid')
    key = str(identity or (str(raw.get('std')) + plain(raw.get('operator')) + str(destinations)))
    key += ':' + (datetime.fromtimestamp(std, UK).date().isoformat() if std else 'unknown')
    return {'id': key, 'serviceId': raw.get('serviceID', ''), 'scheduled': raw.get('std') or '—',
            'scheduledEpoch': std, 'expectedEpoch': expected, 'expected': etd, 'delay': delay,
            'status': status, 'cancelled': cancelled, 'removed': removed,
            'eligible': not (cancelled or removed or departed) and mode == 'train',
            'uncertain': ambiguous or expected_ambiguous or expected is None,
            'destination': ' / '.join(plain(d.get('locationName')) for d in destinations) or destination,
            'platform': plain(raw.get('platform')) if platforms else '',
            'operator': plain(raw.get('operator')), 'mode': mode, 'calls': calls,
            'notices': [n for n in notices if n], 'tomorrow': std is not None and datetime.fromtimestamp(std, UK).date() > datetime.fromtimestamp(anchor, UK).date()}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RailError('Huxley redirected the request. Try again later.', 'provider')

class Client:
    def get(self, path, **params):
        if not path.startswith('/') or '?' in path or '#' in path:
            raise RailError('Invalid API request.', 'config')
        url = API_BASE + path
        if params: url += '?' + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': 'OmarchyRail/0.3'})
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=7) as response:
                raw = response.read(4_000_001)
                if len(raw) > 4_000_000: raise RailError('Provider response exceeds the size limit.')
                data = json.loads(raw)
                if not isinstance(data, dict): raise ValueError()
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                retry = exc.headers.get('Retry-After', '60')
                try: retry = int(retry)
                except ValueError:
                    try: retry = round(parsedate_to_datetime(retry).timestamp()-time.time())
                    except (ValueError, TypeError): retry = 60
                raise RailError('Huxley rate limit reached. Retrying later.', 'rate', max(30, min(retry, 86400))) from None
            if exc.code == 404: raise RailError('Huxley could not find this station or service.', 'provider') from None
            raise RailError(f'Huxley is unavailable (HTTP {exc.code}).', 'provider') from None
        except (urllib.error.URLError, TimeoutError, OSError): raise RailError('Unable to reach Huxley. Check your connection.', 'network') from None
        except (ValueError, UnicodeError): raise RailError('Huxley returned an unreadable response.', 'provider') from None

def calling_point(raw, boarding=False, destination=False):
    scheduled = plain(raw.get('st'))
    actual = plain(raw.get('at'))
    expected = plain(raw.get('et'))
    actual_report = actual_time(actual, scheduled)
    reported = bool(actual_report)
    cancelled = raw.get('isCancelled') is True
    if cancelled:
        timing = 'Cancelled'
    elif reported:
        timing = 'Actual ' + actual_report
    elif expected.lower() == 'on time':
        timing = 'Expected ' + scheduled + ' · On time'
    elif re.fullmatch(r'\d{2}:\d{2}', expected):
        timing = 'Expected ' + expected
    elif expected:
        timing = expected
    else:
        timing = 'No timing report'
    return {'name': plain(raw.get('locationName')), 'crs': raw.get('crs', ''),
            'scheduled': scheduled, 'expected': expected, 'actual': actual_report,
            'reported': reported and not cancelled, 'cancelled': cancelled,
            'timing': timing, 'boarding': boarding, 'destination': destination,
            'lastReported': False, 'nextStop': False, 'heading': False}


def service_details(lookup, destination, client=None):
    if not isinstance(lookup, dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', str(lookup.get('id', ''))):
        raise RailError('Invalid service identifier.', 'config')
    try:
        raw = (client or Client()).get('/service/' + lookup['id'])
    except RailError as error:
        if error.kind == 'provider' and 'HTTP 5' in str(error):
            raise RailError('Full journey progress is unavailable for this train. Showing available calling points; retrying shortly.', 'details', 60) from None
        raise
    if raw.get('crs') != lookup.get('crs') or raw.get('std') != lookup.get('dep'):
        raise RailError('The service details no longer match this departure. Refresh the board.')
    generated = epoch(raw.get('generatedAt'))
    if generated is None:
        raise RailError('Service details have no valid update time.')
    row = normalise(raw, destination, generated)
    previous = raw.get('previousCallingPoints') or []
    subsequent = raw.get('subsequentCallingPoints') or []
    split = len(previous) > 1 or len(subsequent) > 1
    timeline = []
    def append_groups(groups, prefix):
        for i, group in enumerate(groups):
            points = group.get('callingPoint') or []
            if len(groups) > 1:
                last = plain(points[-1].get('locationName')) if points else 'Unknown'
                timeline.append({'heading': True, 'name': prefix + ' portion ' + str(i+1) + ' · ' + last})
            for point in points:
                entry = calling_point(point, destination=point.get('crs') == destination)
                timeline.append(entry)
    append_groups(previous, 'Incoming')
    if split:
        timeline.append({'heading': True, 'name': 'Your boarding station'})
    departure = actual_time(raw.get('atd'), raw.get('std'))
    arrival = actual_time(raw.get('ata'), raw.get('sta') or raw.get('std'))
    boarding = calling_point({'locationName':raw.get('locationName'), 'crs':raw['crs'],
        'st':raw.get('std'), 'et':raw.get('etd'), 'at':departure or arrival,
        'isCancelled':raw.get('isCancelled')}, boarding=True)
    boarding['timing'] = ('Departed ' + boarding['actual']) if departure and boarding['reported'] else ('Arrived ' + boarding['actual']) if arrival and boarding['reported'] else boarding['timing']
    timeline.append(boarding)
    append_groups(subsequent, 'Onward')
    points = [p for p in timeline if not p['heading']]
    reported = [i for i,p in enumerate(points) if p['reported']]
    if split:
        progress = 'Multiple train portions · timing reports shown for each stop'
    elif reported:
        last = reported[-1]
        points[last]['lastReported'] = True
        progress = 'Last reported: ' + points[last]['name'] + ' · ' + points[last]['actual']
        for point in points[last+1:]:
            if not point['cancelled']:
                point['nextStop'] = True
                break
    else:
        progress = 'No confirmed station report yet'
    row.update(timeline=timeline, progress=progress,
               progressCount='' if split else str(len(reported)) + ' of ' + str(len(points)) + ' stops reported',
               generatedAt=generated, departed=bool(departure),
               notices=row['notices'] + ([plain(raw['overdueMessage'])] if raw.get('overdueMessage') else []))
    return {'ok':True, 'details':row, 'generatedAt':generated}


def fetch_board(origin, destination, horizon, client=None, now=None, offset=0):
    if not all(re.fullmatch('[A-Z]{3}', x) for x in (origin, destination)) or origin == destination:
        raise RailError('Choose two different stations.', 'config')
    if horizon not in (120, 180):
        raise RailError('Choose a two- or three-hour window.', 'config')
    now = time.time() if now is None else now
    client = client or Client()
    if offset not in (-120, -60, 0, 60):
        raise RailError('This feed supports browsing two hours back and one hour ahead.', 'config')
    start = now + offset * 60
    end = start + horizon * 60
    offsets = [offset] if horizon == 120 else [offset, min(119, offset + 60)]
    replies, errors = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        tasks = {pool.submit(client.get, f'/departures/{origin}/to/{destination}/{BOARD_LIMIT}',
                             expand='true', timeOffset=offset, timeWindow=120): offset for offset in offsets}
        for future in concurrent.futures.as_completed(tasks):
            offset = tasks[future]
            try:
                data = future.result()
                if data.get('crs') != origin or data.get('filtercrs') != destination:
                    raise RailError('Huxley returned a board for a different route.')
                if data.get('areServicesAvailable') is False:
                    raise RailError('National Rail departure data is temporarily unavailable.')
                if data.get('trainServices') is not None and not isinstance(data['trainServices'], list):
                    raise RailError('Huxley returned an invalid departure board.')
                if epoch(data.get('generatedAt')) is None:
                    raise RailError('Huxley returned a board without a valid update time.')
                replies.append((offset, data))
            except RailError as error:
                errors.append({'offset': offset, 'message': str(error), 'kind': error.kind, 'retry': error.retry})
    if not replies:
        error = errors[0]
        raise RailError(error['message'], error['kind'], max(e['retry'] for e in errors))
    rows, notices = {}, []
    complete = len(replies) == len(offsets)
    for offset, data in sorted(replies):
        for notice in data.get('nrccMessages') or []:
            notices.append(plain(notice.get('value', '') if isinstance(notice, dict) else notice))
        for field, mode in [('trainServices', 'train'), ('busServices', 'bus'), ('ferryServices', 'ferry')]:
            services = data.get(field) or []
            if len(services) >= BOARD_LIMIT:
                complete = False
                notices.append('The departure result limit was reached; some services may be missing.')
            for raw in services:
                row = normalise(raw, destination, epoch(data['generatedAt']) + offset * 60,
                                mode=mode, platforms=data.get('platformAvailable') is True)
                ts = row['scheduledEpoch']
                if ts is None:
                    complete = False
                    continue
                if ts >= end:
                    continue
                # The current live board may retain an overdue train with an
                # unknown prediction. Do not drop it just because STD is past.
                if start >= now and ts < now and not (row['eligible'] and (row['expectedEpoch'] is None or row['expectedEpoch'] >= now)):
                    continue
                if start != now and ts < start:
                    continue
                row['scheduledEarlier'] = ts < now and start < now
                if row['scheduledEarlier'] and row['status'] == 'On time':
                    row['status'] = 'Scheduled earlier · open for progress'
                service_id = raw.get('serviceIdUrlSafe') or base64.urlsafe_b64encode(str(raw.get('serviceID') or '').encode()).decode().rstrip('=')
                row['lookup'] = {'id': service_id, 'crs': origin, 'dep': raw.get('std')} if service_id else None
                timeline = [calling_point({'locationName': data.get('locationName'), 'crs': origin,
                    'st': raw.get('std'), 'et': raw.get('etd'), 'at': raw.get('atd'),
                    'isCancelled': raw.get('isCancelled')}, boarding=True)]
                groups = raw.get('subsequentCallingPoints') or []
                for group_index, group in enumerate(groups):
                    if len(groups) > 1:
                        timeline.append({'heading': True, 'name': 'Onward portion ' + str(group_index + 1)})
                    for point in group.get('callingPoint') or []:
                        timeline.append(calling_point(point, destination=point.get('crs') == destination))
                row['timeline'] = timeline
                row['progress'] = 'Board calling points · full journey progress not loaded'
                row['generatedAt'] = epoch(data['generatedAt'])

                row['tomorrow'] = datetime.fromtimestamp(ts, UK).date() > datetime.fromtimestamp(now, UK).date()
                rows[row['id']] = row
    if start > now:
        complete = False
        notices.append('Later window: the feed may not yet publish every departure this far ahead.')
    if horizon == 180:
        complete = False
        notices.append('Three hours requested. National Rail may publish only about two hours ahead; later departures may be missing.')
    return {'ok': True, 'rows': sorted(rows.values(), key=lambda r: r['scheduledEpoch']),
            'fetchedAt': time.time(), 'generatedAt': min(epoch(data['generatedAt']) for _, data in replies),
            'sourceAgeUnknown': False, 'complete': complete, 'errors': errors,
            'retry': max([e['retry'] for e in errors] or [0]),
            'notices': list(dict.fromkeys(n for n in notices if n)), 'provider': 'Huxley / National Rail',
            'window': datetime.fromtimestamp(start, UK).strftime('%H:%M') + '–' + datetime.fromtimestamp(end, UK).strftime('%H:%M') + ' UK',
            'demo': False}


def demo_board(origin, destination, horizon, offset=0):
    now = time.time() + offset * 60; rows=[]
    names = {s['value']: s['name'] for s in json.loads((HERE/'data/stations.json').read_text())}
    for i, minutes in enumerate(range(8, horizon, 19)):
        ts = now+minutes*60
        raw = {'std': datetime.fromtimestamp(ts, UK).strftime('%H:%M'), 'etd': 'On time',
               'serviceID': 'demo-'+str(i), 'operator': 'Example Rail', 'destination': [{'locationName': names.get(destination, destination)}],
               'platform': str(2+i%4), 'subsequentCallingPoints': [{'callingPoint': [{'crs': destination, 'locationName': names.get(destination,destination), 'st': datetime.fromtimestamp(ts+2400, UK).strftime('%H:%M'), 'et':'On time'}]}]}
        if i==0: raw.update(etd=datetime.fromtimestamp(ts+480, UK).strftime('%H:%M'), delayReason='Example: a late-running inbound service.')
        if i==1: raw.update(isCancelled=True, etd='Cancelled', cancelReason='Example cancellation.')
        if i==3: raw.update(etd='Delayed', platform='')
        rows.append(normalise(raw, destination, now))
    return {'ok':True, 'rows':rows, 'fetchedAt':now,'generatedAt':now,'complete':True,'demo':True,'errors':[], 'notices':['Fictional sample departures. Do not use these times for travel.'], 'window': 'Next '+str(horizon//60)+' hours · DEMO'}

def main():
    try:
        request = json.loads(sys.stdin.readline(65537))
        action = request.get('action')
        if action == 'board':
            fn = demo_board if request.get('demo') else fetch_board
            result = fn(request['origin'],request['destination'],int(request.get('horizon',120)), offset=int(request.get('offset',0)))
        elif action == 'details': result = service_details(request['lookup'], request['destination'])
        else: raise RailError('Unknown action.', 'config')
    except RailError as exc: result={'ok':False,'error':str(exc),'kind':exc.kind,'retry':exc.retry}
    except Exception: result={'ok':False,'error':'Could not process rail data. Check configuration and retry.','kind':'invalid','retry':30}
    print(json.dumps(result,ensure_ascii=False),flush=True)

if __name__ == '__main__': main()
