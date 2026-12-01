"""Displayed route averages describe valid voyage data and distinct current metrics."""
import pytest
from shapely.geometry import Polygon

from backend.models.fuel_model import MS_TO_KNOTS
from backend.services.geospatial import LandMask, haversine
from backend.services.route_optimizer import optimize_route


DEPARTURE = '2026-01-01T00:00:00Z'


def passage(speeds=(.2, .6, .6), periods=(4, 12, 12), direction=90, waves=(0, 0, 0)):
    times = ['2026-01-01T00:00', '2026-01-01T01:00', '2026-01-01T02:00']
    marine = {'latitude': 0, 'longitude': .1, 'provenance': 'SYNTHETIC TEST FIXTURE',
        'hourly_units': {'ocean_current_velocity': 'm/s'},
        'hourly': {'time': times, 'ocean_current_velocity': list(speeds),
                   'ocean_current_direction': [direction] * 3,
                   'wave_height': list(waves), 'wave_direction': [90] * 3,
                   'wave_period': list(periods)}}
    wind = {'latitude': 0, 'longitude': .1,
        'hourly_units': {'wind_speed_10m': 'm/s'},
        'hourly': {'time': times, 'wind_speed_10m': [0] * 3, 'wind_direction_10m': [0] * 3}}
    return optimize_route({'latitude': 0, 'longitude': 0}, {'latitude': 0, 'longitude': .2},
        [marine], weather=[wind], planned_at=DEPARTURE,
        land=LandMask(Polygon([(8, 8), (9, 8), (9, 9), (8, 9)])))


def test_new_metric_averages_weight_distance_not_hourly_samples():
    result = passage()
    # Nearest-hour selection changes at 00:30. The first half-hour covers more
    # than half the passage, so a simple mean of the two source values is wrong.
    total_distance = haversine((0, 0), (0, .2)) / 1.852
    first_distance = (12 + .2 * MS_TO_KNOTS) * .5
    later_distance = total_distance - first_distance
    expected_speed = (.2 * first_distance + .6 * later_distance) / total_distance
    expected_period = (4 * first_distance + 12 * later_distance) / total_distance
    for name in ('baseline', 'optimized'):
        path = result[name]
        assert path['mean_current_speed_ms'] == pytest.approx(expected_speed, abs=.0005)
        assert path['mean_wave_period'] == pytest.approx(expected_period, abs=.0005)
        assert path['mean_current_speed_ms'] != pytest.approx(.4, abs=.001)
        assert path['mean_wave_period'] != pytest.approx(8, abs=.01)
        assert {segment['current_speed_ms'] for segment in path['voyage_conditions']} == {.2, .6}
        assert {segment['wave_period'] for segment in path['voyage_conditions']} == {4, 12}


def test_current_magnitude_is_separate_from_help_along_the_ships_heading():
    # A north-flowing current crosses the eastward course. Its magnitude is 2 m/s,
    # while its projection along that course is zero.
    result = passage(speeds=(2, 2, 2), periods=(8, 8, 8), direction=0)
    for name in ('baseline', 'optimized'):
        path = result[name]
        assert path['mean_current_speed_ms'] == 2
        assert path['mean_current_knots'] == pytest.approx(0, abs=.001)
        assert path['mean_wave_period'] == 8


def test_missing_wave_period_is_excluded_instead_of_becoming_zero():
    result = passage(periods=(None, 12, 12))
    for name in ('baseline', 'optimized'):
        path = result[name]
        assert path['mean_wave_period'] == 12
        assert path['voyage_conditions'][0]['wave_period'] is None
        assert path['wave_coverage_pct'] == 100  # Wave-height availability unchanged.


def test_unavailable_current_and_waves_remain_null_in_summaries_and_segments():
    result = passage(speeds=(None, None, None), periods=(99, 99, 99), waves=(None, None, None))
    for name in ('baseline', 'optimized'):
        path = result[name]
        assert path['mean_current_speed_ms'] is None
        assert path['mean_current_knots'] is None
        assert path['mean_wave_period'] is None
        assert path['mean_wave_height'] is None
        assert all(segment['current_speed_ms'] is None and segment['wave_period'] is None
                   for segment in path['voyage_conditions'])
