"""Refresh forecast bundles and obtain denser data around an actual sea passage.

Only complete downloads are published. A route owns one immutable bundle for
all candidates; failed downloads never replace good cached conditions.
"""
import asyncio
import hashlib
import json
import logging
import math
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from functools import lru_cache

import httpx

from backend import config
from backend.services.forecast_environment import utc_time, iso
from backend.services.forecast_models import model_summary
from backend.services.geospatial import haversine, bearing, EARTH_KM
from scripts.refresh_route_forecasts import download_points, write_atomic, update_catalog_metadata

logger = logging.getLogger(__name__)


@lru_cache(maxsize=8)
def _load(path, identity):
    return json.loads(path.read_text(encoding='utf-8'))


def _read(path, fallback):
    try:
        stat = path.stat()
        return _load(path, (stat.st_mtime_ns, stat.st_size, stat.st_ino))
    except (OSError, ValueError):
        return fallback


def _age(timestamp, now):
    if not timestamp:
        return None
    try:
        return max(0, (now - utc_time(timestamp)).total_seconds() / 3600)
    except (ValueError, TypeError, OverflowError):
        return None


def _move(point, direction, distance_km):
    phi, lam, angle = map(math.radians, (*point, direction))
    arc = distance_km / EARTH_KM
    lat = math.asin(math.sin(phi) * math.cos(arc) + math.cos(phi) * math.sin(arc) * math.cos(angle))
    lon = lam + math.atan2(math.sin(angle) * math.sin(arc) * math.cos(phi),
                           math.cos(arc) - math.sin(phi) * math.sin(lat))
    return math.degrees(lat), (math.degrees(lon) + 180) % 360 - 180


def corridor_points(coordinates, land=None, spacing_km=35, width_km=40, max_points=240):
    """Sample the connected sea path and both sides, without querying land.

    Coordinates are GeoJSON [lon, lat]. Long passages increase spacing to stay
    within the public API budget; the actual spacing is included in the result.
    """
    path = [(float(lat), float(lon)) for lon, lat in coordinates]
    legs = [(a, b, haversine(a, b)) for a, b in zip(path, path[1:])]
    length = sum(distance for _, _, distance in legs)
    spacing = max(spacing_km, length / max(1, max_points // 3 - 1))
    targets = [min(i * spacing, length) for i in range(math.ceil(length / spacing) + 1)]
    points, leg, passed = [], 0, 0.0
    for target in targets:
        while leg < len(legs) - 1 and passed + legs[leg][2] < target:
            passed += legs[leg][2]
            leg += 1
        if not legs:
            break
        a, b, distance = legs[leg]
        direction = bearing(a, b)
        center = _move(a, direction, max(0, min(distance, target - passed)))
        for point in (center, _move(center, direction - 90, width_km), _move(center, direction + 90, width_km)):
            point = tuple(round(value, 3) for value in point)
            if land is None or not land.is_land(*point):
                points.append(point)
    return list(dict.fromkeys(points))[:max_points], round(spacing, 1)


def merge_samples(regional, corridor):
    """For duplicate provider grid cells, keep the most recently downloaded row."""
    rows = {}
    for row in regional + corridor:
        key = (row.get('latitude'), row.get('longitude'))
        old = rows.get(key)
        if old is None or str(row.get('downloaded_at') or '') >= str(old.get('downloaded_at') or ''):
            rows[key] = row
    return list(rows.values())


class RouteForecasts:
    def __init__(self, processed=None, cached=None, refresh_hours=6, enabled=True, downloader=download_points):
        self.processed = processed or config.PROCESSED
        self.cached = cached or config.CACHED / 'route_forecasts'
        self.refresh_hours = refresh_hours
        self.enabled = enabled
        self.downloader = downloader
        self._download_lock = threading.Lock()
        self._stopped = threading.Event()
        self._last_attempt = None
        self._last_error = None
        self._regional_error = None
        self._corridor_attempts = OrderedDict()
        self._retry_after = 0.

    def snapshot(self):
        bundle = _read(self.processed / 'route_forecasts.json', {})
        if not bundle.get('marine') or not bundle.get('weather'):
            bundle = {name: _read(self.processed / f'{name}.json', []) for name in ('marine', 'weather')}
            bundle['metadata'] = {}
        # Never mutate these records: active missions retain their original data.
        return bundle

    def status(self, bundle=None):
        bundle = bundle or self.snapshot()
        now = datetime.now(timezone.utc)
        stamps = [row.get('downloaded_at') for kind in ('marine', 'weather') for row in bundle[kind]]
        known = [stamp for stamp in stamps if stamp]
        oldest = min(known) if known else None
        age = _age(oldest, now)
        missing_age = len(known) != len(stamps) or not stamps
        state = 'UNKNOWN' if age is None or missing_age else 'STALE' if age >= self.refresh_hours else 'FRESH'
        return {'status': state, 'automatic_refresh': self.enabled, 'refresh_interval_hours': self.refresh_hours,
                'oldest_download_at': oldest, 'download_age_hours': round(age, 2) if age is not None else None,
                'last_attempt_at': self._last_attempt, 'last_error': self._last_error,
                'refreshing': self._download_lock.locked(),
                'model_selection': 'Open-Meteo Best Match; download time is not the model run time',
                'uncertainty': 'Forecast and fuel prediction errors have not been measured for these voyages.'}

    def refresh_regional(self):
        bundle = self.snapshot()
        if not self.enabled or time.monotonic() < self._retry_after or self.status(bundle)['status'] == 'FRESH':
            return False
        now = datetime.now(timezone.utc)
        if self._last_attempt and _age(self._last_attempt, now) < .25:
            return False  # Retry failed refreshes after 15 minutes, not every poll.
        if not self._download_lock.acquire(blocking=False):
            return False
        try:
            self._last_attempt = iso(now)
            points = list(dict.fromkeys((row.get('requested_latitude', row['latitude']),
                                         row.get('requested_longitude', row['longitude'])) for row in bundle['marine']))
            if not points:
                raise RuntimeError('No regional forecast sampling locations are configured')
            collected, metadata = self.downloader(points, batch_size=40, budget_seconds=45, cancelled=self._stopped.is_set)
            if self._stopped.is_set():
                return False
            write_atomic(self.processed / 'route_forecasts.json', {**collected, 'metadata': metadata})
            for kind, rows in collected.items():
                write_atomic(self.processed / f'{kind}.json', rows)
            # Catalog bookkeeping cannot invalidate an already valid bundle.
            if self.processed == config.PROCESSED:
                try:
                    update_catalog_metadata(collected, metadata)
                    write_atomic(config.ROOT / '.run' / 'route-forecast-refresh.json', metadata)
                except (OSError, ValueError, RuntimeError):
                    logger.exception('Forecasts refreshed; catalog metadata update failed')
            self._last_error = self._regional_error = None
            return True
        except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
            self._respect_rate_limit(exc)
            self._last_error = self._regional_error = f'Regional refresh failed ({type(exc).__name__}); previous forecasts retained.'
            logger.warning(self._last_error)
            return False
        finally:
            self._download_lock.release()

    def _respect_rate_limit(self, exc):
        if not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code != 429:
            return
        value = exc.response.headers.get('Retry-After', '')
        try:
            seconds = int(value)
        except ValueError:
            from email.utils import parsedate_to_datetime
            try:
                seconds = (parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds()
            except (ValueError,TypeError,OverflowError):
                seconds = 60
        self._retry_after = time.monotonic() + max(1, seconds)

    def _download_overlay(self, points, budget_seconds):
        kwargs = dict(batch_size=40, budget_seconds=budget_seconds, cancelled=self._stopped.is_set)
        if self.downloader is not download_points:
            return self.downloader(points, **kwargs)
        started = time.monotonic()
        try:
            return self.downloader(points, multi_model=True, **kwargs)
        except (httpx.HTTPError, RuntimeError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code != 400:
                raise
            remaining = budget_seconds - (time.monotonic()-started)
            if remaining < 5 or self._stopped.is_set():
                raise
            # A model may be unavailable. Keep the full route query, without
            # retrying throttled requests or filling missing fields with zero.
            kwargs['budget_seconds'] = remaining
            rows, metadata = self.downloader(points, **kwargs)
            return rows, {**metadata, 'model_fallback': True}

    def _point_overlay(self, points, *, budget_seconds, context='Detailed route'):
        """Reuse or atomically download one bounded set of query locations."""
        signature = hashlib.sha256(json.dumps(points, separators=(',', ':')).encode()).hexdigest()[:24]
        path = self.cached / f'{signature}.json'
        overlay = _read(path, {})
        now = datetime.now(timezone.utc)
        stamp = (overlay.get('metadata') or {}).get('refreshed_at')
        fresh = _age(stamp, now)
        cached = bool(fresh is not None and fresh < self.refresh_hours and overlay.get('marine') and overlay.get('weather'))
        if self.enabled and self.downloader is download_points and not overlay.get('metadata', {}).get('model_summary'):
            cached = False
        downloaded = False
        note = None
        last_attempt = self._corridor_attempts.get(signature)
        cooling_down = last_attempt is not None and _age(last_attempt, now) < .25
        if not cached and cooling_down:
            note = f'{context} forecast refresh is waiting to retry after a recent failure; using saved forecasts.'
        if not cached and time.monotonic() < self._retry_after:
            cooling_down = True
            note = 'Forecast provider rate limit reached. Using saved data within its forecast horizon.'
        if not cached and budget_seconds <= 0:
            note = f'{context} forecast download time budget is exhausted; previous forecasts retained.'
        if not cached and not cooling_down and self.enabled and points and budget_seconds > 0:
            if self._download_lock.acquire(blocking=False):
                try:
                    self._corridor_attempts[signature] = iso(now)
                    self._corridor_attempts.move_to_end(signature)
                    if len(self._corridor_attempts) > 24:
                        self._corridor_attempts.popitem(last=False)
                    collected, metadata = self._download_overlay(points, budget_seconds)
                    overlay = {**collected, 'metadata': metadata}
                    write_atomic(path, overlay)
                    cached = True
                    downloaded = True
                    self._last_error = self._regional_error
                except (httpx.HTTPError, OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                    self._respect_rate_limit(exc)
                    note = f'{context} forecast download failed ({type(exc).__name__}); previous forecasts retained.'
                    self._last_error = note
                finally:
                    self._download_lock.release()
            else:
                note = 'Forecast refresh already in progress; using the saved forecast snapshot for this calculation.'
        available = bool(overlay.get('marine') and overlay.get('weather'))
        if overlay.get('metadata', {}).get('model_fallback'):
            note = (note+' ' if note else '')+'The multi-model request was unavailable. The route uses Open-Meteo Best Match.'
        if not cached:
            # An older successful detailed download is still useful within its
            # valid forecast horizon. Keep it, label its age, and let the same
            # strict per-field expiry checks govern both compared passages.
            if not available:
                overlay = {}
            note = note or f'{context} forecasts are unavailable; saved sampling may miss local conditions.'
        return {'overlay': overlay, 'fresh': cached, 'available': available,
                'cache_reused': available and not downloaded, 'note': note}

    def for_corridor(self, coordinates, land=None):
        points, spacing = corridor_points(coordinates, land)
        return self._corridor_snapshot(points, spacing)

    def for_recorded_paths(self, paths, land=None):
        if len(paths) == 1:
            return self.for_corridor(paths[0], land)
        # Sample each actual track independently. Concatenating them would
        # create fictitious legs from one arrival back to the next departure.
        locations = set()
        spacing = 0
        for path in paths:
            points, path_spacing = corridor_points(path, land)
            locations.update(points)
            spacing = max(spacing, path_spacing)
        points = sorted(locations)
        if len(points) > 240:
            points = [points[round(i * (len(points) - 1) / 239)] for i in range(240)]
        return self._corridor_snapshot(points, spacing)

    def _corridor_snapshot(self, points, spacing):
        bundle = self.snapshot()
        loaded = self._point_overlay(points, budget_seconds=45)
        overlay, note = loaded['overlay'], loaded['note']
        combined = {kind: merge_samples(bundle[kind], overlay.get(kind, [])) for kind in ('marine', 'weather')}
        metadata = {**self.status(combined), 'corridor_status': 'AVAILABLE' if loaded['available'] else 'UNAVAILABLE',
                    'corridor_download_fresh': loaded['fresh'],
                    'corridor_samples': len(overlay.get('marine', [])), 'target_spacing_km': spacing,
                    'corridor_width_each_side_km': 40, 'note': note,
                    'snapshot_id': hashlib.sha256(json.dumps(combined, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:20]}
        summary = model_summary(combined)
        if summary:
            metadata.update(model_summary=summary, model_selection='Explicit route models with regional Best Match support')
        return {**combined, 'metadata': metadata}

    def fill_gaps(self, coordinates, land, snapshot, *, budget_seconds=20):
        """Query uncovered positions directly, without connecting separate gaps.

        The caller supplies independent GeoJSON [lon, lat] locations, not a
        continuous polyline. Keep all existing baseline/candidate overlays and
        let the voyage evaluator decide whether newly obtained fields are valid
        at each segment time. A download never extends forecast validity.
        """
        positions = set()
        for coordinate in coordinates:
            try:
                lon, lat = map(float, coordinate)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(lat) or not math.isfinite(lon) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
                continue
            if land is None or not land.is_land(lat, lon):
                positions.add((lat, lon))
        points = sorted(positions)
        eligible = len(points)
        if eligible > 120:
            # Preserve a spread across all supplied locations instead of taking
            # the first cluster and leaving later uncovered sections unqueried.
            points = [points[round(i * (eligible - 1) / 119)] for i in range(120)]
        if points:
            loaded = self._point_overlay(points, budget_seconds=budget_seconds, context='Uncovered-section')
        else:
            loaded = {'overlay': {}, 'fresh': False, 'available': False, 'cache_reused': False,
                      'note': 'No uncovered ocean locations were available for an additional forecast query; previous forecasts retained.'}
        combined = {kind: merge_samples(snapshot.get(kind, []), loaded['overlay'].get(kind, []))
                    for kind in ('marine', 'weather')}
        metadata = {**snapshot.get('metadata', {})}
        notes = [note for note in (metadata.get('note'), loaded['note']) if note]
        metadata['note'] = ' '.join(dict.fromkeys(notes)) or None
        metadata['gap_refinement'] = {
            'status': 'AVAILABLE' if loaded['available'] else 'UNAVAILABLE',
            'requested_positions': len(coordinates), 'eligible_positions': eligible,
            'queried_positions': len(points), 'position_cap_reached': eligible > 120,
            'cached': loaded['cache_reused'], 'download_fresh': loaded['fresh'],
            'budget_seconds': budget_seconds, 'note': loaded['note'],
        }
        metadata['snapshot_id'] = hashlib.sha256(json.dumps(combined, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:20]
        summary = model_summary(combined)
        if summary:
            metadata.update(model_summary=summary, model_selection='Explicit route models with regional Best Match support')
        return {**combined, 'metadata': metadata}

    async def run(self):
        self._stopped.clear()
        from backend.services.fleet_forecasts import archive_regional
        if self.processed == config.PROCESSED:
            await asyncio.to_thread(archive_regional, self)
        try:
            while True:
                updated = await asyncio.to_thread(self.refresh_regional)
                if updated and self.processed == config.PROCESSED:
                    await asyncio.to_thread(archive_regional, self)
                await asyncio.sleep(60)
        finally:
            self._stopped.set()

    def stop(self):
        self._stopped.set()
