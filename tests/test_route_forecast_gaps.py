"""Direct gap downloads retain all already loaded voyage forecast overlays."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from backend.services.route_environment import RouteEnvironment
from backend.services.route_forecasts import RouteForecasts


def forecasts_at(points, hours_old=0, wave=1):
    stamp = (datetime.now(timezone.utc) - timedelta(hours=hours_old)).isoformat()
    marine, weather = [], []
    for lat, lon in points:
        common = {'latitude': lat, 'longitude': lon, 'downloaded_at': stamp}
        marine.append({**common, 'hourly_units': {'ocean_current_velocity': 'm/s'},
            'hourly': {'time': ['2026-01-01T00:00', '2026-01-01T01:00'],
                       'ocean_current_velocity': [1, 1], 'ocean_current_direction': [90, 90],
                       'wave_height': [wave, wave], 'wave_direction': [270, 270]}})
        weather.append({**common, 'hourly_units': {'wind_speed_10m': 'm/s'},
            'hourly': {'time': ['2026-01-01T00:00', '2026-01-01T01:00'],
                       'wind_speed_10m': [4, 4], 'wind_direction_10m': [270, 270]}})
    return {'marine': marine, 'weather': weather}, {'refreshed_at': stamp}


def original_snapshot():
    collected, _ = forecasts_at([(1, 2), (3, 4)], hours_old=1)
    return {**collected, 'metadata': {'corridor_status': 'AVAILABLE', 'corridor_samples': 42,
        'target_spacing_km': 35, 'maximum_interpolation_radius_km': 100,
        'snapshot_id': 'original-route-data', 'note': 'Original route snapshot.'}}


def service(tmp_path, downloader):
    return RouteForecasts(processed=tmp_path / 'processed', cached=tmp_path / 'cached', downloader=downloader)


def test_gap_download_keeps_original_baseline_and_candidate_overlays(tmp_path):
    calls = []
    def download(points, **kwargs):
        calls.append((list(points), kwargs))
        return forecasts_at(points)
    provider = service(tmp_path, download)
    original = original_snapshot()
    before = deepcopy(original)
    result = provider.fill_gaps([[20, 10]], None, original, budget_seconds=12)
    assert original == before
    for kind in ('marine', 'weather'):
        assert {(row['latitude'], row['longitude']) for row in result[kind]} == {(1, 2), (3, 4), (10, 20)}
    assert result['metadata']['corridor_samples'] == 42
    assert result['metadata']['maximum_interpolation_radius_km'] == 100
    assert result['metadata']['note'] == 'Original route snapshot.'
    assert result['metadata']['snapshot_id'] != before['metadata']['snapshot_id']
    assert result['metadata']['gap_refinement']['status'] == 'AVAILABLE'
    assert calls[0][0] == [(10.0, 20.0)]
    assert calls[0][1]['budget_seconds'] == 12


def test_unordered_gap_clusters_are_queried_directly_and_cached_independently_of_order(tmp_path):
    calls = []
    def download(points, **kwargs):
        calls.append(list(points))
        return forecasts_at(points)
    class Land:
        def is_land(self, lat, lon):
            return lon == 3
    provider = service(tmp_path, download)
    positions = [[2, 1], [3, 1], [101, 20], [100, 20], [2, 1], [float('nan'), 1]]
    original = original_snapshot()
    first = provider.fill_gaps(positions, Land(), original)
    again = provider.fill_gaps(list(reversed(positions)), Land(), original)
    assert calls == [[(1.0, 2.0), (20.0, 100.0), (20.0, 101.0)]]
    # In particular, there are no invented intermediate locations between these
    # distant clusters, as would occur if they were treated as a polyline.
    assert first['metadata']['gap_refinement']['cached'] is False
    assert again['metadata']['gap_refinement']['cached'] is True
    assert first['metadata']['snapshot_id'] == again['metadata']['snapshot_id']


def test_gap_location_cap_preserves_a_spread_and_only_uses_supplied_positions(tmp_path):
    calls = []
    def download(points, **kwargs):
        calls.append(list(points))
        return forecasts_at(points)
    positions = [[i / 10, 0] for i in range(250)]
    result = service(tmp_path, download).fill_gaps(positions, None, original_snapshot())
    queried = calls[0]
    assert len(queried) == 120
    assert set(queried) <= {(lat, lon) for lon, lat in positions}
    assert queried[0] == (0, 0) and queried[-1] == (0, 24.9)
    refinement = result['metadata']['gap_refinement']
    assert refinement['position_cap_reached'] is True
    assert refinement['requested_positions'] == 250 and refinement['queried_positions'] == 120


def test_download_failure_and_busy_service_keep_the_supplied_snapshot(tmp_path):
    calls = []
    def download(*args, **kwargs):
        calls.append(1)
        raise RuntimeError('Provider unavailable')
    provider = service(tmp_path, download)
    original = original_snapshot()
    failed = provider.fill_gaps([[20, 10]], None, original)
    retried = provider.fill_gaps([[20, 10]], None, original)
    assert calls == [1]
    for result in (failed, retried):
        assert result['marine'] == original['marine']
        assert result['weather'] == original['weather']
        assert result['metadata']['corridor_samples'] == 42
        assert result['metadata']['gap_refinement']['status'] == 'UNAVAILABLE'
    assert 'retained' in failed['metadata']['note']
    provider._download_lock.acquire()
    try:
        busy = provider.fill_gaps([[21, 10]], None, original)
    finally:
        provider._download_lock.release()
    assert busy['marine'] == original['marine']
    assert 'in progress' in busy['metadata']['note']


def test_expired_or_null_top_up_values_are_not_replaced_with_old_conditions(tmp_path):
    def download(points, **kwargs):
        return forecasts_at(points, wave=None)
    original = original_snapshot()
    result = service(tmp_path, download).fill_gaps([[2, 1]], None, original)
    field = RouteEnvironment(result['marine'], result['weather'], max_distance_km=100)
    missing = field.at(1, 2, '2026-01-01T00:00Z')
    assert missing['wave_height'] is None
    assert not missing['waves_available']
    expired = field.at(1, 2, '2026-01-01T01:00:01Z')
    assert expired['current_speed_ms'] is expired['wave_height'] is expired['wind_speed_ms'] is None
    assert expired['forecast_status'] == expired['wind_forecast_status'] == 'EXPIRED'


def test_no_eligible_locations_or_no_time_budget_does_not_start_a_download(tmp_path):
    calls = []
    def download(*args, **kwargs):
        calls.append(1)
        return forecasts_at([(0, 0)])
    provider = service(tmp_path, download)
    empty = provider.fill_gaps([], None, original_snapshot())
    no_time = provider.fill_gaps([[20, 10]], None, original_snapshot(), budget_seconds=0)
    assert calls == []
    assert empty['metadata']['gap_refinement']['queried_positions'] == 0
    assert no_time['metadata']['gap_refinement']['status'] == 'UNAVAILABLE'
    assert 'budget' in no_time['metadata']['note']
