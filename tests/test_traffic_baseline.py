from datetime import timedelta

import numpy as np
import pytest
from shapely.geometry import Polygon

from backend.services import traffic_density, voyage_tracks
from backend.services.forecast_environment import utc_time
from backend.services.geospatial import LandMask
from backend.services.open_water_search import flank_candidates
from backend.services.route_optimizer import optimize_route


LAND = LandMask(Polygon([(85,19), (86,19), (86,20), (85,20)]))
WHEN = utc_time('2026-01-02T00:00:00Z')
PORTS = [{'id':key, 'name':key, 'latitude':12., 'longitude':lon} for key,lon in [('a',74.),('b',78.)]]


def test_refinement_requires_a_clear_shorter_connector_with_matching_traffic():
    line = [(10,74), (10,74.1), (10.12,74.2), (10,74.3), (10,74.4)]
    class Traffic:
        def __init__(self, direct):
            self.direct = direct
        def edge(self,a,b):
            return self.direct if a[0]==b[0]==10 else (1.,1.)
    for poor in ((1.01,1.), (1.,.9)):
        assert traffic_density.refine_connector(line,Traffic(poor),lambda a,b:False) == line
    good = Traffic((1.,1.))
    assert traffic_density.refine_connector(line,good,lambda a,b:True) == line
    result = traffic_density.refine_connector(line,good,lambda a,b:False)
    assert result[:2] == line[:2] and result[-2:] == line[-2:]
    assert all(lat==10 for lat,lon in result)


@pytest.fixture
def traffic_corridor():
    # A synthetic eastbound traffic corridor just north of a straight passage.
    cells = np.zeros((100, 160), dtype=np.uint32)
    cells[36:39] = 600
    return traffic_density.TrafficGrid(cells, 72.975, 14.025, .05)


def test_traffic_changes_only_estimated_geometry_and_keeps_detour_bounded(monkeypatch, traffic_corridor):
    def compare(data):
        monkeypatch.setattr(traffic_density, 'load_grid', lambda: data)
        return optimize_route(*PORTS, [], land=LAND, planned_at=WHEN, voyage_legs=[])
    plain = compare(None)
    result = compare(traffic_corridor)
    base = result['baseline']
    info = base['route_source']['traffic_density']
    assert info['used'] and info['connector_with_reports_pct'] > 50
    assert base['coordinates'] != plain['baseline']['coordinates']
    assert plain['baseline']['distance_nm'] < base['distance_nm'] <= plain['baseline']['distance_nm']*1.1001
    assert base['fuel_t'] == pytest.approx(base['distance_nm']/12, abs=.002)
    assert result['savings']['fuel_pct'] == 0
    assert not plain['baseline']['route_source']['traffic_density']['used']


def test_connector_shortcut_only_changes_candidates(monkeypatch, traffic_corridor):
    monkeypatch.setattr(traffic_density, 'load_grid', lambda: traffic_corridor)
    monkeypatch.setattr('backend.services.route_optimizer.RouteEnvironment.at', lambda self, lat, lon, planned_at: {
        'current_available':True, 'current_speed_ms':0, 'current_direction':0,
        'waves_available':True, 'wave_height':0, 'wave_direction':0,
        'wind_available':True, 'wind_speed_ms':0, 'wind_direction':0, 'complete_environment':True})
    corridors = []
    def load(path, land):
        corridors.append(path)
        return {'marine':[{'latitude':12, 'longitude':76}], 'weather':[], 'metadata':{}}
    def run(refine):
        monkeypatch.setattr(traffic_density, 'refine_connector', refine)
        return optimize_route(*PORTS, [], land=LAND, planned_at=WHEN, voyage_legs=[], forecast_loader=load)
    original = run(lambda points, *_: points)['baseline']
    result = run(lambda points, *_: points[:2] + points[-2:])
    line = original['coordinates']
    assert len(line) > 4
    assert corridors == [line, line]
    for key in ('coordinates', 'distance_nm', 'fuel_t', 'route_source'):
        assert result['baseline'][key] == original[key]
    assert result['optimization']['connector_shortcut_km'] > 0
    assert any(c['coordinates'] == line[:2] + line[-2:] for c in result['candidates'])
    assert result['optimized']['fuel_t'] < original['fuel_t']


def test_observations_need_both_port_calls_and_keep_the_gap_unobserved(monkeypatch):
    def fix(hours,lon,speed):
        return voyage_tracks.Fix(WHEN-timedelta(hours=24-hours), (12.,lon), speed, 'test fixture', 'cargo','test')
    data = [fix(0,74,0), fix(.5,74,0), fix(1,74.15,14), fix(1.5,74.30,14),
            fix(18,77.7,14), fix(18.5,77.85,14), fix(19,78,0), fix(19.5,78,0)]
    pieces = voyage_tracks.partial_passage({'test':data}, PORTS, *PORTS, WHEN, LAND)
    assert [(p['points'][0][1],p['points'][-1][1]) for p in pieces] == [(74,74.3),(77.7,78)]
    assert not voyage_tracks.partial_passage({'test':data[:-2]}, PORTS, *PORTS, WHEN, LAND)
    assert not voyage_tracks.partial_passage({'test':data}, PORTS, *reversed(PORTS), WHEN, LAND)
    monkeypatch.setattr('backend.services.route_optimizer.local_legs', lambda _: [])
    monkeypatch.setattr('backend.services.route_optimizer.local_ship_positions', lambda: {'test':data})
    monkeypatch.setattr('backend.services.route_optimizer.records', lambda _: PORTS)
    monkeypatch.setattr(traffic_density, 'load_grid', lambda: None)
    result = optimize_route(*PORTS, [], land=LAND, planned_at=WHEN)
    source = result['baseline']['route_source']
    assert source['type'] == 'estimated'
    assert [[tuple(p) for p in f['coordinates']] for f in source['recorded_fragments']] == [
        [p[::-1] for p in f['points']] for f in pieces]
    edges = list(zip(result['baseline']['coordinates'], result['baseline']['coordinates'][1:]))
    assert ([74.3,12.], [77.7,12.]) not in edges


def test_flank_search_keeps_the_fixed_lane_and_respects_obstructions():
    coords = {i:(12., 74+i/5) for i in range(16)}
    path = list(coords)
    parts = [path[:8],path[7:9],path[8:]]
    conditions = [{'distance_nm':300.,'fuel_t':25.,'current_available':True}]
    variants = list(flank_candidates(path, parts, {(7,8)}, coords, conditions,
                                     lambda a,b: max(a[0],b[0]) > 12.02))
    assert variants
    for lo, hi, points in variants:
        assert hi<=7 or lo>=8
        assert points[0] == coords[lo] and points[-1] == coords[hi]
        assert max(y for y,_ in points) <= 12.02
