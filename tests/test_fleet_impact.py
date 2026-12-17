"""Declared synthetic voyages. These fixtures never go into the AIS archive."""
from datetime import datetime, timedelta, timezone
from dataclasses import replace
import time

import pytest
from shapely.geometry import Polygon

from backend.services import fleet_impact as fleet
from backend.services import fleet_tracks, fleet_forecasts
from backend.services.geospatial import LandMask
from backend.services.voyage_tracks import Fix
from backend.providers.aisstream import enrich_position

WHEN = datetime(2026,1,5,18,0,tzinfo=timezone.utc)
DAY = fleet.india_day(WHEN+timedelta(hours=2))
PORTS = [dict(id=p,name=p,latitude=12,longitude=x,country_code='IND')
         for p,x in [('A',74.),('B',74.6)]]
MMSI = '111111111'


def fixes(when=WHEN):
    return [Fix(when+timedelta(minutes=i*40),(lat,lon),speed,'TEST','tanker','Test ship')
            for i,(lat,lon,speed) in enumerate([(12,74,0),(12,74,0),(12.08,74.17,12),
                (12.08,74.4,12),(12,74.6,0),(12,74.6,0)])]


def groups(ships=None,ports=PORTS,conflicts=None):
    return fleet.inventory(DAY,WHEN+timedelta(days=1),ships or {MMSI:fixes()},conflicts or set(),ports)


def test_real_arrival_local_day_and_no_zero_when_no_estimate():
    days,jobs,meta = groups()
    assert len(jobs)==1 and meta['ports']==2
    assert days[DAY]['voyages'][0]['profile']=='Oil Tanker'
    assert days[DAY]['reports']==5 and days[DAY-fleet.DAY]['reports']==1
    assert not days[DAY-fleet.DAY]['voyages']
    assert fleet.summarise(days[DAY])['saved_t'] is None
    assert fleet.summarise(days[DAY])['pending']==1
    assert fleet.evaluate(*next(iter(jobs.values())),None)['status']=='weather'
    assert not groups(ports=[PORTS[0],dict(PORTS[1],country_code='LKA')])[1]
    assert not groups(conflicts={(MMSI,fixes()[2].time)})[1]
    assert not groups({MMSI:[replace(f,kind='cargo') for f in fixes()]})[1]
    assert not groups({MMSI:fixes()[:2]+fixes()[3:]})[1]


def test_weighted_aggregation_and_real_zero():
    days,jobs,_ = groups({MMSI:fixes(),'222222222':fixes()})
    assert len(jobs)==2
    day=days[DAY]
    day['voyages'][0].update(status='included',baseline_t=20,optimal_t=20,saved_t=0,co2_t=0)
    assert fleet.summarise(day)['saved_t']==0
    day['voyages'][1].update(status='included',baseline_t=80,optimal_t=79,saved_t=1,co2_t=3)
    summary=fleet.summarise(day)
    assert summary['percent']==1 and summary['co2_t']==3 and summary['included']==2
    assert summary['mdo_saved_t']==1 and summary['mgo_saved_t']==0
    day['voyages'][0].update(kind='bulk carrier',mgo_saved_t=-.035)
    assert fleet.summarise(day)['mgo_saved_t']==-.035


def test_import_is_repeatable_and_separate(tmp_path,monkeypatch):
    monkeypatch.setattr(fleet_tracks,'local_ship_positions',lambda:{})
    csv=b'mmsi,timestamp,lat,lon,sog,vessel_type,name\n111111111,2025-04-01T05:00Z,12,74,10,tanker,Test\n'
    result=fleet_tracks.import_positions(csv,'Synthetic test',tmp_path)
    assert result==fleet_tracks.import_positions(csv,'Synthetic test',tmp_path)
    ships,conflicts=fleet_tracks.fleet_ships(tmp_path)
    assert len(ships[MMSI])==1 and not conflicts
    for bad in [b'',csv.replace(b'111111111',b'bad'),csv.replace(b'12,74',b'99,74'),csv.replace(b'2025',b'2999')]:
        with pytest.raises(ValueError):
            fleet_tracks.import_positions(bad,'Synthetic test',tmp_path)
    assert len(list(tmp_path.glob('*.json')))==1


def test_live_static_class_is_never_counted_as_position():
    cache={}
    meta={'MMSI':MMSI}
    assert enrich_position({'MetaData':meta,'Message':{'ShipStaticData':{'Type':80}}},cache) is None
    report=enrich_position({'MetaData':meta,'Message':{'PositionReport':{'Latitude':12,'Longitude':74}}},cache)
    assert report['type']=='80'


def test_fleet_api_uses_separate_archive_and_lists_counts(monkeypatch,tmp_path):
    from fastapi.testclient import TestClient
    from backend import main
    monkeypatch.setattr(main,'fleet',fleet.FleetImpact(tmp_path))
    monkeypatch.setattr(fleet_tracks,'IMPORTS',tmp_path/'imports')
    monkeypatch.setattr(fleet_tracks,'local_ship_positions',lambda:{})
    client=TestClient(main.app)
    url='/api/fleet/import?source=Offline%20fixture'
    csv='mmsi,timestamp,latitude,longitude,speed,type\n111111111,2025-04-01T20:10Z,12.9,74.8,10,tanker\n'
    assert client.post(url,content=csv).status_code==415
    assert client.post(url,content=csv,headers={'Content-Type':'text/csv','origin':'https://other.test'}).status_code==403
    assert client.post(url,content=csv,headers={'Content-Type':'text/csv','origin':'http://testserver'}).status_code==200
    summary=client.post('/api/fleet/analyse').json()
    assert summary['day']=='2025-04-02' and summary['nearby']==1
    assert summary['daily'][-1]['saved_t'] is None and not summary['running']
    assert len(summary['port_calls'])==30
    assert client.get('/api/fleet/impact?day=2025-04-01').json()['daily'][-1]['reports']==0
    assert client.get('/api/fleet/impact?day=2999-01-01').status_code==422


def bundle(stamp):
    row={'latitude':12,'longitude':74.3,'downloaded_at':stamp.isoformat()}
    return {'marine':[row],'weather':[row],'metadata':{'refreshed_at':stamp.isoformat()}}


def test_archive_excludes_later_forecasts_and_stale_or_distant_data(tmp_path):
    job=next(iter(groups()[1].values()))
    for t in (WHEN,WHEN+timedelta(hours=2),WHEN-timedelta(days=2)):
        fleet_forecasts.archive(bundle(t),tmp_path)
    releases=[(fleet_forecasts._release(path,0,0),path) for path in tmp_path.glob('*.json')]
    field=fleet_forecasts.departure_field(job[0],releases)
    assert field['marine'][0]['downloaded_at']==WHEN.isoformat()
    assert fleet_forecasts.departure_field(job[0],[entry for entry in releases if entry[0]!=WHEN]) is None


def test_complete_replay_uses_actual_one_track_and_saved_model(tmp_path,monkeypatch):
    land=LandMask(Polygon([(89,20),(90,20),(90,21),(89,21)]))
    monkeypatch.setattr('backend.services.route_optimizer.get_land_mask',lambda *_:land)
    field=bundle(WHEN)
    n=14
    hours=[(WHEN+timedelta(hours=i)).strftime('%Y-%m-%dT%H:%M') for i in range(n)]
    for kind in ('marine','weather'):
        field[kind][0]['hourly']={'time':hours,'wave_height':[.75]*n,'wave_period':[8]*n,
            'wave_direction':[120]*n,'ocean_current_velocity':[0]*n,'ocean_current_direction':[0]*n,
            'wind_speed_10m':[2]*n,'wind_direction_10m':[90]*n}
        field[kind][0]['hourly_units']={'ocean_current_velocity':'m/s','wind_speed_10m':'m/s'}
    field['metadata'].update(snapshot_id='test',last_download=WHEN.isoformat(),corridor_status='AVAILABLE')
    monkeypatch.setattr(fleet,'available_forecasts',lambda:[])
    monkeypatch.setattr(fleet,'departure_field',lambda *_:field)
    monkeypatch.setattr(fleet,'records',lambda *_:PORTS)
    monkeypatch.setattr(fleet,'fleet_ships',lambda:({MMSI:fixes()},set()))
    app=fleet.FleetImpact(tmp_path)
    args={'day':DAY,'now':WHEN+timedelta(days=1)}
    assert app.report(**args,analyse=True)['running']
    until=time.monotonic()+40
    while app.running and time.monotonic()<until:
        time.sleep(.05)
    report=app.report(**args)
    row=report['voyages'][0]
    assert row['status']=='included',row
    assert row['baseline_path'][1]==[74.17,12.08]
    assert 0<=row['saved_t']<row['baseline_t'] and row['snapshot']=='test'
    assert report['daily'][-1]['included']==1
    assert not app.report(**args,analyse=True)['running']
    # Even with forecasts a blocked track must never fall back to an estimate.
    monkeypatch.setattr('backend.services.route_optimizer.candidate_itineraries',lambda *_:[])
    assert fleet.evaluate(*next(iter(groups()[1].values())),field)['status']=='route'
