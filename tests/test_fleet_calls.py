"""Fictitious port events for parser, refresh and comparison checks only."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from backend.services import fleet_calls as calls


NOW = calls.utc_time('2026-12-16T10:00Z')
SLUG = 'wan-hai-312'
ARRIVAL = 'Cochin (INCOK), IN: moored Dec 12, 2026, 00:15'
DEPART = 'Nhava Sheva (INNSA), IN: departed Dec 10, 2026, 08:00'


def page(*events):
    return ('<title>TEST (IMO 9248693)</title><dt>Vessel type</dt><dd>Container Ship</dd>'
            '<p data-past-calls-tz>port local time</p><ul data-past-calls>' +
            ''.join('<li>'+line+'</li>' for line in events) + '</ul>')


def pair():
    return calls.parse_calls(page(ARRIVAL, DEPART), SLUG, NOW)[0]


def test_uses_indian_arrival_date_even_when_utc_day_differs():
    row = pair()
    assert calls.utc_time(row['arrival']).day == 11
    assert row['event']=='moored' and row['destination_id']=='kochi'
    assert row['source']==calls.SOURCE+SLUG
    assert calls.parse_calls(page(ARRIVAL, DEPART), SLUG, NOW+timedelta(days=26)) == []
    with pytest.raises(ValueError):
        calls.parse_calls(page(ARRIVAL, DEPART), 'tirua', NOW)
    with pytest.raises(ValueError):
        calls.parse_calls(page(ARRIVAL, DEPART).replace('port local time','UTC'), SLUG, NOW)


@pytest.mark.parametrize('mid',['Colombo (LKCMB), LK: moored Dec 11, 2026, 12:00',
                                'Unavailable', 'Unknown (INZZZ), IN: moored Dec 11, 2026, 12:00'])
def test_never_bridges_missing_or_foreign_call(mid):
    assert not calls.parse_calls(page(ARRIVAL,mid,DEPART), SLUG, NOW)


@pytest.mark.parametrize('arrival', [ARRIVAL.replace('moored','ETA'),
    ARRIVAL.replace('moored','arrived at anchorage')+'; last live ETA was Dec 13, 2026, 00:15',
    ARRIVAL.replace('Dec 12','Dec 18'), ARRIVAL.replace('Dec 12','Dec 9'), ARRIVAL+' (approximate)'])
def test_no_expected_anchorage_only_future_reversed_or_approximate_calls(arrival):
    assert not calls.parse_calls(page(arrival,DEPART), SLUG, NOW)


def test_corrections_replace_duplicates_and_conflicts_are_excluded():
    row=pair()
    revised=dict(row,arrival='2026-12-12T01:15:00+05:30')
    assert calls.select_calls([row],{SLUG:[revised,revised]},NOW)==([revised],set())
    assert calls.select_calls([row],{SLUG:[]},NOW)==([],set())
    assert calls.select_calls([row],{},NOW)==([row],set())
    assert calls.select_calls([],{SLUG:[row,revised]},NOW)[1]=={row['id']}
    overlap=dict(row,id='different-departure',departure='2026-12-10T10:00:00+05:30')
    assert calls.select_calls([],{SLUG:[row,overlap]},NOW)[1]=={row['id'],overlap['id']}


def test_sample_is_weighted_unassessed_stays_blank_and_zero_is_real():
    row = pair()
    a=dict(row,status='included',baseline_t=10,optimal_t=9,saved_t=1,co2_t=3.114)
    b=dict(row,status='included',baseline_t=90,optimal_t=90,saved_t=0,co2_t=0)
    days=calls.daily_summary([a,b,dict(row,status='partial')],calls.india_day(NOW))
    assert len(days)==30 and days[-1]['saved_t'] is None
    day=days[-5]
    assert day['date']=='2026-12-12' and day['percent']==1
    assert day['completed']==3 and day['included']==2 and day['co2_t']==3.114
    assert calls.daily_summary([b],calls.india_day(NOW))[-5]['percent']==0


def test_weather_excludes_future_hours_and_never_writes_operational_data(tmp_path):
    class Client:
        def get(self,url,params):
            assert params['timezone']=='UTC' and params['end_date']=='2026-12-16'
            return self
        def raise_for_status(self):
            return self
        def json(self):
            return {'utc_offset_seconds':0,'hourly':{'time':['2026-12-16T10:00','2026-12-16T11:00'],
                                                     'wave_height':[.1,5]}}
    weather=calls.PastWeather(Client(),tmp_path,NOW)
    raw=weather.fetch(calls.MARINE_URL,calls.MARINE_FIELDS,[(11,77)],NOW.date(),NOW.date())
    assert len(raw)==1 and not list(tmp_path.iterdir())
    import unittest.mock as mock
    with mock.patch.object(calls,'corridor_points',return_value=([(11,77)],45)):
        loaded=weather.load([[77,11],[78,11]],None,NOW)
    assert loaded['marine'][0]['hourly']['wave_height']==[.1]
    assert loaded['weather'][0]['hourly']['time']==['2026-12-16T10:00']


def test_requires_matched_speed_endpoints_traffic_and_weather(monkeypatch):
    row=pair()
    ports={row['origin_id']:{},row['destination_id']:{}}
    source={'type':'estimated','traffic_density':{'used':True}}
    base=dict(speed_knots=12,distance_nm=593,coordinates=[[73,18],[76,10]],departure_time=row['departure'],
              arrival_time=row['arrival'],land_intersections=0,has_complete_forecasts=True,
              route_source=source)
    green=base.copy()
    def run(*args,**kwargs):
        assert kwargs['voyage_legs']==[] and kwargs['speed_knots']==12
        return {'baseline':base,'optimized':green,'evidence':{'complete_comparison':True}}
    monkeypatch.setattr(calls,'optimize_route',run)
    monkeypatch.setattr(calls,'passage_totals',lambda *args:{'status':'included'})
    def status():
        return calls.assess(row,ports,SimpleNamespace(now=NOW))['status']
    assert status()=='included'
    for key,value,expected in [('speed_knots',11,'route'),('coordinates',[[73,18],[77,10]],'route'),
                                ('has_complete_forecasts',False,'partial'),('land_intersections',1,'route'),
                                ('arrival_time','2026-12-17T00:00Z','recent')]:
        green[key]=value
        assert status()==expected
        green[key]=base[key]
    source['traffic_density']['used']=False
    assert status()=='route'


def test_large_unexplained_gaps_never_enter_savings():
    row=pair()
    assert calls.screen_time(row,593) is None
    flag=calls.screen_time(row,40)
    assert flag['status']=='timing' and 'saved_t' not in flag
    assert calls.screen_time(row,1600)['status']=='timing'
    days=calls.daily_summary([{**row,**flag}],calls.india_day(NOW))
    assert days[-5]['completed']==1 and days[-5]['included']==0
    assert days[-5]['saved_t'] is None


def test_refresh_reuses_results_and_retains_on_outage(tmp_path,monkeypatch):
    row=pair()
    service=calls.PortPairs(tmp_path,tmp_path/'no-seed.json')
    monkeypatch.setattr(calls,'utc_time',lambda value=None,real=calls.utc_time: real(value or NOW))
    monkeypatch.setattr(calls,'fetch_history',lambda client,slug,now:[row] if slug==SLUG else [])
    monkeypatch.setattr(calls,'assess',lambda *args:dict(status='included',baseline_t=1,optimal_t=1,saved_t=0,co2_t=0))
    service.refresh(None,NOW)
    monkeypatch.setattr(calls,'assess',lambda *args:pytest.fail('duplicate calculation'))
    service.refresh(None,NOW)
    assert service.report()['daily'][-5]['included']==1
    monkeypatch.setattr(calls,'fetch_history',lambda *args:None)
    with pytest.raises(ValueError):
        service.refresh(None,NOW)
    assert service.report()['daily'][-5]['saved_t']==0


def test_read_is_local_and_refresh_requires_same_origin(monkeypatch,tmp_path):
    from fastapi.testclient import TestClient
    from backend import main
    service=calls.PortPairs(tmp_path,tmp_path/'no-seed.json')
    starts=[]
    monkeypatch.setattr(main,'port_pairs',service)
    monkeypatch.setattr(service,'start',lambda:starts.append(True))
    client=TestClient(main.app)
    url='/api/fleet/port-pairs'
    response=client.get(url).json()
    assert len(response['daily'])==30 and response['voyages']==[]
    assert client.post(url,headers={'origin':'https://elsewhere.test'}).status_code==403
    assert not starts
    assert client.post(url,headers={'origin':'http://testserver'}).status_code==200
    assert starts==[True]


def test_newer_report_wins_even_when_older_cache_exists(tmp_path):
    service=calls.PortPairs(tmp_path,tmp_path/'sample.json')
    def store(path,day):
        calls.write_atomic(path,dict(version=calls.VERSION,checked=f'2026-12-{day}T00:00:00Z',
                                    scanned=day,voyages=[]))
    store(service.path,12)
    store(service.seed,13)
    assert service.cached()['scanned']==13
    store(service.path,14)
    assert service.cached()['scanned']==14


@pytest.mark.parametrize('failure',['disconnect',503,429,404])
def test_one_retry_only_for_transient_requests(monkeypatch,failure):
    import httpx
    monkeypatch.setattr(calls.time,'sleep',lambda *_:None)
    attempts=[]
    def respond(request):
        attempts.append(request)
        if len(attempts)==1:
            if failure=='disconnect':
                raise httpx.RemoteProtocolError('Connection lost')
            return httpx.Response(failure)
        return httpx.Response(200,text='ok')
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        if failure in (429,404):
            with pytest.raises(httpx.HTTPStatusError):
                calls.public_response(client,calls.MARINE_URL)
            assert len(attempts)==1
        else:
            assert calls.public_response(client,calls.MARINE_URL).text=='ok'
            assert len(attempts)==2


def test_watchlist_has_unique_identity_and_sample_sources():
    assert len(set(calls.WATCH.values()))==len(calls.WATCH)
    report=calls.read_report(calls.SEED)
    assert report['voyages']
    assert len({row['id'] for row in report['voyages']})==len(report['voyages'])
    for row in report['voyages']:
        assert row['source'].startswith(calls.SOURCE)
        assert calls.WATCH[row['source'].removeprefix(calls.SOURCE)]==row['imo']
        if row['status']=='included':
            assert row['baseline_t']-row['optimal_t']==pytest.approx(row['saved_t'])
            assert row['snapshot']
        else:
            assert 'saved_t' not in row
