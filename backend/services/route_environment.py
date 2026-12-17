"""Spatially interpolate valid model forecasts without inventing missing observations.

Open-Meteo currents point towards their bearing; waves and wind report the
direction they come from. Interpolation is in vectors for directional fields.
"""
from bisect import bisect_left
from backend.models.wave_resistance import usable_waves
from collections import OrderedDict
from datetime import timedelta
import math

from scipy.spatial import cKDTree

from backend.services.forecast_environment import SPEED_FACTORS, numeric, select_forecast, utc_time, iso
from backend.services.geospatial import EARTH_KM, haversine


def _time(value):
    try:
        return utc_time(value) if value else None
    except (ValueError, TypeError, OverflowError):
        return None


def _selected_time(sample, requested, indexed_times=None):
    times = indexed_times if indexed_times is not None else [
        (i, _time(t)) for i, t in enumerate((sample.get('hourly') or {}).get('time', []))]
    times = [(i, t) for i, t in times if t is not None]
    if times:
        first, last = min(t for _, t in times), max(t for _, t in times)
        if requested < first or requested > last:
            return None, None, first, last, 'NOT_YET_AVAILABLE' if requested < first else 'EXPIRED'
        index, chosen = min(times, key=lambda pair: (abs((pair[1] - requested).total_seconds()), pair[1]))
        return index, chosen, first, last, None
    timestamp = _time(sample.get('timestamp'))
    if (sample.get('hourly') or {}).get('time') or timestamp is None:
        return None, None, None, None, 'UNAVAILABLE'
    offset = (requested - timestamp).total_seconds() / 3600
    status = ('EXPIRED' if offset > 0 else 'NOT_YET_AVAILABLE') if abs(offset) > 3 else None
    return None, timestamp, timestamp, timestamp, status


def select_wind_forecast(sample, planned_at=None, *, evaluated_at=None, _indexed_times=None):
    """Select observed model wind at valid time; hourly nulls and expiry stay absent."""
    requested = utc_time(planned_at)
    now = utc_time(evaluated_at)
    index, selected, first, last, status = _selected_time(sample, requested, _indexed_times)
    result = {'wind_speed_ms': None, 'wind_direction': None, 'wind_available': False,
              'forecast_status': status or 'MISSING_VALUES', 'requested_time': iso(requested),
              'observation_time': None, 'observation_age_hours': None,
              'coverage_start': iso(first), 'coverage_end': iso(last), 'provenance': 'MODEL FORECAST'}
    if status or selected is None:
        return result
    if index is not None:
        hourly = sample.get('hourly') or {}
        speeds, directions = hourly.get('wind_speed_10m') or [], hourly.get('wind_direction_10m') or []
        speed = numeric(speeds[index]) if index < len(speeds) else None
        factor = SPEED_FACTORS.get((sample.get('hourly_units') or {}).get('wind_speed_10m'))
        speed = speed * factor if speed is not None and factor is not None else None
        direction = numeric(directions[index]) if index < len(directions) else None
    else:
        speed, direction = numeric(sample.get('wind_speed_ms')), numeric(sample.get('wind_direction'))
    if speed is not None and speed < 0:
        speed = None
    if direction is not None and not 0 <= direction <= 360:
        direction = None
    available = speed is not None and (direction is not None or speed == 0)
    result.update(wind_speed_ms=speed if available else None,
                  wind_direction=direction if available else None, wind_available=available,
                  forecast_status='AVAILABLE' if available else 'MISSING_VALUES',
                  observation_time=iso(selected),
                  observation_age_hours=round(max(0, (now - selected).total_seconds() / 3600), 3))
    return result


def _xyz(lat, lon):
    phi, lam = math.radians(lat), math.radians(lon)
    return math.cos(phi) * math.cos(lam), math.cos(phi) * math.sin(lam), math.sin(phi)


class _Samples:
    """Index coordinates once and normalize each sample/hour only once per mission."""
    def __init__(self, samples, selector):
        self.samples, self.coordinates, self.times = [], [], []
        self.selector = selector
        self.cache = {}
        for sample in samples or []:
            lat, lon = numeric(sample.get('latitude')), numeric(sample.get('longitude'))
            if lat is None or lon is None or not -90 <= lat <= 90 or not -180 <= lon <= 180:
                continue
            self.samples.append(sample)
            self.coordinates.append((lat, lon))
            parsed = [(t, i) for i, raw in enumerate((sample.get('hourly') or {}).get('time', [])) if (t := _time(raw))]
            self.times.append(sorted(parsed))
        self.tree = cKDTree([_xyz(*p) for p in self.coordinates]) if self.coordinates else None

    def nearby(self, lat, lon, radius_km):
        if self.tree is None:
            return []
        chord = 2 * math.sin(min(math.pi, radius_km / EARTH_KM) / 2)
        indexes = self.tree.query_ball_point(_xyz(lat, lon), chord)
        return sorted((haversine((lat, lon), self.coordinates[i]), i) for i in indexes)

    def selected(self, index, requested):
        times = self.times[index]
        if times:
            if requested < times[0][0]:
                key = ('NOT_YET_AVAILABLE',)
            elif requested > times[-1][0]:
                key = ('EXPIRED',)
            else:
                at = bisect_left(times, (requested, -1))
                choices = times[max(0, at - 1):min(len(times), at + 1)]
                chosen, original_index = min(choices, key=lambda pair: (abs((pair[0] - requested).total_seconds()), pair[0]))
                key = ('HOURLY', original_index)
        else:
            timestamp = _time(self.samples[index].get('timestamp'))
            offset = (requested - timestamp).total_seconds() / 3600 if timestamp else None
            key = ('SNAPSHOT', 'UNAVAILABLE' if offset is None else
                   'EXPIRED' if offset > 3 else 'NOT_YET_AVAILABLE' if offset < -3 else 'AVAILABLE')
        cache_key = (index, key)
        if cache_key not in self.cache:
            # The nearest slot is already known. Keep both original endpoints
            # for expiry checks without reparsing ten days per visited hour.
            if times:
                relevant = [times[0], times[-1]]
                if key[0] == 'HOURLY':
                    relevant.insert(1, (chosen,original_index))
                selected = self.selector(self.samples[index], requested,
                                         _indexed_times=[(i,t) for t,i in relevant])
            else:
                selected = self.selector(self.samples[index], requested)
            selected = {**selected, 'downloaded_at': self.samples[index].get('downloaded_at')}
            if key == ('SNAPSHOT', 'AVAILABLE'):
                timestamp = _time(self.samples[index].get('timestamp'))
                # Snapshot selectors permit three hours either side of the
                # observation. Expose that actual validity window to the voyage
                # integrator without changing the public selector's metadata.
                selected = {**selected, 'coverage_start': iso(timestamp - timedelta(hours=3)),
                            'coverage_end': iso(timestamp + timedelta(hours=3))}
            self.cache[cache_key] = selected
        return self.cache[cache_key]


def _status(selected):
    statuses = {item['forecast_status'] for _, item in selected}
    if statuses == {'EXPIRED'}:
        return 'EXPIRED'
    if statuses == {'NOT_YET_AVAILABLE'}:
        return 'NOT_YET_AVAILABLE'
    return 'MISSING_VALUES' if statuses else 'UNAVAILABLE'


def _pick(selected, flag):
    available = [(distance, value) for distance, value in selected if value.get(flag)][:4]
    exact = [item for item in available if item[0] < 1e-6]
    return exact or available


def _weighted(samples, key):
    values = [(1 / max(distance, .01) ** 2, item[key]) for distance, item in samples if item.get(key) is not None]
    return sum(weight * value for weight, value in values) / sum(weight for weight, _ in values) if values else None


def _vector(samples, speed_key, direction_key):
    vectors = []
    for distance, item in samples:
        weight = 1 / max(distance, .01) ** 2
        direction = math.radians(item.get(direction_key) or 0)
        vectors.append((weight, item[speed_key] * math.sin(direction), item[speed_key] * math.cos(direction)))
    weight = sum(v[0] for v in vectors)
    east, north = (sum(v[0] * v[i] for v in vectors) / weight for i in (1, 2))
    speed = math.hypot(east, north)
    return speed, math.degrees(math.atan2(east, north)) % 360 if speed > 1e-10 else 0


def _direction(samples, key):
    valid = [(distance, {**item, '_unit_speed': 1}) for distance, item in samples if item.get(key) is not None]
    return _vector(valid, '_unit_speed', key)[1] if valid else None


class RouteEnvironment:
    """Use up to four valid nearby locations per effect at the requested voyage time.

    The maximum radius is an explicit spatial limit, not a promise that sparse
    model interpolation resolves coastal jets, islands, or local sea states.
    """
    def __init__(self, marine, weather=None, max_distance_km=300, require_wave_parameters=False):
        self.require_wave_parameters = require_wave_parameters
        self.max_distance_km = max_distance_km
        self.marine = _Samples(marine, select_forecast)
        self.weather = _Samples(weather, select_wind_forecast)
        self._nearby_cache = {}
        # Conditions are constant between sample-selection and validity
        # boundaries. Cache those intervals, keeping exact boundary instants
        # separate so expiry and nearest-hour ties remain correct.
        boundaries = set()
        for source in (self.marine, self.weather):
            for sample, times in zip(source.samples, source.times):
                if times:
                    boundaries.update(t for t, _ in times)
                    boundaries.update(a[0] + (b[0] - a[0]) / 2 for a, b in zip(times, times[1:]))
                elif (timestamp := _time(sample.get('timestamp'))):
                    boundaries.update((timestamp - timedelta(hours=3), timestamp + timedelta(hours=3)))
        self._boundaries = sorted(boundaries)
        self._conditions_cache = OrderedDict()

    def at(self, lat, lon, planned_at):
        requested = utc_time(planned_at)
        key = (float(lat), float(lon))
        slot = bisect_left(self._boundaries, requested)
        exact = slot < len(self._boundaries) and self._boundaries[slot] == requested
        cache_key = (key, slot, exact)
        if cache_key in self._conditions_cache:
            self._conditions_cache.move_to_end(cache_key)
            return {**self._conditions_cache[cache_key], 'requested_time': iso(requested)}
        if key not in self._nearby_cache:
            self._nearby_cache[key] = (self.marine.nearby(lat, lon, self.max_distance_km),
                                       self.weather.nearby(lat, lon, self.max_distance_km))
        marine_points, weather_points = self._nearby_cache[key]
        def select_nearest(source, points, flags):
            selected, counts = [], {flag: 0 for flag in flags}
            for distance, index in points:
                value = source.selected(index, requested)
                if self.require_wave_parameters and value.get('waves_available') and not usable_waves(
                        value.get('wave_height'), value.get('wave_period'), value.get('wave_direction')):
                    # Keep currents, and keep looking for a complete wave sample.
                    value = {**value, 'waves_available': False}
                selected.append((distance, value))
                for flag in flags:
                    counts[flag] += bool(value.get(flag))
                if all(count >= 4 for count in counts.values()):
                    break
            return selected
        marine = select_nearest(self.marine, marine_points, ('current_available', 'waves_available'))
        weather = select_nearest(self.weather, weather_points, ('wind_available',))
        currents, waves, wind = _pick(marine, 'current_available'), _pick(marine, 'waves_available'), _pick(weather, 'wind_available')
        current_ok, waves_ok, wind_ok = bool(currents), bool(waves), bool(wind)
        result = {'current_speed_ms': None, 'current_direction': None, 'wave_height': None,
                  'wave_direction': None, 'wave_period': None, 'wind_speed_ms': None, 'wind_direction': None,
                  'current_available': current_ok, 'waves_available': waves_ok, 'wind_available': wind_ok,
                  'complete_environment': current_ok and waves_ok,
                  'environment_available': current_ok or waves_ok or wind_ok,
                  'provenance': 'MODEL FORECAST', 'requested_time': iso(requested),
                  'spatial_method': 'Inverse-distance-squared interpolation; up to four valid locations per field',
                  'maximum_sample_distance_km': self.max_distance_km,
                  'source_distances_km': {name: [round(d, 2) for d, _ in chosen] for name, chosen in
                                          (('current', currents), ('waves', waves), ('wind', wind))}}
        if currents:
            result['current_speed_ms'], result['current_direction'] = _vector(currents, 'current_speed_ms', 'current_direction')
        if waves:
            result.update(wave_height=_weighted(waves, 'wave_height'), wave_period=_weighted(waves, 'wave_period'),
                          wave_direction=_direction(waves, 'wave_direction'))
        if wind:
            result['wind_speed_ms'], result['wind_direction'] = _vector(wind, 'wind_speed_ms', 'wind_direction')
        status = 'AVAILABLE' if current_ok and waves_ok else 'PARTIAL' if current_ok or waves_ok or wind_ok else _status(marine)
        result.update(forecast_status=status, wind_forecast_status='AVAILABLE' if wind_ok else _status(weather),
                      coverage_label='MODEL FORECAST — INTERPOLATED VALID CONDITIONS' if current_ok and waves_ok
                      else 'INCOMPLETE FORECAST — MISSING EFFECTS NOT APPLIED')
        used = currents + waves + wind
        timestamps = sorted(set(item['observation_time'] for _, item in used if item.get('observation_time')))
        ages = [item['observation_age_hours'] for _, item in used if item.get('observation_age_hours') is not None]
        starts = [item['coverage_start'] for _, item in used if item.get('coverage_start')]
        ends = [item['coverage_end'] for _, item in used if item.get('coverage_end')]
        result.update(observation_time=timestamps[0] if timestamps else None,
                      observation_time_range=[timestamps[0], timestamps[-1]] if timestamps else [],
                      observation_age_hours=max(ages) if ages else None,
                      sample_distance_km=max((d for d, _ in used), default=None),
                      coverage_start=max(starts) if starts else None, coverage_end=min(ends) if ends else None)
        # Download age is different from the valid time of a forecast slot.
        distances = [d for d, _ in used]
        downloads = [item.get('downloaded_at') for _, item in used]
        result['oldest_download_at'] = min(downloads) if downloads and all(downloads) else None
        result['nearest_sample_distance_km'] = min(distances) if distances else None
        self._conditions_cache[cache_key] = result
        if len(self._conditions_cache) > 20000:
            self._conditions_cache.popitem(last=False)
        return result
