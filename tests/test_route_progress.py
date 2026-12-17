"""Offshore endpoint connectivity and bounded excluded harbour approaches."""
import pytest
from shapely.geometry import LineString, Polygon

from backend.services.data_catalog import records
from backend.services.geospatial import LandMask, get_land_mask
from backend.services.route_optimizer import RouteUnavailable, optimize_route
from backend.services import shipping_lanes
from backend.services.port_access import PLANNING_APPROACHES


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
    assert result['baseline']['route_source']['routing_guidance'] == []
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
    source = result['baseline']['route_source']
    assert source['type'] == 'estimated' and source['legs'] == []
    mainland_role = 'destination' if return_voyage else 'origin'
    assert result['port_access'][mainland_role]['coordinates'] == pytest.approx([74.77155556, 12.91838889])
    guides = source['routing_guidance']
    assert [g['direction'] for g in guides] == (['westbound', 'northwestbound'] if return_voyage
                                                else ['southeastbound', 'eastbound'])
    assert all(g['source_url'].startswith('https://') for g in guides)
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
        edges = list(zip(candidate['coordinates'], candidate['coordinates'][1:]))
        for guide in guides:
            entry, exit_point = guide['coordinates']
            edge_index = edges.index((list(entry), list(exit_point)))
            scheme = next(s for s in (shipping_lanes.COASTAL, shipping_lanes.DONDRA) if s.name == guide['name'])
            assert all(not scheme.interior().intersects(LineString(edge)) for i, edge in enumerate(edges)
                       if i != edge_index)
    assert_land_clear(result, land)


def test_offshore_corridor_is_separate_and_requires_a_through_passage():
    scheme = shipping_lanes.OFFSHORE
    entry, exit_point = scheme.lane(True)
    delta = tuple(b-a for a,b in zip(entry, exit_point))
    before = tuple(a-d for a,d in zip(entry, delta))
    after = tuple(b+d for b,d in zip(exit_point, delta))
    assert shipping_lanes.matching_lanes([before, after]) == [(scheme, True)]
    assert shipping_lanes.matching_lanes([after, before]) == [(scheme, False)]
    assert shipping_lanes.matching_lanes([before, entry]) == []


def test_wider_coastline_buffer_discloses_the_offset_from_the_fairway():
    # Synthetic coast 1 km east of the published buoy. A 3 km clearance
    # requires moving the comparison endpoint offshore while staying in water.
    lat, lon = PLANNING_APPROACHES['mangaluru'][0]
    shore = lon + .01
    land = LandMask(Polygon([(shore,lat-1), (shore+1,lat-1), (shore+1,lat+1), (shore,lat+1)]), 3)
    origin = {'id':'mangaluru', 'latitude':lat, 'longitude':lon}
    end = {'id':'offshore', 'latitude':lat, 'longitude':lon-.3}
    result = optimize_route(origin, end, [], land=land, voyage_legs=[], planned_at=DEPARTURE)
    point = result['port_access']['origin']
    assert point['label'].startswith('Modelled offshore connection')
    assert point['source_url'] == PLANNING_APPROACHES['mangaluru'][2]
    assert point['coordinates'][0] < lon
    assert_land_clear(result, land)


def test_ambiguous_inland_pin_on_a_narrow_island_never_picks_a_side():
    land = LandMask(Polygon([(.99,-1),(1.01,-1),(1.01,1),(.99,1)]))
    with pytest.raises(RouteUnavailable, match='which waterway'):
        optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE)
