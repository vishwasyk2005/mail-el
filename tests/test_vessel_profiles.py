from datetime import datetime, timezone
from dataclasses import replace

import pytest
from pydantic import ValidationError

from backend.schemas import RouteRequest
from backend.services.passage_fuel import PassageFuel
from backend.models.fuel_model import MS_TO_KNOTS
from backend.models.wave_resistance import added_resistance_n, _integrate
from backend.services.route_environment import RouteEnvironment
from backend.services.vessel_profiles import PROFILES


WHEN = datetime(2026, 1, 1, tzinfo=timezone.utc)
PORTS = {'origin_id': 'a', 'destination_id': 'b'}


@pytest.mark.parametrize('key, tonnes, area, co2', [
    ('chattanooga', 13, 429.25, 13 * 3.114),
    ('damia', 13.15, 275.64, 13.15 * 3.206),
    ('jinling-confidence', 17.6, 444.67, 17.5 * 3.114 + .1 * 3.206),
])
def test_profile_matches_published_daily_rate_at_12_knots(key, tonnes, area, co2):
    profile = PROFILES[key]
    req = RouteRequest(**PORTS, vessel_profile_id=key)
    assert req.reference_fuel_tpd == tonnes and req.speed_knots == 12
    fuel = PassageFuel(12, req.reference_fuel_tpd, WHEN, profile)
    assert fuel.settings['frontal_area_m2'] == area
    day = fuel.estimate(288, 0, {'wave_height':0, 'waves_available':True}, WHEN)
    assert day['duration_hours'] == 24
    assert day['wave_added_power_kw'] == 0 and day['waves_available']
    assert day['fuel_t'] == pytest.approx(tonnes)
    assert day['co2_t'] == pytest.approx(co2)


def test_weather_load_excludes_fixed_rate_and_preserves_actual_elapsed_time():
    fuel = PassageFuel(12, 13.15, WHEN, PROFILES['damia'])
    env = dict(wave_height=2, wave_period=8, wave_direction=0, current_speed_ms=1, current_direction=180)
    segment = fuel.estimate(288, 0, env, WHEN)
    days = segment['duration_hours']/24
    assert days > 1
    power = segment['wave_added_force_n']*(12/MS_TO_KNOTS)/.65/1000
    assert power == pytest.approx(segment['wave_added_power_kw'])
    extra_tpd = power*PROFILES['damia'].specific_fuel_g_kwh*24/1e6
    assert segment['fuel_t'] == pytest.approx(days*(11.4 + extra_tpd + 1.75))
    assert segment['fuel_t'] == pytest.approx(sum(segment[k] for k in
        ('calm_fuel_t', 'current_fuel_delta_t', 'wave_fuel_t', 'wind_fuel_t')))
    assert segment['co2_t'] == pytest.approx(segment['fuel_t']*3.206)


def test_rate_and_speed_are_bound_to_profile_only():
    for override in ({'vessel_profile_id':'unknown'}, {'speed_knots':13}, {'reference_fuel_tpd':21}):
        with pytest.raises(ValidationError):
            RouteRequest(**PORTS, **{'vessel_profile_id':'damia', **override})
    assert RouteRequest(**PORTS, speed_knots=17, reference_fuel_tpd=29).reference_fuel_tpd == 29


@pytest.mark.parametrize('key, length, beam, draft, rated, force', [
    ('chattanooga',143.2,22.6,8.3,8730,74986),
    ('damia',135,23.5,7.9,5450,118345),
    ('jinling-confidence',179.95,32,10.75,6100,152504),
])
def test_hull_particulars_and_spectral_integration(key, length, beam, draft, rated, force):
    profile = PROFILES[key]
    assert (profile.overall_m, profile.beam_m, profile.draft_m, profile.engine_mcr_kw) == (length,beam,draft,rated)
    hull = profile.wave_hull()
    speed = 12/MS_TO_KNOTS
    # Regression values are numerical references, not tank or trial measurements.
    head = added_resistance_n(hull, speed, 2, 8, 0)
    assert head == pytest.approx(force, rel=.001)
    assert added_resistance_n(hull, speed, 1, 8, 360) == pytest.approx(head/4)
    assert added_resistance_n(hull, speed, 2, 8, 180) < head
    assert added_resistance_n(hull, speed, 2, 12, 0) != pytest.approx(head)
    high_res = _integrate(hull, speed, [7.36], [37.5], n_freq=2048, n_dir=360)[0,0]
    assert added_resistance_n(hull, speed, 1, 7.36, -37.5) == pytest.approx(high_res, rel=.003)
    with pytest.raises(ValueError):
        replace(hull, block_coefficient=1.2)
    with pytest.raises(ValueError):
        replace(profile, engine_mcr_kw=100)


def test_missing_wave_inputs_and_excess_power_cannot_qualify():
    fuel = PassageFuel(12,13.15,WHEN,PROFILES['damia'])
    data = dict(wave_height=2, wave_direction=0, wave_period=8, waves_available=True,
                current_available=True, wind_available=True, complete_environment=True)
    for missing in ({'wave_period':None}, {'wave_direction':None}, {'wave_period':0}, {'wave_period':99}):
        result = fuel.estimate(12, 0, {**data, **missing}, WHEN)
        assert not result['environment_available'] and not result['waves_available']
        assert result['wave_added_force_n'] is None and result['uncertainty_allowance_t'] > 0
    extreme = fuel.estimate(12, 0, {**data, 'wave_height':6}, WHEN)
    assert extreme['engine_power_kw'] > 5450 and extreme['power_limited'] and not extreme['navigable']
    cross = fuel.estimate(12, 0, {**data,'current_speed_ms':1,'current_direction':90}, WHEN)
    assert 9 < cross['relative_wave_deg'] < 10


def test_hull_needs_joint_wave_sample_without_losing_nearby_currents():
    def sample(lon, height, period, current):
        return dict(latitude=0, longitude=lon, hourly=dict(time=['2026-01-01T00:00'],
            wave_height=[height], wave_period=[period], wave_direction=[90],
            ocean_current_velocity=[current], ocean_current_direction=[0]),
            hourly_units={'ocean_current_velocity':'m/s'})
    points = [sample(0, 1, None, 1),sample(.1,2,8,0)]
    field = RouteEnvironment(points, require_wave_parameters=True).at(0,0,WHEN)
    assert field['current_speed_ms'] == pytest.approx(1)
    assert (field['wave_height'],field['wave_period']) == pytest.approx((2,8))
    assert RouteEnvironment(points).at(0,0,WHEN)['wave_height'] == 1


def test_geometry_proposal_never_changes_the_fuel_evaluator():
    profile = PROFILES['chattanooga']
    fuel = PassageFuel(12, profile.reference_tpd, WHEN, profile)
    sea = dict(wave_height=2, wave_period=8, wave_direction=0, waves_available=True)
    before = fuel.estimate(12, 0, sea, WHEN)
    proposal = fuel.proposal_model().estimate(12, 0, sea, WHEN)
    assert proposal['wave_added_force_n'] is None
    assert before['wave_added_force_n'] > 0
    assert before['fuel_t'] != pytest.approx(proposal['fuel_t'])
    assert before == fuel.estimate(12, 0, sea, WHEN)


def test_fixed_speed_choice_can_depend_on_hull_response():
    # Synthetic tradeoff: a shorter stretch in head seas or a longer sheltered
    # stretch. Same forecasts, speed and options are offered to all three ships.
    sea = dict(wave_height=2, wave_period=6, wave_direction=0, waves_available=True)
    quiet = dict(wave_height=0, waves_available=True)
    choices = []
    for profile in PROFILES.values():
        fuel = PassageFuel(12, profile.reference_tpd, WHEN, profile)
        direct = fuel.estimate(100, 0, sea, WHEN)
        detour = fuel.estimate(126, 0, quiet, WHEN)
        assert direct['navigable'] and detour['navigable']
        choices.append(direct['fuel_t'] < detour['fuel_t'])
    assert any(choices) and not all(choices)


def test_comparison_shares_geometry_only_with_matching_passage_constraints():
    from backend.services.route_optimizer import VesselSearch, compare_searches
    paths = [('direct', 'north'), ('north', 'south'), ('other',)]
    searches = [VesselSearch(group, candidates, lambda pool: tuple(pool))
                for group,candidates in zip([('port A',), ('port A',), ('port B',)], paths)]
    common = ('direct','north','south')
    assert compare_searches(searches) == [common,common,('other',)]
