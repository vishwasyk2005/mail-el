"""Declared synthetic observations exercise route selection; no test tracks ship with the app."""
from datetime import timedelta

import pytest
from shapely.geometry import Polygon

from backend.services import voyage_tracks as tracks
from backend.services import shipping_lanes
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


@pytest.mark.parametrize('refine', [False, True])
def test_highest_fuel_baseline_uses_the_final_shared_forecasts(monkeypatch, refine):
    # The older straight track burns more fuel in opposing waves. After a
    # forecast top-up clears the waves, the longer, newer track burns more.
    straight = [(12, lon, speed) for _, lon, speed in AC]
    ships = {'111111111':reports(straight), '222222222':reports(AC, start=180)}
    legs = list(tracks.extract_legs(ships, PORTS, WHEN))
    def conditions(self, lat, lon, planned_at):
        updated = self.marine.samples[0].get('updated', False)
        wave = 5 if not updated and 74.15 < lon < 74.5 and lat < 12.025 else 0
        wind_known = updated or not refine
        return {'current_available':True, 'current_speed_ms':0, 'current_direction':0,
                'waves_available':True, 'wave_height':wave, 'wave_direction':90,
                'wind_available':wind_known, 'wind_speed_ms':0 if wind_known else None,
                'wind_direction':0, 'complete_environment':wind_known}
    monkeypatch.setattr('backend.services.route_optimizer.RouteEnvironment.at', conditions)
    row = {'latitude':12, 'longitude':74}
    snapshots = []
    def load(paths, land):
        snapshots.append(paths)
        return {'marine':[row], 'weather':[], 'metadata':{'corridor_status':'AVAILABLE'}}
    def enrich(points, land, snapshot, **kwargs):
        return {**snapshot, 'marine':[{**row,'updated':True}]}
    result = optimize_route(PORTS[0], PORTS[2], [], land=LAND, planned_at=WHEN, voyage_legs=legs,
                            recorded_forecast_loader=load, forecast_enricher=enrich if refine else None)
    source = result['baseline']['route_source']
    assert len(snapshots) == 1 and len(snapshots[0]) == 2
    assert source['legs'][0]['mmsi'] == ('222222222' if refine else '111111111')
    assert source['selection'] == {'method':'highest_estimated_fuel', 'eligible_paths':2,
                                   'scored_paths':2, 'fully_covered_paths':2}
    assert result['optimization']['forecast_gap_repair']['attempts'] == int(refine)
    for leg in legs:
        single = optimize_route(PORTS[0], PORTS[2], [{**row, 'updated':refine}], land=LAND,
                                planned_at=WHEN, voyage_legs=[leg])
        assert result['baseline']['fuel_t'] >= single['baseline']['fuel_t']


def test_missing_wind_keeps_high_fuel_reference_but_prevents_savings(monkeypatch):
    straight = [(12, lon, speed) for _, lon, speed in AC]
    ships = {'111111111':reports(AC), '222222222':reports(straight, start=180)}
    legs = list(tracks.extract_legs(ships, PORTS, WHEN))
    def conditions(self, lat, lon, planned_at):
        known = lat < 12.025
        return {'current_available':True, 'current_speed_ms':0, 'current_direction':0,
                'waves_available':True, 'wave_height':0, 'wave_direction':0,
                'wind_available':known, 'wind_speed_ms':0 if known else None,
                'wind_direction':0, 'complete_environment':known}
    monkeypatch.setattr('backend.services.route_optimizer.RouteEnvironment.at', conditions)
    result = optimize_route(PORTS[0], PORTS[2], [{'latitude':12, 'longitude':74}],
                            land=LAND, planned_at=WHEN, voyage_legs=legs)
    source = result['baseline']['route_source']
    assert source['legs'][0]['mmsi'] == '111111111'
    assert source['selection']['fully_covered_paths'] == 1
    assert not result['evidence']['complete_comparison']
    assert result['savings']['fuel_pct'] == 0


def test_equal_fuel_uses_recent_arrival_only_as_tiebreaker():
    ships = {'111111111':reports(AC), '222222222':reports(AC, start=60)}
    legs = list(tracks.extract_legs(ships, PORTS, WHEN))
    result = optimize_route(PORTS[0], PORTS[2], [], land=LAND, planned_at=WHEN, voyage_legs=legs)
    source = result['baseline']['route_source']
    assert source['legs'][0]['mmsi'] == '222222222'
    assert source['selection']['fully_covered_paths'] == 0
    assert result['savings']['fuel_t'] == 0


def test_combined_candidates_keep_different_prefixes_that_share_a_final_leg():
    ships = {'111111111':reports(AB), '222222222':reports(AB, start=60), '333333333':reports(BC)}
    options = tracks.candidate_itineraries(tracks.extract_legs(ships, PORTS, WHEN), 'a','c', LAND, PORTS)
    assert {tuple(leg.mmsi for leg,_ in path) for path in options} == {
        ('111111111','333333333'), ('222222222','333333333')}


def test_direct_wins_then_same_ship_then_comparable_ships():
    ships = {'111111111':reports(AB), '222222222':reports(BC), '333333333':reports(AB+BC)}
    assert [leg.mmsi for leg,_ in selection(ships)] == ['333333333']*2
    ships['444444444'] = reports(AC)
    assert [leg.mmsi for leg,_ in selection(ships)] == ['444444444']
    del ships['444444444'], ships['333333333']
    assert [leg.mmsi for leg,_ in selection(ships)] == ['111111111','222222222']
    ships['222222222'] = reports(BC, kind='tanker')
    assert selection(ships) == []


@pytest.mark.parametrize(('ships', 'kind'), [
    ({'111111111':reports(AC)}, 'direct'),
    ({'111111111':reports(AB + BC)}, 'same_ship'),
    ({'111111111':reports(AB), '222222222':reports(BC)}, 'combined'),
])
def test_every_recorded_tier_bypasses_lane_selection(monkeypatch, ships, kind):
    def unexpected(_):
        pytest.fail('Published lanes must only be considered after all recorded tiers fail')
    monkeypatch.setattr(shipping_lanes, 'matching_lanes', unexpected)
    monkeypatch.setattr('backend.services.traffic_density.load_grid',
                        lambda: pytest.fail('A complete recorded itinerary must bypass traffic interpolation'))
    monkeypatch.setattr(tracks, 'records', lambda _: PORTS)
    legs = list(tracks.extract_legs(ships, PORTS, WHEN))
    result = optimize_route(PORTS[0], PORTS[2], [], land=LAND, planned_at=WHEN, voyage_legs=legs)
    assert result['baseline']['route_source']['type'] == kind
    assert 'routing_guidance' not in result['baseline']['route_source']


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
