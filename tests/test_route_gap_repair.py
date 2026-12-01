"""Unknown conditions cannot create a fuel saving, even in tiny route gaps."""
from copy import deepcopy
from datetime import timedelta

import pytest
from shapely.geometry import Polygon

from backend.services.forecast_environment import iso, utc_time
from backend.services.geospatial import LandMask, haversine
from backend.services.route_optimizer import complete_forecasts, optimize_route, select_supported_run


def run(fuel, missing=False, gap_distance=1):
    return {'fuel_t': fuel, 'ranking_cost_t': fuel, 'segments': [
        {'distance_nm': 100, 'current_available': True, 'waves_available': True, 'wind_available': True},
        {'distance_nm': gap_distance, 'current_available': not missing,
         'waves_available': True, 'wind_available': True}]}


def test_cheap_uncovered_candidate_cannot_beat_covered_comparison():
    baseline, unknown, supported = run(100), run(20, missing=True), run(90)
    assert select_supported_run([baseline, unknown, supported]) is supported
    assert select_supported_run([baseline, unknown]) is baseline


def test_even_a_gap_rounding_to_100_percent_prevents_savings_and_support():
    candidate = run(50, missing=True, gap_distance=.000001)
    assert round(100 * 100 / (100 + .000001), 1) == 100.0
    assert not complete_forecasts(candidate)
    baseline = run(100)
    assert select_supported_run([baseline, candidate]) is baseline
    assert select_supported_run([candidate, run(30)]) is candidate


def test_evidence_is_limited_even_when_a_real_expiry_gap_rounds_to_100_percent():
    departure = utc_time('2026-01-01T00:00:00Z')
    duration = haversine((0, 0), (0, .1)) / 1.852 / 12
    horizon = departure + timedelta(hours=duration) - timedelta(microseconds=10)
    times = [iso(departure), iso(horizon)]
    sample = {'latitude': 0, 'longitude': .05,
        'hourly_units': {'ocean_current_velocity': 'm/s'},
        'hourly': {'time': times, 'ocean_current_velocity': [0, 0],
                   'ocean_current_direction': [90, 90], 'wave_height': [0, 0]}}
    wind = {'latitude': 0, 'longitude': .05, 'hourly_units': {'wind_speed_10m': 'm/s'},
            'hourly': {'time': times, 'wind_speed_10m': [0, 0], 'wind_direction_10m': [0, 0]}}
    result = optimize_route({'latitude': 0, 'longitude': 0}, {'latitude': 0, 'longitude': .1}, [sample],
        weather=[wind], planned_at=departure,
        land=LandMask(Polygon([(8, 8), (9, 8), (9, 9), (8, 9)])))
    assert result['evidence']['minimum_coverage_pct'] == 100.0
    assert result['evidence']['status'] == 'LIMITED'
    assert result['evidence']['complete_comparison'] is False
    assert result['baseline']['has_complete_forecasts'] is False
    assert result['savings']['fuel_t'] == 0


def synthetic_environment(self, lat, lon, planned_at):
    filled = self.marine.samples[0].get('filled', False)
    offshore = abs(lat) >= .15
    covered = filled or not offshore
    # The initial samples encourage an apparently cheap uncovered detour. The
    # added forecasts change both that detour AND the baseline's wave estimate.
    wave = (2 if offshore else 3 if filled else 5) if covered else None
    when = utc_time(planned_at)
    return {'current_speed_ms': 1.5 if offshore and covered else 0 if covered else None,
            'current_direction': 90 if covered else None,
            'wave_height': wave, 'wave_direction': 90 if covered else None,
            'wind_speed_ms': 0 if covered else None, 'wind_direction': 0 if covered else None,
            'complete_environment': covered, 'current_available': covered,
            'waves_available': covered, 'wind_available': covered,
            'forecast_status': 'AVAILABLE' if covered else 'UNAVAILABLE',
            'wind_forecast_status': 'AVAILABLE' if covered else 'UNAVAILABLE',
            'observation_time': iso(when), 'coverage_end': '2026-01-02T00:00:00Z'}


def calculate(monkeypatch, enricher=None, filled=False):
    monkeypatch.setattr('backend.services.route_optimizer.RouteEnvironment.at', synthetic_environment)
    samples = [{'latitude': 0, 'longitude': .5, 'current_speed_ms': 1.5, 'filled': filled,
                'timestamp': '2026-01-01T00:00:00Z', 'provenance': 'SYNTHETIC TEST FIXTURE'}]
    return optimize_route({'latitude': 0, 'longitude': 0}, {'latitude': 0, 'longitude': 1}, samples,
        land=LandMask(Polygon([(8, 8), (9, 8), (9, 9), (8, 9)])), planned_at='2026-01-01T00:00:00Z',
        speed_knots=12, reference_fuel_tpd=20, forecast_enricher=enricher)


def test_top_up_recalculates_baseline_and_candidates_with_one_shared_snapshot(monkeypatch):
    calls, originals = [], []
    def enrich(positions, land, snapshot, *, budget_seconds):
        calls.append((positions, budget_seconds))
        originals.append(deepcopy(snapshot))
        updated = deepcopy(snapshot)
        updated['marine'][0]['filled'] = True
        updated['metadata']['snapshot_id'] = 'expanded-common-data'
        return updated
    result = calculate(monkeypatch, enrich)
    assert len(calls) == 1 and 0 < calls[0][1] <= 20
    assert any(abs(lat) >= .15 for lon, lat in calls[0][0])
    assert originals[0]['marine'][0]['filled'] is False
    assert result['baseline']['mean_wave_height'] == 3  # Updated baseline too.
    assert result['baseline']['has_complete_forecasts'] and result['optimized']['has_complete_forecasts']
    assert result['evidence']['status'] == 'SUPPORTED'
    assert result['evidence']['complete_comparison'] is True
    assert result['savings']['fuel_t'] > 0
    assert result['forecast_data']['snapshot_id'] == 'expanded-common-data'
    assert result['baseline']['speed_knots'] == result['optimized']['speed_knots'] == 12
    for path in ('baseline', 'optimized'):
        assert all(s['current_available'] and s['waves_available'] and s['wind_available']
                   for s in result[path]['voyage_conditions'])


@pytest.mark.parametrize('raise_error', [False, True])
def test_unresolved_or_failed_top_up_keeps_baseline_and_cannot_invent_savings(monkeypatch, raise_error):
    calls = []
    def enrich(positions, land, snapshot, *, budget_seconds):
        calls.append(positions)
        if raise_error:
            raise RuntimeError('Forecast provider down')
        return snapshot
    result = calculate(monkeypatch, enrich)
    assert len(calls) == 1  # Unchanged positions do not trigger endless retries.
    assert result['baseline']['coordinates'] == result['optimized']['coordinates']
    assert result['savings']['fuel_t'] == result['savings']['fuel_pct'] == 0
    assert result['optimization']['forecast_gap_repair']['remaining_incomplete_candidates'] > 0
    assert any('excluded' in note for note in result['evidence']['notes'])
