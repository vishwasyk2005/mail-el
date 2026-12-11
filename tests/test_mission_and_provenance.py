from datetime import datetime,timezone,timedelta
import pytest
from fastapi.testclient import TestClient
from backend import main
from backend.services import storage
from backend.services.data_catalog import records
from backend.services.ais_time import parse_time
from backend.providers.aisstream import AISStreamProvider


@pytest.fixture
def offline_client(monkeypatch,tmp_path):
    monkeypatch.setattr(storage,'SQLITE_PATH',tmp_path/'isolated.sqlite3')
    storage.initialize()
    monkeypatch.setattr(main.config,'LIVE_ENABLED',False)
    from backend.services.route_forecasts import RouteForecasts
    monkeypatch.setattr(main,'route_forecasts',RouteForecasts(cached=tmp_path/'forecasts',enabled=False))
    async def no_network():return None
    monkeypatch.setattr(main,'verify_providers',no_network)
    with TestClient(main.app) as client:yield client


def test_aisstream_go_timestamp_parses_without_modifying_source():
    source='2026-09-13 00:57:17.548771885 +0000 UTC'
    assert parse_time(source)==datetime(2026,9,13,0,57,17,548771,tzinfo=timezone.utc)
    assert source.endswith(' +0000 UTC')
    assert parse_time('2026-09-13T00:57:17Z')==parse_time('2026-09-13 00:57:17 UTC')


def test_provider_freshness_never_reports_stale_live():
    provider=AISStreamProvider('test-only')
    stale=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()
    provider.state.update(status='LIVE',last_refresh=stale)
    assert provider.snapshot()['status']=='CONNECTED · NO RECENT DATA'
    provider.state['last_refresh']=datetime.now(timezone.utc).isoformat()
    assert provider.snapshot()['status']=='LIVE'


def test_provider_counts_keep_noaa_gfw_and_identity_distinct(offline_client):
    providers={p['id']:p for p in offline_client.get('/api/providers').json()}
    assert providers['gfw']['records']==len(records('gfw_identity'))
    assert providers['noaa_ais']['track_vessels']==sum('NOAA' in v.get('source','') for v in records('vessels'))
    assert providers['vessel_identity']['records']==len({str(v.get('mmsi') or v.get('id')) for v in records('vessel_identity')+records('gfw_identity')})
    assert providers['bathymetry']['records']==len(records('bathymetry'))


def test_repeated_missions_do_not_inflate_scenario_impact(offline_client,monkeypatch):
    # Multiple saves may share a clock tick; insertion order must break ties.
    monkeypatch.setattr(storage,'now',lambda:'2026-01-01T00:00:00Z')
    for index,fuel in enumerate((3,2)):
        storage.save_mission({'id':f'route-test-{index}','type':'route','origin':{'id':'a','name':'A'},'destination':{'id':'b','name':'B'},'port_access':{'version':1},'savings':{'fuel_t':fuel,'co2_t':fuel*3.114},'evidence':{'complete_comparison':True}})
        storage.save_mission({'id':f'investigation-test-{index}','type':'investigation','vessel':{'id':'same-vessel','name':'A'}})
    totals=storage.impact_summary()
    assert totals['unique_route_scenarios']==1 and totals['fuel_saved_t']==2
    assert 'investigations' not in totals and totals['reports_generated']==2
    response=offline_client.get('/api/missions?type=route&limit=1').json()
    assert response['total']==2 and len(response['missions'])==1
    assert response['missions'][0]['title']=='A → B'
    assert offline_client.get('/api/missions?type=other').status_code==422


def test_original_live_timestamp_drives_live_vessel_badge(offline_client,monkeypatch):
    instant=datetime.now(timezone.utc)
    source=instant.strftime('%Y-%m-%d %H:%M:%S.%f')+'123 +0000 UTC'
    storage.record_ais({'id':'test-live-mmsi','mmsi':'test-live-mmsi','name':'Synthetic test fixture only',
        'latitude':13,'longitude':74,'timestamp':source,'received_at':instant.isoformat(),'source':'AISStream PositionReport'})
    monkeypatch.setattr(main.ais,'state',{'status':'LIVE','last_refresh':instant.isoformat(),'detail':'Test fixture'})
    vessel=next(v for v in offline_client.get('/api/vessels').json() if v['id']=='test-live-mmsi')
    assert vessel['provenance']=='LIVE'
    assert vessel['timestamp']==source
    main.ais.state['last_refresh']=(instant-timedelta(minutes=10)).isoformat()
    stale=next(v for v in offline_client.get('/api/vessels').json() if v['id']=='test-live-mmsi')
    assert stale['provenance']=='REAL DATA · OFFLINE CACHE'


def test_route_works_after_removing_investigations(offline_client):
    port_ids={p['id'] for p in records('ports')}
    if not {'mangaluru','kochi'}<=port_ids:pytest.skip('Regional real port cache not installed.')
    route=offline_client.post('/api/routes/optimize',json={'origin_id':'mangaluru','destination_id':'kochi','speed_knots':12,'reference_fuel_tpd':24})
    assert route.status_code==200
    route=route.json()
    assert route['optimized']['distance_nm']>100
    assert route['optimized']['land_intersections']==0
    assert route['optimized']['fuel_t']<=route['baseline']['fuel_t']+.001
    saved=offline_client.get('/api/missions/'+route['id'])
    report=offline_client.get('/api/reports/'+route['id'])
    assert saved.status_code==200 and saved.json()['id']==route['id']
    assert report.status_code==200 and 'Print / Save PDF' in report.text
    storage.save_mission({'id':'investigation-legacy','type':'investigation','vessel':{'id':'test'}})
    assert offline_client.get('/api/missions/investigation-legacy').status_code==404
    assert offline_client.get('/api/reports/investigation-legacy').status_code==404
    assert offline_client.get('/api/missions',params={'type':'investigation'}).status_code==422
    assert offline_client.post('/api/investigations/test').status_code in (404,405)
    assert offline_client.post('/api/replay/start',json={}).status_code in (404,405)
    response=offline_client.post('/api/command',json={'message':'Show suspicious vessels near Karnataka'})
    assert response.status_code==200 and response.json()['mission'] is None
    bootstrap=offline_client.get('/api/bootstrap').json()
    assert set(bootstrap['scenarios'])=={'routes'}
    assert 'replay' not in bootstrap
    assert {agent['id'] for agent in bootstrap['agents']}=={'orchestrator','green_route','environment','skeptic','report'}
    storage.save_mission({'id':'cleanup-legacy','type':'cleanup','trace':[]})
    assert offline_client.get('/api/missions').json()['total']==1
    assert offline_client.get('/api/missions/cleanup-legacy').status_code==404
    assert offline_client.get('/api/reports/cleanup-legacy').status_code==404
    assert offline_client.get('/api/missions',params={'type':'cleanup'}).status_code==422
    assert offline_client.get('/api/bootstrap').json()['stats']['reports_generated']==1
