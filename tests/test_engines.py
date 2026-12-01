"""Physical invariants and source-integrity checks, not snapshot tests of implementation."""
import math
import pytest
from shapely.geometry import Polygon
from backend.services.geospatial import haversine,angle_difference,LandMask,project
from backend.models.fuel_model import current_projection,segment_estimate
from backend.services.route_optimizer import optimize_route,nearest_environment
from backend.providers.aisstream import normalize_position
from backend.providers.marine_weather import normalized_current_speed

def test_course_wrap():
    assert angle_difference(359,2)==3
    assert angle_difference(2,359)==3
    assert angle_difference(90,270)==180

def test_geodesic_distance_and_projection():
    assert haversine((0,0),(0,1))==pytest.approx(111.195,rel=1e-4)
    assert haversine((12,74),(12,74))==0
    lat,lon=project(12,74,100,90)
    assert haversine((12,74),(lat,lon))==pytest.approx(100,rel=1e-8)

def test_land_intersection_detects_crossing_not_only_endpoints():
    mask=LandMask(Polygon([(1,-1),(2,-1),(2,1),(1,1)]))
    assert not mask.is_land(0,0)
    assert not mask.is_land(0,3)
    assert mask.intersects((0,0),(0,3))
    assert not mask.intersects((2,0),(2,3))

def test_current_projection_respects_direction_and_units():
    assert current_projection(1,90,90)==pytest.approx(1.94384449)
    assert current_projection(1,270,90)==pytest.approx(-1.94384449)
    assert current_projection(1,0,90)==pytest.approx(0,abs=1e-12)
    assert normalized_current_speed(3.6,'km/h')==pytest.approx(1)
    assert normalized_current_speed(1,'unknown') is None

def test_fuel_current_and_wave_monotonicity():
    calm=segment_estimate(120,90,12,24)
    assist=segment_estimate(120,90,12,24,{'current_speed_ms':1,'current_direction':90})
    opposing=segment_estimate(120,90,12,24,{'current_speed_ms':1,'current_direction':270})
    waves=segment_estimate(120,90,12,24,{'wave_height':3,'wave_direction':90})
    assert calm['duration_hours']==10 and calm['fuel_t']==10
    assert assist['fuel_t']<calm['fuel_t']<opposing['fuel_t']
    assert waves['fuel_t']>calm['fuel_t']
    assert calm['co2_t']==pytest.approx(31.14)

def test_graph_routes_around_obstacle_and_optimized_fuel_never_worse():
    mask=LandMask(Polygon([(.35,-.3),(.65,-.3),(.65,.3),(.35,.3)]))
    result=optimize_route({'id':'a','latitude':0,'longitude':0},{'id':'b','latitude':0,'longitude':1},[],land=mask,safety_buffer_km=0)
    for path in ('baseline','optimized'):
        coordinates=result[path]['coordinates']
        assert all(not mask.intersects((a[1],a[0]),(b[1],b[0])) for a,b in zip(coordinates,coordinates[1:]))
    assert result['optimized']['fuel_t']<=result['baseline']['fuel_t']+.001
    assert result['baseline']['distance_nm']>haversine((0,0),(0,1))/1.852
    assert result['optimized']['forecast_coverage_pct']==0

def test_far_away_weather_not_silently_reused():
    assert nearest_environment(12,74,[{'latitude':0,'longitude':0,'current_speed_ms':2}])=={}

@pytest.mark.parametrize('current_speed_ms', [0, 3])
def test_route_fuel_matches_burn_and_duration_without_extra_discount(monkeypatch, current_speed_ms):
    # A current corridor makes a longer passage genuinely cheaper. With no waves
    # and fixed speed through water, both routes must burn the same tonnes/hour.
    def environment(self, lat, lon, *args, **kwargs):
        return {'current_speed_ms': current_speed_ms if round(lat, 1) >= .2 else 0,
                'current_direction': 90, 'wave_height': 0,
                'wind_speed_ms': 0, 'wind_direction': 0, 'wind_available': True,
                'wind_forecast_status': 'AVAILABLE',
                'complete_environment': True, 'current_available': True,
                'waves_available': True, 'forecast_status': 'AVAILABLE'}

    monkeypatch.setattr('backend.services.route_optimizer.RouteEnvironment.at', environment)
    land = LandMask(Polygon([(8, 8), (9, 8), (9, 9), (8, 9)]))
    fuel_tpd = 20
    samples = [{'latitude': .2, 'longitude': .5, 'current_speed_ms': current_speed_ms,
                'current_direction': 90, 'wave_height': 0, 'timestamp': '2026-01-01T00:00Z',
                'provenance': 'SYNTHETIC TEST FIXTURE'}]
    result = optimize_route({'latitude': 0, 'longitude': 0},
                            {'latitude': 0, 'longitude': 1}, samples, land=land,
                            reference_fuel_tpd=fuel_tpd, planned_at='2026-01-01T00:00Z')
    for name in ('baseline', 'optimized'):
        route = result[name]
        # Allow for independently rounded fuel and voyage time in the response.
        assert route['fuel_t'] == pytest.approx(fuel_tpd / 24 * route['duration_hours'], abs=.001)
        assert route['co2_t'] == pytest.approx(route['fuel_t'] * 3.114, abs=.0021)

    if current_speed_ms:
        assert result['baseline']['coordinates'] != result['optimized']['coordinates']
        assert result['optimized']['distance_nm'] > result['baseline']['distance_nm']
        assert result['optimized']['fuel_t'] < result['baseline']['fuel_t']
        assert result['savings']['fuel_t'] == pytest.approx(
            fuel_tpd / 24 * (result['baseline']['duration_hours'] - result['optimized']['duration_hours']),
            abs=.002)
    else:
        assert result['baseline'] == result['optimized']
        assert result['savings']['fuel_t'] == 0
        assert result['savings']['co2_t'] == 0


def test_ais_sentinels_not_real_speed_or_heading():
    message={'MetaData':{'MMSI':123456789,'ShipName':' Test '},'Message':{'PositionReport':{'Latitude':12,'Longitude':74,'Sog':102.3,'Cog':360,'TrueHeading':511}}}
    item=normalize_position(message)
    assert item['speed'] is None and item['course'] is None and item['heading'] is None
    assert item['name']=='Test' and item['provenance']=='LIVE'
