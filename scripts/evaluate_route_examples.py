"""Compare declared demo passages through the actual running forecast pipeline.

Retains all results, including small/zero savings, gaps and failures. Forecast
coverage is availability, not validated accuracy or navigational suitability.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PAIRS = [
    'mumbai:chennai', 'mumbai:visakhapatnam-1730089189',
    'mangaluru:chennai', 'colombo-1730089217:visakhapatnam-1730089189',
    'muscat-1730089259:kochi',
]


def evaluate(base_url, pairs, planned_at, output):
    report = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'planned_at': planned_at, 'speed_knots': 12, 'reference_fuel_tpd': 20,
              'method': 'Actual route API including route-area downloads, fixed-speed fuel comparison and bounded candidate searches.',
              'meaning_of_full_coverage': 'Current, wave and wind fields available for every evaluated segment on BOTH compared passages; not an accuracy score.',
              'validation': 'Illustrative, uncalibrated model estimates, not measured voyage savings.', 'cases': []}
    destination = ROOT / '.run' / 'route-examples'
    destination.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=base_url, timeout=httpx.Timeout(145, connect=10)) as client:
        for pair in pairs:
            origin_id, destination_id = pair.split(':', 1)
            case = {'origin_id': origin_id, 'destination_id': destination_id}
            started = time.perf_counter()
            try:
                for attempt in range(3):
                    response = client.post('/api/routes/optimize', json={
                        'origin_id': origin_id, 'destination_id': destination_id,
                        'planned_at': planned_at, 'speed_knots': 12, 'reference_fuel_tpd': 20})
                    if response.status_code != 429 or attempt == 2:
                        break
                    time.sleep(10)
                response.raise_for_status()
                result = response.json()
                mission_file = destination / f'{origin_id}-to-{destination_id}.json'
                mission_file.write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
                paths = [result['baseline'], result['optimized']]
                coverage = {name: {key: result[name][key] for key in
                    ('current_coverage_pct', 'wave_coverage_pct', 'wind_coverage_pct')}
                    for name in ('baseline', 'optimized')}
                all_segments = [segment for path in paths for segment in path['voyage_conditions']]
                complete = all(segment['forecast_status'] == 'AVAILABLE' and
                               segment['wind_forecast_status'] == 'AVAILABLE' for segment in all_segments)
                assert all(path['speed_knots'] == 12 for path in paths)
                assert result['optimized']['fuel_t'] <= result['baseline']['fuel_t'] + .001
                assert paths[0]['departure_time'] == paths[1]['departure_time']
                case.update(status='OK', mission_id=result['id'],
                    origin=result['origin']['name'], destination=result['destination']['name'],
                    savings=result['savings'], coverage=coverage, every_segment_has_all_three_fields=complete,
                    minimum_coverage_pct=result['evidence']['minimum_coverage_pct'],
                    forecast_data=result['forecast_data'], optimization=result['optimization'],
                    evidence=result['evidence'], port_access=result['port_access'],
                    baseline_fuel_t=result['baseline']['fuel_t'], optimal_fuel_t=result['optimized']['fuel_t'],
                    report_url=f'{base_url}/api/reports/{result["id"]}',
                    mission_file=str(mission_file.relative_to(ROOT)))
            except (httpx.HTTPError, ValueError, KeyError, AssertionError) as exc:
                detail = None
                if isinstance(exc, httpx.HTTPStatusError):
                    try:
                        detail = exc.response.json().get('detail')
                    except ValueError:
                        pass
                case.update(status='ERROR', error_type=type(exc).__name__, detail=detail or str(exc))
            case['seconds'] = round(time.perf_counter() - started, 2)
            report['cases'].append(case)
            output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
            print(json.dumps({key: case[key] for key in ('origin_id', 'destination_id', 'status',
                'savings', 'minimum_coverage_pct', 'every_segment_has_all_three_fields', 'seconds', 'detail') if key in case}), flush=True)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--planned-at', required=True)
    parser.add_argument('--pairs', nargs='+', default=DEFAULT_PAIRS)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs' / 'green_route_examples.json')
    args = parser.parse_args()
    evaluate(args.base_url, args.pairs, args.planned_at, args.output)
