import copy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import rail

NOW=datetime.fromisoformat('2026-09-09T17:30:00+01:00').timestamp()

def service(**kw):
    return dict({'serviceID':'one','std':'17:42','etd':'On time','destination':[{'locationName':'Oxford'}],'operator':'Example','platform':'4'},**kw)

def board(rows=None,**kw):
    return dict({'generatedAt':'2026-09-09T17:30:00+01:00','crs':'RDG','trainServices':rows or [],'platformAvailable':True},**kw)

class NormalisationTests(unittest.TestCase):
    def test_intermediate_destination_not_terminus(self):
        raw=service(subsequentCallingPoints=[{'callingPoint':[{'crs':'DID','locationName':'Didcot Parkway','st':'18:00'}]}])
        row=rail.normalise(raw,'DID',NOW)
        self.assertTrue(row['eligible']);self.assertEqual(row['destination'],'Oxford')
    def test_removed_call(self):
        for raw in [service(filterLocationCancelled=True),service(subsequentCallingPoints=[]),service(subsequentCallingPoints=[{'callingPoint':[{'crs':'PAD','isCancelled':True}]}])]:
            row=rail.normalise(raw,'PAD',NOW);self.assertFalse(row['eligible']);self.assertTrue(row['removed'])
    def test_unknown_not_on_time(self):
        for prediction in ['',None,'Delayed']:
            row=rail.normalise(service(etd=prediction),'PAD',NOW)
            self.assertIsNone(row['expectedEpoch']);self.assertIsNone(row['delay']);self.assertTrue(row['uncertain'])
            self.assertNotEqual(row['status'],'On time')
    def test_cancelled_and_departed(self):
        for kw in [{'isCancelled':True},{'etd':'Cancelled'},{'etd':'Departed'},{'atd':'17:43'}]:
            self.assertFalse(rail.normalise(service(**kw),'PAD',NOW)['eligible'])
    def test_delay(self):
        row=rail.normalise(service(etd='17:50'),'PAD',NOW);self.assertEqual(row['delay'],8)
    def test_no_actual_report_is_not_departure(self):
        for actual in ['No report', 'Unknown', '25:99']:
            with self.subTest(actual=actual):
                self.assertTrue(rail.normalise(service(atd=actual),'PAD',NOW)['eligible'])
    def test_platform_suppression(self):
        self.assertEqual(rail.normalise(service(),'PAD',NOW,platforms=False)['platform'],'')
    def test_bus(self):self.assertFalse(rail.normalise(service(),'PAD',NOW,mode='bus')['eligible'])
    def test_midnight(self):
        t=datetime.fromisoformat('2026-09-09T23:50:00+01:00').timestamp()
        row=rail.normalise(service(std='23:58',etd='00:12'),'PAD',t)
        self.assertEqual(row['delay'],14)
        row=rail.normalise(service(std='00:10'),'PAD',t);self.assertTrue(row['tomorrow'])
    def test_fall_back_does_not_invent_delay(self):
        t=datetime.fromisoformat('2026-10-25T00:50:00+01:00').timestamp()
        row=rail.normalise(service(std='01:10',etd='01:30'),'PAD',t)
        self.assertTrue(row['uncertain']);self.assertIsNone(row['delay'])
    def test_spring_nonexistent_time(self):
        t=datetime.fromisoformat('2026-03-29T00:50:00+00:00').timestamp()
        stamp,ambiguous=rail.rail_time('01:30',t)
        # A nonexistent time on this service date must not become yesterday/tomorrow.
        self.assertTrue(ambiguous)
    def test_notices_plain(self):
        row=rail.normalise(service(delayReason='<p>Signal <b>failure</b> &amp; checks</p>'),'PAD',NOW)
        self.assertEqual(row['notices'],['Signal failure & checks'])
    def test_split_service(self):
        row=rail.normalise(service(destination=[{'locationName':'A'},{'locationName':'B'}]),'PAD',NOW)
        self.assertTrue(any('divides' in n for n in row['notices']))

class PublicClient:
    def __init__(self, response=None, failure=None):
        self.response = response if response is not None else board([service()], filtercrs='PAD')
        self.failure = failure
        self.requests = []
    def get(self, path, **params):
        self.requests.append((path, params))
        if self.failure and self.failure(params):
            raise rail.RailError('Unavailable', 'network', 60)
        return copy.deepcopy(self.response)

class BoardTests(unittest.TestCase):
    def fetch(self, client=None, horizon=120, now=NOW):
        return rail.fetch_board('RDG', 'PAD', horizon, client or PublicClient(), now)
    def test_filtered_expanded_board_not_journey_planner(self):
        c = PublicClient(); r = self.fetch(c)
        self.assertEqual(c.requests, [('/departures/RDG/to/PAD/150', {'expand':'true','timeOffset':0,'timeWindow':120})])
        self.assertEqual(len(r['rows']), 1)
        self.assertEqual(r['rows'][0]['platform'], '4')
        self.assertEqual(r['generatedAt'], NOW)
        self.assertFalse(r['sourceAgeUnknown'])
    def test_three_hours_queries_overlap_and_warns_of_feed_limit(self):
        c = PublicClient(); r = self.fetch(c, 180)
        self.assertEqual(sorted(p['timeOffset'] for _, p in c.requests), [0,60])
        self.assertEqual(len(r['rows']), 1)
        self.assertFalse(r['complete'])
        self.assertTrue(any('two hours' in n for n in r['notices']))
    def test_unavailable_is_error_not_no_trains(self):
        with self.assertRaises(rail.RailError): self.fetch(PublicClient(board(areServicesAvailable=False,filtercrs='PAD')))
    def test_wrong_route_rejected(self):
        with self.assertRaises(rail.RailError): self.fetch(PublicClient(board(filtercrs='OXF')))
    def test_missing_timestamp_rejected(self):
        with self.assertRaises(rail.RailError): self.fetch(PublicClient(board(filtercrs='PAD',generatedAt=None)))
    def test_empty_board(self):
        r = self.fetch(PublicClient(board(filtercrs='PAD',trainServices=None)))
        self.assertEqual(r['rows'], [])
        self.assertTrue(r['complete'])
    def test_partial_failure_keeps_rows_and_error(self):
        r = self.fetch(PublicClient(failure=lambda p: p['timeOffset']==60),180)
        self.assertEqual(len(r['rows']),1)
        self.assertEqual(len(r['errors']),1)
        self.assertEqual(r['retry'],60)
    def test_total_failure_raises(self):
        with self.assertRaises(rail.RailError): self.fetch(PublicClient(failure=lambda p:True))
    def test_window_and_overdue_unknown(self):
        r = self.fetch(PublicClient(board([service(std='17:20',etd='Delayed'), service(std='20:00')],filtercrs='PAD')))
        self.assertEqual([r['scheduled'] for r in r['rows']],['17:20'])
    def test_announcements_and_embedded_calls(self):
        raw = service(subsequentCallingPoints=[{'callingPoint':[{'crs':'PAD','locationName':'Paddington','st':'18:00','et':'Delayed'}]}])
        r = self.fetch(PublicClient(board([raw],filtercrs='PAD',nrccMessages=[{'value':'<p>Signal failure</p>'}])))
        self.assertEqual(r['notices'],['Signal failure'])
        self.assertEqual(r['rows'][0]['calls'][0]['expected'],'Delayed')
        self.assertEqual(r['rows'][0]['lookup']['crs'], 'RDG')
        self.assertTrue(r['rows'][0]['timeline'][0]['boarding'])
        self.assertEqual(r['rows'][0]['timeline'][1]['timing'], 'Delayed')
    def test_platform_unavailable(self):
        r = self.fetch(PublicClient(board([service()],filtercrs='PAD',platformAvailable=False)))
        self.assertEqual(r['rows'][0]['platform'],'')
    def test_live_waterloo_regression(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/huxley-waterloo.json').read_text())
        now=rail.epoch(fixture['generatedAt'])
        r=rail.fetch_board('WAT','BMH',120,PublicClient(fixture),now)
        self.assertEqual(len(r['rows']),5)
        self.assertEqual(r['rows'][0]['status'],'Delayed — time unknown')
        self.assertTrue(all(any(c['crs']=='BMH' for c in row['calls']) for row in r['rows']))
        self.assertTrue(r['notices'])

class WindowTests(unittest.TestCase):
    def test_earlier_includes_past_services_and_filters_window(self):
        c=PublicClient(board([service(std='16:42'),service(std='15:00'),service(std='19:00')],filtercrs='PAD'))
        r=rail.fetch_board('RDG','PAD',120,c,NOW,offset=-60)
        self.assertEqual([x['scheduled'] for x in r['rows']],['16:42'])
        self.assertTrue(r['rows'][0]['scheduledEarlier'])
        self.assertIsNotNone(r['rows'][0]['lookup'])
        self.assertEqual(r['window'],'16:30–18:30 UK')
        self.assertEqual(c.requests[0][1]['timeOffset'],-60)
    def test_later_filters_earlier_trains_and_warns(self):
        c=PublicClient(board([service(std='17:42',serviceID='early'),service(std='19:00',serviceID='later')],filtercrs='PAD'))
        r=rail.fetch_board('RDG','PAD',120,c,NOW,offset=60)
        self.assertEqual([x['scheduled'] for x in r['rows']],['19:00'])
        self.assertFalse(r['complete'])
    def test_invalid_offset_rejected(self):
        with self.assertRaises(rail.RailError):rail.fetch_board('RDG','PAD',120,PublicClient(),NOW,offset=120)

class ProgressTests(unittest.TestCase):
    def fetch(self, raw=None):
        fixture = json.loads((Path(__file__).parent/'fixtures/huxley-progress.json').read_text())
        class C:
            def get(self, path, **params):
                if path != '/service/example': raise AssertionError(path)
                return copy.deepcopy(fixture if raw is None else raw)
        return rail.service_details({'id':'example','crs':'BSM','dep':'14:43'}, 'BCU', C())['details']
    def test_actual_reports_determine_progress_not_previous_group(self):
        d = self.fetch()
        self.assertEqual(d['progress'], 'Last reported: Wareham · 14:24')
        points = [p for p in d['timeline'] if not p['heading']]
        self.assertEqual(len(points),14)
        self.assertEqual(sum(p['reported'] for p in points),3)
        self.assertTrue(next(p for p in points if p['crs']=='HAM')['nextStop'])
        self.assertFalse(next(p for p in points if p['crs']=='HAM')['reported'])
        self.assertTrue(next(p for p in points if p['crs']=='BSM')['boarding'])
        self.assertTrue(next(p for p in points if p['crs']=='BCU')['destination'])
    def test_expected_and_actual_not_conflated(self):
        p = rail.calling_point({'st':'12:00','et':'12:10'})
        self.assertFalse(p['reported']); self.assertEqual(p['timing'],'Expected 12:10')
        p = rail.calling_point({'st':'12:00','et':'12:10','at':'12:08'})
        self.assertTrue(p['reported']); self.assertEqual(p['timing'],'Actual 12:08')
        p = rail.calling_point({'st':'12:00','at':'No report'})
        self.assertFalse(p['reported'])
    def test_cancelled_call_is_not_completed(self):
        p=rail.calling_point({'st':'12:00','at':'On time','isCancelled':True})
        self.assertFalse(p['reported']);self.assertEqual(p['timing'],'Cancelled')
    def test_no_reports_does_not_invent_location(self):
        raw=json.loads((Path(__file__).parent/'fixtures/huxley-progress.json').read_text())
        for group in raw['previousCallingPoints']:
            for point in group['callingPoint']: point['at']=None
        self.assertEqual(self.fetch(raw)['progress'],'No confirmed station report yet')
    def test_split_portions_not_flattened_into_one_progress_measure(self):
        raw=json.loads((Path(__file__).parent/'fixtures/huxley-progress.json').read_text())
        raw['subsequentCallingPoints'].append(copy.deepcopy(raw['subsequentCallingPoints'][0]))
        d=self.fetch(raw)
        self.assertEqual(d['progressCount'],'')
        self.assertTrue(any(p['heading'] and 'Onward portion 2' in p['name'] for p in d['timeline']))
    def test_provider_500_explained_as_detail_failure(self):
        class Broken:
            def get(self,*a,**kw):raise rail.RailError('Huxley is unavailable (HTTP 500).')
        with self.assertRaises(rail.RailError) as caught:
            rail.service_details({'id':'example','crs':'BSM','dep':'14:43'},'BCU',Broken())
        self.assertEqual(caught.exception.kind,'details')
        self.assertEqual(caught.exception.retry,60)
    def test_wrong_service_rejected(self):
        raw=json.loads((Path(__file__).parent/'fixtures/huxley-progress.json').read_text());raw['crs']='WAT'
        with self.assertRaises(rail.RailError):self.fetch(raw)
    def test_no_departure_report_preserves_arrival_and_eligibility(self):
        raw=json.loads((Path(__file__).parent/'fixtures/huxley-progress.json').read_text())
        raw.update(atd='No report', ata='14:42')
        details=self.fetch(raw)
        self.assertFalse(details['departed'])
        self.assertTrue(details['eligible'])
        boarding=next(p for p in details['timeline'] if p.get('boarding'))
        self.assertEqual(boarding['timing'], 'Arrived 14:42')

class HttpTests(unittest.TestCase):
    def test_redirect_not_followed(self):
        with self.assertRaises(rail.RailError):rail.NoRedirect().redirect_request(None,None,302,'',{},'https://other.test')
    def test_public_request_has_no_auth(self):
        captured=[]
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,*a):return b'{"departures":[]}'
        class Opener:
            def open(self,req,**kw):captured.append(req);return Response()
        with patch('urllib.request.build_opener',return_value=Opener()):rail.Client().get('/departures/RDG/to/PAD/150',expand='true')
        req=captured[0]
        self.assertEqual(req.full_url,'https://hux.azurewebsites.net/departures/RDG/to/PAD/150?expand=true')
        self.assertIsNone(req.get_header('Authorization'));self.assertIsNone(req.get_header('X-apikey'))
    def test_rate_limit(self):
        class Opener:
            def open(self,*a,**kw):raise urllib.error.HTTPError('url',429,'rate',{'Retry-After':'180'},None)
        with patch('urllib.request.build_opener',return_value=Opener()),self.assertRaises(rail.RailError) as caught:rail.Client().get('/journeys')
        self.assertEqual(caught.exception.kind,'rate');self.assertEqual(caught.exception.retry,180)
    def test_network_failure(self):
        class Opener:
            def open(self,*a,**kw):raise urllib.error.URLError('Offline')
        with patch('urllib.request.build_opener',return_value=Opener()),self.assertRaises(rail.RailError) as caught:rail.Client().get('/journeys')
        self.assertEqual(caught.exception.kind,'network')

if __name__=='__main__':unittest.main()
