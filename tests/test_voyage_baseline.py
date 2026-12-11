"""Declared synthetic observations exercise route selection; no test tracks ship with the app."""
from datetime import timedelta

import pytest
from shapely.geometry import Polygon

from backend.services import voyage_tracks as tracks
from backend.services.forecast_environment import utc_time
from backend.services.geospatial import LandMask
from backend.services.route_optimizer import optimize_route

WHEN = utc_time('2026-01-02T00:00:00Z')
LAND = LandMask(Polygon([(89, 20), (90, 20), (90, 21), (89, 21)]))
PORTS = [{'id': name, 'latitude': 12., 'longitude': lon}
         for name, lon in [('a', 74.), ('b', 74.3), ('c', 74.6)]]


def reports(points, start=0, kind='cargo'):
    return [tracks.Fix(WHEN - timedelta(days=1) + timedelta(minutes=start + i*30),
                       (lat, lon), speed, 'TEST observations', kind, 'Test vessel')
            for i, (lat, lon, speed) in enumerate(points)]


AB = [(12,74,0), (12,74,0), (12.08,74.15,12), (12,74.3,0), (12,74.3,0)]
BC = [(12,74.3,0), (12,74.3,0), (12.08,74.45,12), (12,74.6,0), (12,74.6,0)]
AC = [(12,74,0), (12,74,0), (12.08,74.17,12), (12.08,74.40,12), (12,74.6,0), (12,74.6,0)]


def selection(ships):
    legs = tracks.extract_legs(ships, PORTS, WHEN)
    return tracks.select_itinerary(legs, 'a', 'c', LAND, PORTS)


def test_direct_wins_then_same_ship_then_comparable_ships():
    ships = {'111111111':reports(AB), '222222222':reports(BC), '333333333':reports(AB+BC)}
    assert [leg.mmsi for leg,_ in selection(ships)] == ['333333333']*2
    ships['444444444'] = reports(AC)
    assert [leg.mmsi for leg,_ in selection(ships)] == ['444444444']
    del ships['444444444'], ships['333333333']
    assert [leg.mmsi for leg,_ in selection(ships)] == ['111111111','222222222']
    ships['222222222'] = reports(BC, kind='tanker')
    assert selection(ships) == []


@pytest.mark.parametrize('points, start', [(AC, -181*1440), (AC, 3*1440), (list(reversed(AC)),0)])
def test_expired_future_and_reverse_are_excluded(points, start):
    assert selection({'111111111':reports(points,start)}) == []


def test_gaps_and_tracks_crossing_land_are_excluded():
    fixes = reports(AC)
    fixes[3:] = reports(AC[3:], start=360)
    assert selection({'111111111':fixes}) == []
    island = LandMask(Polygon([(74.22,12.06),(74.28,12.06),(74.28,12.10),(74.22,12.10)]))
    legs = tracks.extract_legs({'111111111':reports(AC)}, PORTS, WHEN)
    assert tracks.select_itinerary(legs, 'a', 'c', island, PORTS) == []


@pytest.mark.parametrize('lon', [79.21, 79.55, 79.99])
def test_recorded_positions_either_side_of_shoals_are_not_a_cargo_itinerary(lon):
    ports = [{'id': 's', 'latitude': 8.88, 'longitude': lon},
             {'id': 'n', 'latitude': 9.36, 'longitude': lon}]
    points = [(8.88,lon,0), (8.88,lon,0), (9.12,lon,18), (9.36,lon,0), (9.36,lon,0)]
    legs = list(tracks.extract_legs({'111111111':reports(points)}, ports, WHEN))
    assert len(legs) == 1
    assert tracks.select_itinerary(legs, 's', 'n', LAND, ports) == []


def test_real_csv_reader_to_comparison_preserves_required_stops(tmp_path, monkeypatch):
    # Exercise the file loader and normal optimizer entry point using a temporary test archive.
    folder = tmp_path / 'raw' / 'vesselfinder'
    folder.mkdir(parents=True)
    fixes = reports(AB+BC)
    csv = 'MMSI,TIMESTAMP,LATITUDE,LONGITUDE,SPEED,TYPE,NAME\n'
    for f in fixes:
        csv += f'111111111,{f.time.isoformat()},{f.point[0]},{f.point[1]},{f.speed},70,Test vessel\n'
    (folder/'test.csv').write_text(csv)
    monkeypatch.setattr(tracks, 'DATA', tmp_path)
    monkeypatch.setattr(tracks, 'records', lambda _:PORTS)
    result = optimize_route(PORTS[0], PORTS[2], [], land=LAND, planned_at=WHEN, weather=[{}])
    source = result['baseline']['route_source']
    assert source['type'] == 'same_ship' and source['required_stops'] == ['b']
    assert source['label'] == 'Recorded voyage with stops'
    assert [74.15,12.08] in result['baseline']['coordinates']
    assert all([74.3,12.] in candidate['coordinates'] for candidate in result['candidates'])
    assert len(result['candidates']) > 1
    assert result['savings']['fuel_t'] == 0
    (folder/'test.csv').unlink()
    result = optimize_route(PORTS[0], PORTS[2], [], land=LAND, planned_at=WHEN)
    assert result['baseline']['route_source']['type'] == 'estimated'

def test_provider_download_is_atomic_and_keeps_actual_positions(tmp_path):
    import csv
    import httpx
    from scripts.fetch_voyage_track import fetch
    start = WHEN - timedelta(hours=12)
    observed = {'lat':12., 'lng':74., 'speed':0., 'time':start.isoformat()}
    def response(request):
        assert request.headers['x-api-key'] == 'example-key'
        return httpx.Response(200, json={'status':'success','data':[observed]})
    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        path, count = fetch('111111111', start, WHEN, 'example-key', tmp_path, client=client)
    assert count == 1
    with path.open() as stream:
        saved = list(csv.DictReader(stream))
    assert len(saved) == 1 and saved[0]['mmsi'] == '111111111'
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(403))) as client:
        with pytest.raises(httpx.HTTPStatusError):
            fetch('111111111', start, WHEN, 'example-key', tmp_path, client=client)
    assert path.exists()

def test_ais_subscription_covers_mainland_and_andaman_passage():
    from backend.providers.aisstream import INDIAN_PORT_BOUNDS
    for port_id in ('mangaluru', 'port-blair-1730088743'):
        port = next(p for p in tracks.records('ports') if p['id'] == port_id)
        assert any(south <= port['latitude'] <= north and west <= port['longitude'] <= east
                   for (south, west), (north, east) in INDIAN_PORT_BOUNDS)

def test_close_ship_on_far_side_of_peninsula_is_not_an_intermediate_port_call():
    land = LandMask(Polygon([(74.303,11.8),(74.307,11.8),(74.307,12.2),(74.303,12.2)]))
    # Both tracks stay west of the peninsula. The intermediate port is on the east.
    ports = [PORTS[0], {**PORTS[1], 'longitude': 74.31},
             {**PORTS[2], 'latitude': 12.15, 'longitude': 74.25}]
    bc = [(12,74.3,0),(12,74.3,0),(12.08,74.27,12),(12.15,74.25,0),(12.15,74.25,0)]
    legs = list(tracks.extract_legs({'111111111':reports(AB+bc)}, ports, WHEN))
    assert len(legs) == 2
    assert tracks.select_itinerary(legs, 'a', 'c', land, ports) == []
