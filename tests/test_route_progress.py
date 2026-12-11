"""Offshore endpoint connectivity and bounded excluded harbour approaches."""
import pytest
from shapely.geometry import LineString, Polygon

from backend.services.data_catalog import records
from backend.services.geospatial import LandMask, get_land_mask
from backend.services.route_optimizer import RouteUnavailable, optimize_route


DEPARTURE = '2026-11-13T00:00:00Z'
ORIGIN = {'id': 'a', 'name': 'Origin', 'latitude': 0, 'longitude': 0}
DESTINATION = {'id': 'b', 'name': 'River Port', 'latitude': 0, 'longitude': 1}


def assert_land_clear(result, land):
    for path in ('baseline', 'optimized'):
        coordinates = result[path]['coordinates']
        assert all(not land.intersects((a[1], a[0]), (b[1], b[0]))
                   for a, b in zip(coordinates, coordinates[1:]))
    assert result['baseline']['coordinates'][0] == result['optimized']['coordinates'][0]
    assert result['baseline']['coordinates'][-1] == result['optimized']['coordinates'][-1]


def test_isolated_harbour_cannot_jump_across_land():
    land = LandMask(Polygon([(.85,-.15),(1.15,-.15),(1.15,.15),(.85,.15)],
                            holes=[[(.97,-.03),(1.03,-.03),(1.03,.03),(.97,.03)]]))
    with pytest.raises(RouteUnavailable, match='land-clear|harbour side'):
        optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE)


def test_open_water_ports_retain_their_positions():
    land = LandMask(Polygon([(8,8),(9,8),(9,9),(8,9)]))
    result = optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE)
    assert result['port_access']['method'] == 'coastline_checked_approach'
    assert result['port_access']['warnings'] == []
    assert result['savings']['fuel_t'] == 0
    assert result['baseline']['coordinates'][-1] == pytest.approx([1,0])
    assert_land_clear(result, land)


@pytest.mark.parametrize('origin_id', ['mangaluru', 'kandla-1730088745'])
def test_regional_kolkata_routes_exclude_unresolved_river_approach(origin_id):
    ports = {p['id']: p for p in records('ports')}
    land = get_land_mask(1)
    if land is None or origin_id not in ports or 'kolkata' not in ports:
        pytest.skip('Regional port/coastline cache is not installed.')
    result = optimize_route(ports[origin_id], ports['kolkata'], [], land=land,
                            voyage_legs=[], speed_knots=12, planned_at=DEPARTURE)
    endpoint = result['port_access']['destination']
    assert endpoint['label'].startswith('Sandheads')
    assert endpoint['coordinates'] == pytest.approx([88.18680556,21.06666667])
    assert any('Kolkata' in note and 'excluded' in note for note in result['evidence']['notes'])
    assert_land_clear(result, land)


@pytest.mark.parametrize('return_voyage', [False, True])
def test_mangaluru_port_blair_uses_eastern_harbour_in_both_directions(return_voyage):
    ports = {p['id']: p for p in records('ports')}
    mainland, island = ports['mangaluru'], ports['port-blair-1730088743']
    origin, destination = (island, mainland) if return_voyage else (mainland, island)
    land = get_land_mask(1)
    result = optimize_route(origin, destination, [], land=land, voyage_legs=[], planned_at=DEPARTURE)
    role = 'origin' if return_voyage else 'destination'
    assert result['port_access'][role]['label'].startswith('N8')
    assert result['baseline']['route_source']['label'] == 'Estimated sea route'
    path = result['baseline']['coordinates']
    if return_voyage:
        path = path[::-1]
    assert path[-1] == pytest.approx([92.7765,11.676])
    assert path[-1][0] > island['longitude']
    assert any(lon > 92.55 and lat < 11.45 for lon, lat in path)
    # Cross the longitude of Dondra Head south of Sri Lanka, in each direction.
    south_of_sri_lanka = LineString([(80.6, 3), (80.6, 5.92)])
    for candidate in [result['baseline'], result['optimized'], *result['candidates']]:
        assert LineString(candidate['coordinates']).intersects(south_of_sri_lanka)
    assert_land_clear(result, land)


def test_ambiguous_inland_pin_on_a_narrow_island_never_picks_a_side():
    land = LandMask(Polygon([(.99,-1),(1.01,-1),(1.01,1),(.99,1)]))
    with pytest.raises(RouteUnavailable, match='which waterway'):
        optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE)
