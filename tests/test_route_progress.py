"""Offshore endpoint connectivity and bounded excluded harbour approaches."""
import pytest
from shapely.geometry import Polygon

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


def test_isolated_harbour_cell_uses_connected_offshore_point_without_land_connector():
    # A small water hole surrounds the nearest destination grid node but has
    # no land-clear connection to the open sea. The excluded approach is explicit.
    land = LandMask(Polygon([(.85, -.15), (1.15, -.15), (1.15, .15), (.85, .15)],
                            holes=[[(.97, -.03), (1.03, -.03), (1.03, .03), (.97, .03)]]))
    result = optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE)
    assert result['port_access']['method'] == 'connected_offshore_fallback'
    assert result['port_access']['maximum_offshore_distance_km'] == 150
    assert result['port_access']['harbour_approaches_included'] is False
    assert 10 < result['port_access']['destination_offshore_distance_km'] < 30
    assert any('River Port' in note and 'excluded from reported distance, time, fuel and CO2' in note
               for note in result['evidence']['notes'])
    assert any('River Port' in note for note in result['assumptions'])
    # The sea route stops outside the island; no fake approach crosses its land.
    assert result['baseline']['coordinates'][-1] != [1, 0]
    assert_land_clear(result, land)


def test_connected_existing_route_retains_nearest_endpoint_mode():
    land = LandMask(Polygon([(8, 8), (9, 8), (9, 9), (8, 9)]))
    result = optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE)
    assert result['port_access']['method'] == 'nearest_offshore'
    assert result['port_access']['maximum_offshore_distance_km'] == 80
    assert result['port_access']['warnings'] == []
    assert result['savings']['fuel_t'] == 0
    assert_land_clear(result, land)


def test_fallback_does_not_select_arbitrarily_distant_offshore_points():
    # No open-sea node is within150km of this lake/river destination. The
    # fallback must reject it rather than manufacture a distant coastal route.
    land = LandMask(Polygon([(1.3, -1.6), (4.7, -1.6), (4.7, 1.6), (1.3, 1.6)],
                            holes=[[(2.97, -.03), (3.03, -.03), (3.03, .03), (2.97, .03)]]))
    destination = {**DESTINATION, 'longitude': 3}
    with pytest.raises(RouteUnavailable, match='150 km'):
        optimize_route(ORIGIN, destination, [], land=land, planned_at=DEPARTURE)


@pytest.mark.parametrize('origin_id', ['mangaluru', 'kandla-1730088745'])
def test_regional_kolkata_routes_exclude_unresolved_river_approach(origin_id):
    ports = {p['id']: p for p in records('ports')}
    land = get_land_mask(1)
    if land is None or origin_id not in ports or 'kolkata' not in ports:
        pytest.skip('Regional port/coastline cache is not installed.')
    result = optimize_route(ports[origin_id], ports['kolkata'], [], land=land,
                            speed_knots=12, planned_at=DEPARTURE)
    assert result['port_access']['method'] == 'connected_offshore_fallback'
    assert 80 < result['port_access']['destination_offshore_distance_km'] <= 150
    assert any('Kolkata' in note and 'excluded' in note for note in result['evidence']['notes'])
    assert_land_clear(result, land)
