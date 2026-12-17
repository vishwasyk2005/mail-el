from datetime import datetime,timezone,timedelta
import re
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


def test_named_vessel_survives_route_api_storage_and_report(offline_client):
    profiles = offline_client.get('/api/bootstrap').json()['vessel_profiles']
    assert {p['id'] for p in profiles} >= {'chattanooga', 'damia', 'jinling-confidence'}
    payload = dict(origin_id='mangaluru', destination_id='kochi', vessel_profile_id='damia',
                   speed_knots=12, departure_window_hours=6)
    assert offline_client.post('/api/routes/optimize',json={**payload,'speed_knots':11}).status_code == 422
    response = offline_client.post('/api/routes/optimize',json=payload)
    assert response.status_code == 200
    route = response.json()
    model = route['fuel_model']
    assert model['reference_burn_tpd'] == 13.15 and not model['vessel_calibrated']
    assert model['vessel_profile']['id'] == 'damia'
    assert model['vessel_profile']['hydrodynamics']['lpp_m'] == 129.24
    for path in [route['baseline'], route['optimized']]:
        assert path['speed_knots'] == 12
        assert path['fixed_fuel_t'] == pytest.approx(1.75*path['duration_hours']/24, abs=.0001)
        assert path['variable_fuel_t'] + path['fixed_fuel_t'] == pytest.approx(path['fuel_t'], abs=.001)
        assert path['aux_sensitivity_t'][0] < path['fuel_t'] < path['aux_sensitivity_t'][1]
        assert path['wave_fuel_t'] == path['environment_effects']['wave_effect_t']
        assert 0 < path['peak_engine_kw'] <= 5450
        assert path['peak_engine_kw'] == round(max(s['engine_power_kw'] for s in path['voyage_conditions']),1)
    assert offline_client.get('/api/missions/'+route['id']).json()['fuel_model'] == model
    report = offline_client.get(route['report_url']).text
    assert 'Oil Tanker' in report and model['vessel_profile']['source_url'] in report
    assert not re.search(r'damia|desgagn',re.sub(r'<[^>]*>', '', report),re.I)
    assert 'Peak engine demand' in report and model['vessel_profile']['hydrodynamics']['method_url'] in report


@pytest.mark.parametrize('profile', main.PROFILES.values(), ids=lambda p: p.ship_type)
def test_older_reports_show_only_ship_types_and_keep_original_records(profile):
    saved = dict(id='example', type='route', port_access={'version':1},
                 baseline={'speed_knots':12}, optimized={'speed_knots':12},
                 fuel_model={'vessel_profile':profile.describe()},
                 evidence={'notes':[f'{profile.name} uses a published reference rate.']})
    report = main.render_report(saved)
    visible = re.sub(r'<[^>]*>', '', report)
    assert profile.ship_type.title() in visible
    assert not re.search(r'chattanooga|jinling|damia|desgagn',visible,re.I)
    assert profile.source_url in report
    assert saved['evidence']['notes'][0].startswith(profile.name)
    assert saved['fuel_model']['vessel_profile']['id'] == profile.id


def test_vessel_comparison_uses_one_departure_and_snapshot_without_creating_missions(offline_client, monkeypatch):
    loads = []
    original = main.route_forecasts._corridor_snapshot
    def count_loads(points, spacing):
        loads.append(len(points))
        return original(points, spacing)
    monkeypatch.setattr(main.route_forecasts, '_corridor_snapshot', count_loads)
    url = '/api/routes/compare-vessels'
    ports = dict(origin_id='mangaluru', destination_id='kochi')
    for invalid in ({'speed_knots':11}, {'reference_fuel_tpd':40}, {'vessel_profile_id':'damia'}):
        assert offline_client.post(url, json={**ports, **invalid}).status_code == 422
    history = offline_client.get('/api/missions').json()
    response = offline_client.post(url, json=ports)
    assert response.status_code == 200, response.text[:300]
    routes = response.json()['routes']
    assert len(loads) == 1 and len(routes) == 3
    assert len({r['forecast_data']['snapshot_id'] for r in routes}) == 1
    assert len({r[k]['departure_time'] for r in routes for k in ('baseline','optimized')}) == 1
    assert {r['fuel_model']['vessel_profile']['id']:r['fuel_model']['reference_burn_tpd'] for r in routes} == {
        'chattanooga':13, 'damia':13.15, 'jinling-confidence':17.6}
    for r in routes:
        assert r['baseline']['speed_knots'] == r['optimized']['speed_knots'] == 12
        assert r['optimization']['other_vessel_paths_replayed'] >= 0
        if r['evidence']['complete_comparison']:
            assert r['optimized']['fuel_t'] == min(c['fuel_t'] for c in r['candidates'] if c['has_complete_forecasts'])
        assert r['optimized']['coordinates'][0] == r['baseline']['coordinates'][0]
        assert r['optimized']['coordinates'][-1] == r['baseline']['coordinates'][-1]
        assert r['port_access']['version'] == 1 and r['departure_window'] is None
    assert offline_client.get('/api/missions').json() == history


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
