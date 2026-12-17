"""Same-speed voyage checks with declared synthetic forecasts, never live datasets."""
from datetime import timedelta

import pytest
from shapely.geometry import Polygon

from backend.services.forecast_environment import iso, utc_time
from backend.services.geospatial import LandMask
from backend.services.route_optimizer import RouteUnavailable, optimize_route


ORIGIN = {'id': 'test-a', 'latitude': 0, 'longitude': 0}
DESTINATION = {'id': 'test-b', 'latitude': 0, 'longitude': 1}
DEPARTURE = '2026-01-01T00:00:00Z'


@pytest.fixture
def land():
    return LandMask(Polygon([(8, 8), (9, 8), (9, 9), (8, 9)]))


def marine_forecast(hours=24, wave_heights=None, current_speed_ms=0, current_direction=90):
    return {'latitude': 0, 'longitude': .5, 'provenance': 'SYNTHETIC TEST FIXTURE',
            'hourly': {'time': [f'2026-01-01T{hour:02}:00' for hour in range(hours)],
                       'ocean_current_velocity': [current_speed_ms] * hours,
                       'ocean_current_direction': [current_direction] * hours,
                       'wave_height': wave_heights or [0] * hours,
                       'wave_direction': [90] * hours},
            'hourly_units': {'ocean_current_velocity': 'm/s'}}


def wind_forecast(hours=24):
    return {'latitude': 0, 'longitude': .5,
            'hourly': {'time': [f'2026-01-01T{hour:02}:00' for hour in range(hours)],
                       'wind_speed_10m': [0] * hours, 'wind_direction_10m': [90] * hours},
            'hourly_units': {'wind_speed_10m': 'm/s'}}


@pytest.mark.parametrize('seconds_used, expected_calls', [(8, 2), (60, 1)])
def test_detour_candidates_share_a_single_minute(monkeypatch, land, seconds_used, expected_calls):
    from types import SimpleNamespace
    from backend.services import route_optimizer

    now = 1000
    deadlines = []
    def try_detour(points, anchors, blocked, fuel, field, complete, deadline):
        nonlocal now
        deadlines.append(deadline)
        now += seconds_used
        return None

    clock = SimpleNamespace(monotonic=lambda: now, perf_counter=lambda: now)
    monkeypatch.setattr(route_optimizer, 'time', clock)
    monkeypatch.setattr(route_optimizer, 'optimize_offsets', try_detour)
    result = optimize_route(ORIGIN, DESTINATION, [marine_forecast()], weather=[wind_forecast()],
                            land=land, planned_at=DEPARTURE, voyage_legs=[])
    search = result['optimization']
    assert deadlines == [1060] * expected_calls
    assert search['offset_search_budget_seconds'] == 60
    assert search['timings']['offset_search_seconds'] == seconds_used * expected_calls
    assert ('The detour search reached its 60-second limit.' in search['single_arrival_limits']) == (seconds_used == 60)


def test_timing_is_separate_from_route_comparison_and_reported_at_12_knots(land, monkeypatch):
    from backend.agents.reporter import render_report
    # Compare forecast ages at the same instant, even if the two searches take seconds.
    # Marine and wind selection each look up the clock in their own module.
    def fixed_time(value=None):
        return utc_time(DEPARTURE if value is None else value)
    monkeypatch.setattr('backend.services.route_environment.utc_time', fixed_time)
    monkeypatch.setattr('backend.services.forecast_environment.utc_time', fixed_time)
    waves = [3]*6 + [0]*18
    params = dict(land=land, planned_at=DEPARTURE, speed_knots=12, weather=[wind_forecast()])
    original = optimize_route(ORIGIN, DESTINATION, [marine_forecast(wave_heights=waves)], **params)
    result = optimize_route(ORIGIN, DESTINATION, [marine_forecast(wave_heights=waves)],
                            departure_window_hours=24, **params)
    assert original['departure_window'] is None
    assert original['savings'] == result['savings']
    for name in ('baseline', 'optimized'):
        assert original[name] == result[name]
    extras = result['departure_window']
    assert extras['speed_knots'] == 12
    assert extras['options'][0]['combined_pct'] == result['savings']['fuel_pct']
    assert extras['best']['delay_hours'] == 6
    assert extras['best']['combined_pct'] > result['savings']['fuel_pct']
    assert extras['skipped_hours'] == [18, 24]
    assert all(slot['candidate_index'] in extras['candidate_indices'] for slot in extras['options'])
    html = render_report(dict(result,id='test',type='route'))
    assert 'Optional departure comparison' in html and 'Fuel used while waiting is excluded' in html


def test_currents_waves_and_wind_can_make_longer_route_cheaper_at_same_speed(monkeypatch, land):
    def synthetic_environment(self, lat, lon, planned_at):
        in_weather_band = abs(lat) < .15 and .2 < lon < .8
        following_current = 1.5 if lat >= .15 else 0
        when = utc_time(planned_at)
        return {'current_speed_ms': following_current, 'current_direction': 90,
                'wave_height': 4 if in_weather_band else 0, 'wave_direction': 90,
                'wind_speed_ms': 10 if in_weather_band else 0, 'wind_direction': 90,
                'complete_environment': True, 'current_available': True,
                'waves_available': True, 'wind_available': True,
                'forecast_status': 'AVAILABLE', 'wind_forecast_status': 'AVAILABLE',
                'observation_time': iso(when.replace(minute=0, second=0, microsecond=0)),
                'coverage_end': '2026-01-01T23:00:00Z'}

    monkeypatch.setattr('backend.services.route_optimizer.RouteEnvironment.at', synthetic_environment)
    result = optimize_route(ORIGIN, DESTINATION, [marine_forecast(current_speed_ms=1.5)], land=land, planned_at=DEPARTURE,
                            speed_knots=12, reference_fuel_tpd=20)
    baseline, optimized = result['baseline'], result['optimized']
    assert baseline['speed_knots'] == optimized['speed_knots'] == 12
    assert baseline['departure_time'] == optimized['departure_time'] == DEPARTURE
    assert optimized['distance_nm'] > baseline['distance_nm']
    assert optimized['fuel_t'] < baseline['fuel_t']
    assert optimized['mean_wave_height'] < baseline['mean_wave_height']
    assert optimized['mean_wind_speed_ms'] < baseline['mean_wind_speed_ms']
    assert optimized['mean_current_knots'] > baseline['mean_current_knots']
    assert result['savings']['fuel_pct'] > 5
    assert result['optimization']['same_speed'] is True
    assert result['optimization']['guaranteed_global_optimum'] is False
    for route in (baseline, optimized):
        effects = route['environment_effects']
        assert sum(effects[k] for k in ('calm_water_fuel_t', 'current_effect_t',
                                        'wave_effect_t', 'wind_effect_t')) == pytest.approx(route['fuel_t'], abs=.0008)
        assert sum(s['fuel_t'] for s in route['voyage_conditions']) == pytest.approx(route['fuel_t'], abs=.0005)
    assert result['savings']['fuel_t'] == pytest.approx(baseline['fuel_t'] - optimized['fuel_t'], abs=.0011)


def test_segment_forecasts_advance_with_actual_voyage_time(land):
    marine = marine_forecast(wave_heights=[0] + [3] * 23)
    result = optimize_route(ORIGIN, DESTINATION, [marine], land=land, planned_at=DEPARTURE,
                            weather=[wind_forecast()])
    for route in (result['baseline'], result['optimized']):
        elapsed = 0
        for segment in route['voyage_conditions']:
            expected = utc_time(DEPARTURE) + timedelta(hours=elapsed)
            assert abs((utc_time(segment['forecast_at']) - expected).total_seconds()) < .00001
            elapsed += segment['duration_hours']
        assert route['voyage_conditions'][0]['wave_height'] == 0
        assert max(s['wave_height'] for s in route['voyage_conditions']) == 3
        assert route['forecast']['observation_time_range'][0] < route['forecast']['observation_time_range'][-1]
        assert route['fuel_t'] > route['duration_hours']  # 24 t/day, plus waves.
        assert abs((utc_time(route['arrival_time']) - utc_time(DEPARTURE)).total_seconds() / 3600 - elapsed) < 1e-8
        assert route['current_coverage_pct'] == route['wave_coverage_pct'] == route['wind_coverage_pct'] == 100


def test_voyage_beyond_horizon_never_reuses_expired_conditions(land):
    # This forecast ends two hours into an approximately five-hour passage.
    marine = marine_forecast(hours=3, wave_heights=[2] * 3)
    result = optimize_route(ORIGIN, DESTINATION, [marine], land=land, planned_at=DEPARTURE,
                            weather=[wind_forecast(hours=3)])
    for route in (result['baseline'], result['optimized']):
        assert 0 < route['forecast_coverage_pct'] < 100
        assert 0 < route['wind_coverage_pct'] < 100
        stale = [s for s in route['voyage_conditions'] if s['forecast_status'] == 'EXPIRED']
        assert stale
        for segment in stale:
            assert utc_time(segment['forecast_at']) > utc_time('2026-01-01T02:00Z')
            assert segment['wave_height'] == 0
            assert segment['current_knots'] == 0
            assert segment['wind_speed_ms'] is None
            assert segment['wind_forecast_status'] == 'EXPIRED'
        assert route['forecast']['observation_time_range'][-1] <= '2026-01-01T02:00:00Z'
    assert result['evidence']['status'] == 'LIMITED'
    assert any('unavailable' in note.lower() for note in result['evidence']['notes'])


@pytest.mark.parametrize('complete_forecast', [False, True])
def test_calm_or_absent_environment_has_zero_route_savings(land, complete_forecast):
    result = optimize_route(ORIGIN, DESTINATION,
                            [marine_forecast()] if complete_forecast else [],
                            weather=[wind_forecast()] if complete_forecast else [],
                            land=land, planned_at=DEPARTURE)
    assert result['baseline']['coordinates'] == result['optimized']['coordinates']
    assert result['savings']['fuel_t'] == result['savings']['fuel_pct'] == result['savings']['co2_t'] == 0
    assert result['evidence']['status'] == ('SUPPORTED' if complete_forecast else 'INSUFFICIENT')
    assert any('calibration' in note for note in result['evidence']['notes'])


def test_current_preventing_course_progress_is_rejected_without_serializing_infinity(land):
    marine = marine_forecast(current_speed_ms=7, current_direction=270)
    with pytest.raises(RouteUnavailable, match='cannot be traversed'):
        optimize_route(ORIGIN, DESTINATION, [marine], land=land, planned_at=DEPARTURE)


def test_forecast_expiring_inside_one_edge_only_covers_supported_part(land):
    # About half an hour of sailing, but only the first ten minutes are covered.
    # The unsplit graph edge used to count all of this voyage as forecast-covered.
    times = ['2026-01-01T00:00', '2026-01-01T00:10']
    marine = marine_forecast(hours=2, wave_heights=[2, 2], current_speed_ms=1)
    weather = wind_forecast(hours=2)
    marine['hourly']['time'] = weather['hourly']['time'] = times
    destination = {**DESTINATION, 'longitude': .1}
    result = optimize_route(ORIGIN, destination, [marine], land=land,
                            planned_at=DEPARTURE, weather=[weather])
    horizon = utc_time('2026-01-01T00:10Z')
    for route in (result['baseline'], result['optimized']):
        assert utc_time(route['arrival_time']) > horizon
        assert 0 < route['current_coverage_pct'] < 100
        assert 0 < route['wave_coverage_pct'] < 100
        assert 0 < route['wind_coverage_pct'] < 100
        after_horizon = [s for s in route['voyage_conditions']
                         if utc_time(s['forecast_at']) > horizon]
        assert after_horizon
        assert all(s['forecast_status'] == 'EXPIRED' for s in after_horizon)
        assert all(s['wave_height'] == s['current_knots'] == 0 for s in after_horizon)
        assert all(s['wind_forecast_status'] == 'EXPIRED' for s in after_horizon)
        assert all(s['wind_speed_ms'] is None for s in after_horizon)
    assert result['evidence']['status'] == 'LIMITED'


def test_exact_half_hour_boundary_uses_new_hour_for_following_sailing(land):
    # A diagonal graph leg lasts longer than one hour. Its split at :30 must
    # not retain the earlier row merely because nearest-hour ties prefer it.
    marine = marine_forecast(wave_heights=[0] + [5] * 23)
    destination = {**DESTINATION, 'latitude': .2, 'longitude': .4}
    result = optimize_route(ORIGIN, destination, [marine], land=land, planned_at=DEPARTURE)
    boundary = utc_time('2026-01-01T00:30:00Z')
    for route in (result['baseline'], result['optimized']):
        assert route['voyage_conditions'][0]['wave_height'] == 0
        later = [s for s in route['voyage_conditions'] if utc_time(s['forecast_at']) >= boundary]
        assert later
        assert all(s['wave_height'] == 5 for s in later)
        before = [s for s in route['voyage_conditions'] if utc_time(s['forecast_at']) < boundary]
        assert sum(s['duration_hours'] for s in before) == pytest.approx(.5, abs=1e-8)


def test_close_ports_use_the_actual_land_clear_distance(land):
    destination = {**DESTINATION, 'longitude': .03}
    route = optimize_route(ORIGIN, destination, [], land=land, planned_at=DEPARTURE)
    assert route['baseline']['distance_nm'] == pytest.approx(1.80, abs=.02)
    assert route['baseline']['coordinates'][-1] == pytest.approx([.03, 0])


def test_one_dense_forecast_snapshot_is_used_for_every_assessed_route(land):
    calls = []
    def load(coordinates, coastline):
        calls.append(coordinates)
        assert coastline is land
        return {'marine': [marine_forecast(current_speed_ms=1)], 'weather': [wind_forecast()],
                'metadata': {'corridor_status': 'AVAILABLE', 'snapshot_id': 'same-fixed-data'}}
    result = optimize_route(ORIGIN, DESTINATION, [], land=land, planned_at=DEPARTURE, forecast_loader=load)
    assert len(calls) == 1
    assert calls[0] == result['baseline']['coordinates']
    assert result['forecast_data']['snapshot_id'] == 'same-fixed-data'
    assert result['forecast_data']['maximum_interpolation_radius_km'] == 100
    assert result['baseline']['speed_knots'] == result['optimized']['speed_knots']
    assert result['optimized']['fuel_t'] <= result['baseline']['fuel_t']
    assert result['uncertainty']['status'] == 'UNQUANTIFIED'
