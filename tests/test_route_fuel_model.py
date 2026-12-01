"""Physical invariants for course-keeping and the declared illustrative wind model."""
import math

import pytest

from backend.models.fuel_model import (
    CO2_T_PER_FUEL_T, MS_TO_KNOTS, WIND_MODEL_ASSUMPTIONS, segment_estimate,
)


def test_cubic_reference_speed_is_independent_of_requested_speed():
    cruise = segment_estimate(120, 90, 12, 24)
    slow = segment_estimate(120, 90, 6, 24)
    assert cruise['fuel_t'] == 10
    assert slow['duration_hours'] == 20
    assert slow['fuel_t'] == pytest.approx(2.5)
    # Operator reference burn can explicitly be calibrated at another cruise speed.
    calibrated = segment_estimate(120, 90, 6, 24, reference_speed=6)
    assert calibrated['fuel_t'] == 20


def test_cross_current_requires_course_keeping_and_reduces_ground_speed():
    calm = segment_estimate(120, 0)
    cross = segment_estimate(120, 0, environment={'current_speed_ms': 1, 'current_direction': 90})
    assert cross['current_knots'] == pytest.approx(0, abs=1e-12)
    assert cross['cross_current_knots'] == pytest.approx(MS_TO_KNOTS)
    assert cross['speed_over_ground'] == pytest.approx(math.sqrt(12**2 - MS_TO_KNOTS**2))
    assert cross['duration_hours'] > calm['duration_hours']
    assert cross['fuel_t'] > calm['fuel_t']


def test_impossible_currents_are_explicitly_non_navigable():
    for direction in (90, 180):
        result = segment_estimate(12, 0, environment={'current_speed_ms': 7, 'current_direction': direction})
        assert result['navigable'] is False
        assert result['speed_over_ground'] == 0
        assert math.isinf(result['fuel_t'])


def test_headwind_drag_increases_fuel_with_speed_and_respects_from_direction():
    calm = segment_estimate(120, 90)
    light = segment_estimate(120, 90, environment={'wind_speed_ms': 5, 'wind_direction': 90})
    strong = segment_estimate(120, 90, environment={'wind_speed_ms': 10, 'wind_direction': 90})
    following = segment_estimate(120, 90, environment={'wind_speed_ms': 10, 'wind_direction': 270})
    assert calm['fuel_t'] < light['fuel_t'] < strong['fuel_t']
    assert calm['duration_hours'] == strong['duration_hours']
    assert following['fuel_t'] == calm['fuel_t']
    assert following['wind_fuel_t'] == 0
    assert strong['wind_factor'] > 1
    assert strong['wind_added_power_kw'] > 0


def test_missing_wind_direction_does_not_invent_northerly_wind():
    calm = segment_estimate(120, 0)
    missing = segment_estimate(120, 0, environment={'wind_speed_ms': 15})
    zero = segment_estimate(120, 0, environment={'wind_speed_ms': 0})
    assert missing['fuel_t'] == zero['fuel_t'] == calm['fuel_t']
    assert missing['wind_apparent_speed_ms'] is None


def test_wind_model_rotates_with_ship_course_and_exposes_vessel_assumptions():
    north = segment_estimate(120, 0, environment={'wind_speed_ms': 10, 'wind_direction': 0})
    east = segment_estimate(120, 90, environment={'wind_speed_ms': 10, 'wind_direction': 90})
    assert east['fuel_t'] == pytest.approx(north['fuel_t'])
    no_windage = segment_estimate(120, 90, environment={'wind_speed_ms': 10, 'wind_direction': 90},
                                  frontal_area_m2=0)
    assert no_windage['fuel_t'] == 10
    assert 'calibration required' in WIND_MODEL_ASSUMPTIONS['model']


def test_fuel_effects_reconcile_exactly_and_co2_uses_same_total():
    environment = {'current_speed_ms': 1, 'current_direction': 45,
                   'wave_height': 2, 'wave_direction': 90,
                   'wind_speed_ms': 10, 'wind_direction': 90}
    first = segment_estimate(120, 90, environment=environment)
    second = segment_estimate(120, 90, environment=dict(environment))
    assert first == second
    assert first['fuel_t'] == pytest.approx(
        first['calm_fuel_t'] + first['current_fuel_delta_t'] + first['wave_fuel_t'] + first['wind_fuel_t'])
    assert first['co2_t'] == pytest.approx(first['fuel_t'] * CO2_T_PER_FUEL_T)
    assert first['current_fuel_delta_t'] < 0
    assert first['wave_fuel_t'] > 0 and first['wind_fuel_t'] > 0


@pytest.mark.parametrize('kwargs', [
    {'speed_knots': 0}, {'reference_fuel_tpd': -1}, {'distance_nm': -1},
    {'reference_speed': 0}, {'propulsive_efficiency': 0}, {'frontal_area_m2': -1},
])
def test_invalid_ship_parameters_are_rejected(kwargs):
    values = {'distance_nm': 120, 'heading': 90, **kwargs}
    with pytest.raises(ValueError):
        segment_estimate(**values)
