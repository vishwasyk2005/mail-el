"""Actual field availability, vector interpolation, units, and forecast boundaries."""
from copy import deepcopy
import json
import math

import pytest

from backend.services.route_environment import RouteEnvironment, select_wind_forecast


def marine(lon=0, speed=1, direction=90, wave=1):
    return {'latitude': 0, 'longitude': lon, 'timestamp': '2020-01-01T00:00Z',
            'current_speed_ms': 99, 'wave_height': 99,
            'hourly_units': {'ocean_current_velocity': 'm/s'},
            'hourly': {'time': ['2026-01-01T00:00', '2026-01-01T01:00', '2026-01-01T02:00'],
                       'ocean_current_velocity': [speed] * 3, 'ocean_current_direction': [direction] * 3,
                       'wave_height': [wave] * 3, 'wave_direction': [270] * 3, 'wave_period': [7] * 3}}


def wind(lon=0, speed=3.6, direction=90, unit='km/h'):
    return {'latitude': 0, 'longitude': lon,
            'hourly_units': {'wind_speed_10m': unit},
            'hourly': {'time': ['2026-01-01T00:00', '2026-01-01T01:00', '2026-01-01T02:00'],
                       'wind_speed_10m': [speed] * 3, 'wind_direction_10m': [direction] * 3}}


def test_spatial_field_skips_null_location_and_uses_valid_nearby_conditions():
    missing = marine(speed=None, wave=None)
    valid = marine(lon=1, speed=2, wave=3)
    original = deepcopy([missing, valid])
    field = RouteEnvironment([missing, valid], [wind(lon=1)])
    environment = field.at(0, 0, '2026-01-01T01:00Z')
    assert environment['current_speed_ms'] == pytest.approx(2)
    assert environment['wave_height'] == 3
    assert environment['wind_speed_ms'] == pytest.approx(1)
    assert environment['complete_environment'] is True
    assert 110 < environment['sample_distance_km'] < 112
    assert [missing, valid] == original


def test_vector_interpolation_wraps_north_instead_of_pointing_south():
    field = RouteEnvironment([marine(-1, direction=350), marine(1, direction=10)],
                             [wind(-1, direction=350), wind(1, direction=10)])
    environment = field.at(0, 0, '2026-01-01T01:00Z')
    assert environment['current_speed_ms'] == pytest.approx(math.cos(math.radians(10)))
    assert min(environment['current_direction'], 360 - environment['current_direction']) < 1e-8
    assert min(environment['wind_direction'], 360 - environment['wind_direction']) < 1e-8
    assert environment['wind_speed_ms'] == pytest.approx(math.cos(math.radians(10)))


def test_field_time_cache_does_not_extend_coverage_past_last_hour():
    field = RouteEnvironment([marine()], [wind()])
    assert field.at(0, 0, '2026-01-01T02:00Z')['complete_environment']
    expired = field.at(0, 0, '2026-01-01T02:00:01Z')
    assert expired['forecast_status'] == expired['wind_forecast_status'] == 'EXPIRED'
    assert expired['current_speed_ms'] is expired['wave_height'] is expired['wind_speed_ms'] is None
    assert not expired['complete_environment'] and not expired['wind_available']
    assert expired['observation_time'] is None
    early = field.at(0, 0, '2025-12-31T23:59:59Z')
    assert early['forecast_status'] == early['wind_forecast_status'] == 'NOT_YET_AVAILABLE'


def test_field_reselects_hour_and_does_not_fill_hourly_nulls_with_old_values():
    sample = marine()
    sample['hourly']['ocean_current_velocity'] = [1, 2, None]
    field = RouteEnvironment([sample])
    assert field.at(0, 0, '2026-01-01T00:00Z')['current_speed_ms'] == pytest.approx(1)
    assert field.at(0, 0, '2026-01-01T01:00Z')['current_speed_ms'] == pytest.approx(2)
    missing = field.at(0, 0, '2026-01-01T02:00Z')
    assert missing['current_speed_ms'] is None
    assert missing['wave_height'] == 1
    assert missing['forecast_status'] == 'PARTIAL'


def test_samples_outside_spatial_radius_do_not_supply_conditions():
    result = RouteEnvironment([marine(lon=4)], [wind(lon=4)], max_distance_km=300).at(0, 0, '2026-01-01T01:00Z')
    assert result['forecast_status'] == result['wind_forecast_status'] == 'UNAVAILABLE'
    assert result['sample_distance_km'] is None
    assert not result['current_available'] and not result['waves_available'] and not result['wind_available']


def test_snapshot_field_exposes_actual_three_hour_validity_and_expires():
    from backend.services.forecast_environment import select_forecast
    sample = {'latitude': 0, 'longitude': 0, 'timestamp': '2026-01-01T00:00Z',
              'current_speed_ms': 1, 'current_direction': 90, 'wave_height': 1}
    wind_sample = {'latitude': 0, 'longitude': 0, 'timestamp': '2026-01-01T00:00Z',
                   'wind_speed_ms': 2, 'wind_direction': 90}
    field = RouteEnvironment([sample], [wind_sample])
    selected = field.at(0, 0, '2026-01-01T03:00Z')
    assert selected['complete_environment'] and selected['wind_available']
    assert selected['coverage_start'] == '2025-12-31T21:00:00Z'
    assert selected['coverage_end'] == '2026-01-01T03:00:00Z'
    assert select_forecast(sample, '2026-01-01T01:00Z')['coverage_end'] == '2026-01-01T00:00:00Z'
    expired = field.at(0, 0, '2026-01-01T03:00:01Z')
    assert expired['forecast_status'] == expired['wind_forecast_status'] == 'EXPIRED'
    assert expired['current_speed_ms'] is expired['wave_height'] is expired['wind_speed_ms'] is None


@pytest.mark.parametrize('unit,value,expected', [('m/s', 1, 1), ('km/h', 3.6, 1), ('kn', 1, .514444), ('unknown', 1, None)])
def test_wind_speed_units_and_missing_direction_are_explicit(unit, value, expected):
    selected = select_wind_forecast(wind(speed=value, unit=unit), '2026-01-01T01:00Z')
    assert selected['wind_speed_ms'] == pytest.approx(expected) if expected is not None else selected['wind_speed_ms'] is None
    sample = wind()
    sample['hourly']['wind_direction_10m'][1] = None
    assert not select_wind_forecast(sample, '2026-01-01T01:00Z')['wind_available']


def test_hourly_wind_never_falls_back_to_snapshot_when_expired_or_null():
    sample = wind()
    sample.update(timestamp='2026-01-01T03:00Z', wind_speed_ms=99, wind_direction=90)
    assert select_wind_forecast(sample, '2026-01-01T03:00Z')['wind_speed_ms'] is None
    sample['hourly']['wind_speed_10m'][1] = None
    assert select_wind_forecast(sample, '2026-01-01T01:00Z')['wind_speed_ms'] is None


def test_hourly_normalization_is_cached_without_rounding_time_boundaries(monkeypatch):
    from backend.services import route_environment
    calls = []
    original = route_environment.select_forecast
    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(route_environment, 'select_forecast', counted)
    field = RouteEnvironment([marine()])
    for second in range(60):
        field.at(0, 0, f'2026-01-01T01:00:{second:02}Z')
    assert len(calls) == 1
    field.at(0, 0, '2026-01-01T02:00:01Z')
    assert len(calls) == 2


def test_refresh_outage_retains_both_existing_caches(monkeypatch, tmp_path):
    from scripts import refresh_route_forecasts
    marine_path, weather_path = tmp_path / 'marine.json', tmp_path / 'weather.json'
    marine_path.write_text(json.dumps([marine()]))
    weather_path.write_text(json.dumps([wind()]))
    before = (marine_path.read_bytes(), weather_path.read_bytes())
    monkeypatch.setattr(refresh_route_forecasts, 'PROCESSED', tmp_path)
    def unavailable(*args, **kwargs):
        raise RuntimeError('Provider outage')
    monkeypatch.setattr(refresh_route_forecasts, 'fetch_batch', unavailable)
    with pytest.raises(RuntimeError, match='Provider outage'):
        refresh_route_forecasts.refresh()
    assert (marine_path.read_bytes(), weather_path.read_bytes()) == before


def test_successful_refresh_updates_only_forecast_metadata_and_preserves_raw_history(monkeypatch, tmp_path):
    import yaml
    from scripts import refresh_route_forecasts
    root = tmp_path
    processed = root / 'data' / 'processed'
    processed.mkdir(parents=True)
    (root / 'data' / 'metadata').mkdir()
    entries = [{'id': name, 'records': 999, 'raw_file': [f'historical-{name}.json'],
                'date_downloaded': '2020-01-01', 'provider': 'Original provider'}
               for name in ('marine', 'weather')]
    unrelated = {'id': 'unrelated', 'records': 42, 'description': 'Preserve this exactly'}
    catalog = {'generated_at': 'historical', 'datasets': entries + [unrelated]}
    (root / 'data' / 'catalog.json').write_text(json.dumps(catalog))
    (root / 'data' / 'catalog.yaml').write_text(yaml.safe_dump(catalog, sort_keys=False))
    (root / 'data' / 'metadata' / 'sources.json').write_text(json.dumps({e['id']: e for e in catalog['datasets']}))
    collected = {'marine': [marine()], 'weather': [wind()]}
    for kind, rows in collected.items():
        rows[0].update(downloaded_at='2026-01-01T00:30Z', requested_forecast_days=10)
        (processed / f'{kind}.json').write_text(json.dumps(rows))
    metadata = {'refreshed_at': '2026-01-01T00:30Z', 'datasets': {
        kind: {'source_url': f'https://example.test/{kind}', 'coverage_start': '2026-01-01T00:00',
               'coverage_end': '2026-01-01T02:00'} for kind in collected}}
    monkeypatch.setattr(refresh_route_forecasts, 'ROOT', root)
    monkeypatch.setattr(refresh_route_forecasts, 'PROCESSED', processed)
    refresh_route_forecasts.update_catalog_metadata(collected, metadata)
    # A second refresh must not overwrite historical provenance with refreshed data.
    refresh_route_forecasts.update_catalog_metadata(collected, metadata)
    updated = json.loads((root / 'data' / 'catalog.json').read_text())
    assert updated == yaml.safe_load((root / 'data' / 'catalog.yaml').read_text())
    assert updated['generated_at'] == 'historical'
    assert updated['datasets'][-1] == unrelated
    sources = json.loads((root / 'data' / 'metadata' / 'sources.json').read_text())
    assert sources['unrelated'] == unrelated
    for entry in updated['datasets'][:2]:
        assert entry['records'] == 1 and entry['forecast_hours'] == 3
        assert entry['date_downloaded'] == '2026-01-01T00:30Z'
        assert entry['historical_date_downloaded'] == '2020-01-01'
        assert entry['historical_raw_file'] == [f"historical-{entry['id']}.json"]
        assert entry['raw_file'] == [] and entry['provider'] == 'Original provider'
        assert entry == sources[entry['id']]
