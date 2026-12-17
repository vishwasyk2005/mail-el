"""Freshness, transactional downloads, corridor coverage and safe fallbacks."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

from backend.services.route_forecasts import RouteForecasts, corridor_points
from scripts.refresh_route_forecasts import write_atomic


def bundle(hours_old=0, speed=1):
    stamp = (datetime.now(timezone.utc) - timedelta(hours=hours_old)).isoformat()
    row = {'latitude': 0, 'longitude': 0, 'downloaded_at': stamp,
           'hourly': {'time': ['2026-11-13T00:00', '2026-11-20T00:00'],
                      'ocean_current_velocity': [speed, speed]}}
    return {'marine': [deepcopy(row)], 'weather': [deepcopy(row)], 'metadata': {'refreshed_at': stamp}}


def service(tmp_path, downloader):
    processed, cached = tmp_path / 'processed', tmp_path / 'cached'
    processed.mkdir()
    return RouteForecasts(processed, cached, downloader=downloader)


def test_stale_bundle_refreshes_once_and_active_snapshot_stays_unchanged(tmp_path):
    calls = []
    fresh = bundle(speed=2)
    def download(points, **kwargs):
        calls.append(points)
        return {key: fresh[key] for key in ('marine', 'weather')}, fresh['metadata']
    forecasts = service(tmp_path, download)
    original = bundle(hours_old=8)
    write_atomic(forecasts.processed / 'route_forecasts.json', original)
    active_mission = forecasts.snapshot()
    assert forecasts.status()['status'] == 'STALE'
    assert forecasts.refresh_regional()
    assert forecasts.status()['status'] == 'FRESH'
    assert not forecasts.refresh_regional()
    assert len(calls) == 1
    assert active_mission == original
    assert forecasts.snapshot()['marine'][0]['hourly']['ocean_current_velocity'] == [2, 2]


def test_failed_refresh_retains_bundle_and_throttles_retries(tmp_path):
    calls = []
    def download(*args, **kwargs):
        calls.append(1)
        raise RuntimeError('Second provider unavailable')
    forecasts = service(tmp_path, download)
    path = forecasts.processed / 'route_forecasts.json'
    write_atomic(path, bundle(hours_old=9))
    before = path.read_bytes()
    assert not forecasts.refresh_regional()
    assert not forecasts.refresh_regional()
    assert path.read_bytes() == before
    assert len(calls) == 1
    assert 'retained' in forecasts.status()['last_error']


def test_route_corridor_is_cached_and_returns_immutable_combined_snapshot(tmp_path):
    calls = []
    fresh = bundle(speed=3)
    def download(points, **kwargs):
        calls.append(points)
        return {key: fresh[key] for key in ('marine', 'weather')}, fresh['metadata']
    forecasts = service(tmp_path, download)
    original = bundle(hours_old=1)
    write_atomic(forecasts.processed / 'route_forecasts.json', original)
    coordinates = [[0, 0], [2, 0]]
    first = forecasts.for_corridor(coordinates)
    again = forecasts.for_corridor(coordinates)
    assert len(calls) == 1
    assert first == again
    assert first['metadata']['corridor_status'] == 'AVAILABLE'
    assert first['marine'][0]['hourly']['ocean_current_velocity'] == [3, 3]
    assert forecasts.snapshot() == original
    assert first['metadata']['snapshot_id']


def test_recorded_paths_use_one_shared_download_without_sampling_between_separate_tracks(tmp_path):
    calls = []
    fresh = bundle()
    def download(points, **kwargs):
        calls.append(points)
        return {key:fresh[key] for key in ('marine','weather')}, fresh['metadata']
    service_ = service(tmp_path, download)
    paths = [[[70,10],[71,10]], [[70,14],[71,14]]]
    snapshot = service_.for_recorded_paths(paths)
    service_.for_recorded_paths(paths[::-1])
    assert len(calls) == 1
    expected = set().union(*(corridor_points(path)[0] for path in paths))
    assert set(calls[0]) == expected
    assert snapshot['metadata']['corridor_status'] == 'AVAILABLE'


def test_failed_or_busy_corridor_download_keeps_regional_data(tmp_path):
    def download(*args, **kwargs):
        raise RuntimeError('Provider down')
    forecasts = service(tmp_path, download)
    original = bundle()
    write_atomic(forecasts.processed / 'route_forecasts.json', original)
    failed = forecasts.for_corridor([[0, 0], [1, 0]])
    assert failed['marine'] == original['marine']
    assert failed['metadata']['corridor_status'] == 'UNAVAILABLE'
    assert 'failed' in failed['metadata']['note']
    forecasts._download_lock.acquire()
    try:
        busy = forecasts.for_corridor([[0, 0], [2, 0]])
    finally:
        forecasts._download_lock.release()
    assert busy['marine'] == original['marine']
    assert 'in progress' in busy['metadata']['note']


def test_failed_corridor_refresh_retains_older_detail_with_explicit_age(tmp_path):
    calls = []
    older = bundle(hours_old=8, speed=3)
    def download(*args, **kwargs):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError('Provider down')
        return {key: older[key] for key in ('marine', 'weather')}, older['metadata']
    forecasts = service(tmp_path, download)
    write_atomic(forecasts.processed / 'route_forecasts.json', bundle(hours_old=10))
    coordinates = [[0, 0], [2, 0]]
    forecasts.for_corridor(coordinates)
    forecasts._corridor_attempts.clear()  # Simulate passing the retry interval.
    fallback = forecasts.for_corridor(coordinates)
    assert fallback['marine'][0]['hourly']['ocean_current_velocity'] == [3, 3]
    assert fallback['metadata']['status'] == 'STALE'
    assert fallback['metadata']['corridor_status'] == 'AVAILABLE'
    assert fallback['metadata']['corridor_download_fresh'] is False
    assert 'failed' in fallback['metadata']['note']
    forecasts.for_corridor(coordinates)
    assert len(calls) == 2  # Failed requests are not hammered on every retry.


def test_fresh_download_age_is_separate_from_future_forecast_valid_time(tmp_path):
    forecasts = service(tmp_path, lambda *a, **k: None)
    original = bundle(hours_old=12)
    # A distant forecast horizon must never label an old download fresh.
    write_atomic(forecasts.processed / 'route_forecasts.json', original)
    assert forecasts.status()['status'] == 'STALE'
    original['marine'][0].pop('downloaded_at')
    write_atomic(forecasts.processed / 'route_forecasts.json', original)
    assert forecasts.status()['status'] == 'UNKNOWN'


def test_corridor_follows_sea_path_samples_both_sides_and_bounds_api_work():
    class Land:
        def is_land(self, lat, lon):
            return lat > .1
    points, spacing = corridor_points([[0, 0], [1, 0], [1, -1]], Land())
    assert spacing == 35
    assert len(points) > 10
    assert all(lat <= .1 for lat, lon in points)
    assert any(lat < -.1 and lon > .9 for lat, lon in points)
    assert any(abs(lon - 1) > .1 for lat, lon in points if lat < -.5)
    long, spacing = corridor_points([[0, 0], [40, 0]], max_points=60)
    assert len(long) <= 60
    assert spacing > 35
    assert len(long) == len(set(long))
