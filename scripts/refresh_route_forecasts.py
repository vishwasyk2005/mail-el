"""Refresh genuine marine and wind forecasts together, retaining caches on outage.

Uses the existing regional marine coordinates and Open-Meteo multi-location
requests. Provider returned hourly nulls and actual horizons are retained.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import tempfile

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / 'data' / 'processed'
MARINE_URL = 'https://marine-api.open-meteo.com/v1/marine'
WIND_URL = 'https://api.open-meteo.com/v1/forecast'
MARINE_FIELDS = 'wave_height,wave_direction,wave_period,ocean_current_velocity,ocean_current_direction,sea_surface_temperature,swell_wave_height,wind_wave_height'
WIND_FIELDS = 'wind_speed_10m,wind_direction_10m'


def write_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix=path.name, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def update_catalog_metadata(collected, metadata):
    """Refresh only these two dataset entries, preserving historical raw lineage."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from backend.services.forecast_environment import select_forecast
    from backend.services.route_environment import select_wind_forecast

    updates = {}
    for kind, rows in collected.items():
        selector = select_forecast if kind == 'marine' else select_wind_forecast
        statuses = dict(Counter(selector(row, metadata['refreshed_at'])['forecast_status'] for row in rows))
        details = metadata['datasets'][kind]
        request = {'forecast_days': sorted(set(row['requested_forecast_days'] for row in rows)),
                   'timezone': 'UTC', 'cell_selection': 'sea',
                   'hourly': [key for key in rows[0]['hourly'] if key != 'time']}
        if kind == 'weather':
            request['wind_speed_unit'] = 'ms'
        updates[kind] = {
            'date_downloaded': max(row['downloaded_at'] for row in rows),
            'coverage_dates': [details['coverage_start'], details['coverage_end']],
            'records': len(rows), 'forecast_hours': sum(len(row['hourly']['time']) for row in rows),
            'refresh_strategy': 'Run python scripts/refresh_route_forecasts.py --forecast-days 10; refresh before voyage planning',
            'request_endpoint': details['source_url'], 'latest_request': request,
            'refresh_metadata_file': '.run/route-forecast-refresh.json',
            'processed_sha256': hashlib.sha256((PROCESSED / f'{kind}.json').read_bytes()).hexdigest(),
            'field_status_at_refresh': statuses, 'status': 'ready', 'provenance': 'MODEL FORECAST',
            'caveat': ('Requested grid locations can contain null forecast fields. Status counts at refresh: '
                       + ', '.join(f'{status}={count}' for status, count in sorted(statuses.items()))
                       + '. Location-hour counts include null slots; only nearby valid fields are interpolated. Finite forecast coverage is not extrapolated.'),
            'processed_refresh_note': 'Current processed cache comes directly from refresh_route_forecasts.py provider responses, not from the historical raw_file archive; source URL, requested coordinates, units and download timestamps are retained per sample.'}

    def changed(entry):
        result = dict(entry)
        if result.get('id') not in updates:
            return result
        result.setdefault('historical_raw_file', result.get('raw_file', []))
        result.setdefault('historical_date_downloaded', result.get('date_downloaded'))
        result['raw_file'] = []
        result.update(updates[result['id']])
        return result

    catalog_path = ROOT / 'data' / 'catalog.json'
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
        catalog['datasets'] = [changed(entry) for entry in catalog.get('datasets', [])]
        write_atomic(catalog_path, catalog)
    yaml_path = ROOT / 'data' / 'catalog.yaml'
    if yaml_path.exists():
        content = yaml_path.read_text(encoding='utf-8')
        catalog = yaml.safe_load(content)
        for entry in catalog.get('datasets', []):
            if entry.get('id') not in updates:
                continue
            replacement = yaml.safe_dump([changed(entry)], allow_unicode=True, sort_keys=False, width=100)
            pattern = rf"^- id: {entry['id']}\n.*?(?=^- id: |\Z)"
            content, count = re.subn(pattern, lambda _: replacement, content, flags=re.MULTILINE | re.DOTALL)
            if count != 1:
                raise RuntimeError('Unexpected catalog YAML layout; metadata update requires review')
        temporary = yaml_path.with_suffix('.yaml.tmp')
        temporary.write_text(content, encoding='utf-8')
        temporary.replace(yaml_path)
    sources_path = ROOT / 'data' / 'metadata' / 'sources.json'
    if sources_path.exists():
        sources = json.loads(sources_path.read_text(encoding='utf-8'))
        for kind in updates:
            if kind in sources:
                sources[kind] = changed(sources[kind])
        write_atomic(sources_path, sources)


def fetch_batch(client, points, kind, forecast_days, attempts=3, *, multi_model=False):
    url = MARINE_URL if kind == 'marine' else WIND_URL
    params = {'latitude': ','.join(str(p[0]) for p in points),
              'longitude': ','.join(str(p[1]) for p in points),
              'hourly': MARINE_FIELDS if kind == 'marine' else WIND_FIELDS,
              'forecast_days': forecast_days, 'timezone': 'UTC', 'cell_selection': 'sea'}
    if kind == 'weather':
        params['wind_speed_unit'] = 'ms'
    if multi_model:
        from backend.services.forecast_models import FIELDS, MODELS, combine
        params['hourly'] = ','.join(FIELDS[kind])
        params['models'] = ','.join(MODELS[kind])
    for attempt in range(attempts):
        response = client.get(url, params=params)
        if response.status_code == 400 and forecast_days > 8:
            # Some deployed Marine API versions expose only an eight-day window.
            try:
                reason = response.json().get('reason', '')
            except ValueError:
                reason = ''
            if 'forecast_days' in reason:
                params['forecast_days'] = 8
                response = client.get(url, params=params)
        if response.status_code == 429 or response.status_code >= 500:
            if attempt < attempts - 1:
                time.sleep(2 * (attempt + 1))
                continue
        response.raise_for_status()
        payload = response.json()
        rows = payload if isinstance(payload, list) else [payload]
        if len(rows) != len(points) or not all(isinstance(r, dict) and isinstance(r.get('hourly'), dict)
                and isinstance(r['hourly'].get('time'), list) and r['hourly']['time'] for r in rows):
            raise RuntimeError(f'{kind}: incomplete multi-location forecast response')
        downloaded = datetime.now(timezone.utc).isoformat()
        for row, (lat, lon) in zip(rows, points):
            row.update(downloaded_at=downloaded, source='Open-Meteo Marine API' if kind == 'marine' else 'Open-Meteo Weather API',
                       source_url=url, provenance='MODEL FORECAST', requested_latitude=lat, requested_longitude=lon,
                       requested_forecast_days=params['forecast_days'])
            row['model_selection'] = 'Open-Meteo Best Match (models are not explicitly pinned)'
        if multi_model:
            return [combine(row, kind) for row in rows]
        return rows
    raise RuntimeError(f'{kind}: refresh failed')


def download_points(points, forecast_days=10, batch_size=20, *, budget_seconds=90, cancelled=lambda: False,
                    multi_model=False):
    """Download both fields within a bounded budget; never publish partial work."""
    deadline = time.monotonic() + budget_seconds
    batches = [points[i:i + batch_size] for i in range(0, len(points), batch_size)]
    collected = {'marine': [], 'weather': []}
    workers = ThreadPoolExecutor(max_workers=2) if multi_model else nullcontext()
    with httpx.Client(headers={'User-Agent': 'SamudraRakshakAI-ResearchPrototype/1.0'}) as client, workers as pool:
        for index, batch in enumerate(batches):
            remaining = deadline - time.monotonic()
            if cancelled() or remaining <= 0:
                raise RuntimeError('Forecast download budget exceeded or service stopped; previous cache retained')
            client.timeout = httpx.Timeout(min(12, remaining))
            # Marine and wind use independent endpoints. Only one batch is in
            # flight per endpoint, and neither is published on a partial failure.
            jobs = {k: pool.submit(fetch_batch, client, batch, k, forecast_days, attempts=1, multi_model=True)
                    for k in collected} if pool else {}
            for kind in collected:
                rows = jobs[kind].result() if pool else fetch_batch(client, batch, kind, forecast_days, attempts=1)
                collected[kind].extend(rows)
                print(f'{kind}: batch {index + 1}/{len(batches)} received', flush=True)
    if cancelled() or time.monotonic() > deadline:
        raise RuntimeError('Forecast download budget exceeded or service stopped; previous cache retained')
    # Never replace a cache with an all-null provider response.
    required = {'marine': ('wave_height', 'ocean_current_velocity'), 'weather': ('wind_speed_10m',)}
    for kind, rows in collected.items():
        for field in required[kind]:
            if not any(any(value is not None for value in row['hourly'].get(field, [])) for row in rows):
                raise RuntimeError(f'{kind}: no valid {field} values; existing caches retained')
    metadata = {'refreshed_at': datetime.now(timezone.utc).isoformat(), 'requested_forecast_days': forecast_days,
                'datasets': {kind: {'samples': len(rows), 'source_url': MARINE_URL if kind == 'marine' else WIND_URL,
                                    'coverage_start': min(row['hourly']['time'][0] for row in rows),
                                    'coverage_end': max(row['hourly']['time'][-1] for row in rows)}
                             for kind, rows in collected.items()},
                'note': 'Genuine numerical model forecasts; field-specific nulls and finite forecast horizons remain explicit.'}
    if multi_model:
        from backend.services.forecast_models import model_summary
        metadata['model_summary'] = model_summary(collected)
    return collected, metadata


def refresh(forecast_days=10, batch_size=20):
    existing = json.loads((PROCESSED / 'marine.json').read_text(encoding='utf-8'))
    points = list(dict.fromkeys((row.get('requested_latitude', row['latitude']),
                                row.get('requested_longitude', row['longitude'])) for row in existing))
    collected, metadata = download_points(points, forecast_days, batch_size)
    # Routing reads this single atomic bundle, so it cannot mix two refreshes.
    write_atomic(PROCESSED / 'route_forecasts.json', {**collected, 'metadata': metadata})
    for kind, rows in collected.items():
        write_atomic(PROCESSED / f'{kind}.json', rows)
    write_atomic(ROOT / '.run' / 'route-forecast-refresh.json', metadata)
    update_catalog_metadata(collected, metadata)
    print(json.dumps(metadata, indent=2), flush=True)
    return metadata


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--forecast-days', type=int, default=10, choices=range(1, 17))
    parser.add_argument('--batch-size', type=int, default=20, choices=range(1, 51))
    args = parser.parse_args()
    try:
        refresh(args.forecast_days, args.batch_size)
    except (OSError, ValueError, RuntimeError, httpx.HTTPError) as exc:
        print(f'Refresh unavailable ({type(exc).__name__}); inspect cache timestamps and metadata before retrying. Download failures retain existing caches.', file=sys.stderr)
        raise SystemExit(1)
