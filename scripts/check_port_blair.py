"""Compare Indian port departures at 12 kn using one frozen Open-Meteo grid.

No network requests, mission writes or modifications to the forecast cache.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.data_catalog import records
from backend.services.forecast_environment import utc_time
from backend.services.forecast_models import model_summary
from backend.services.route_optimizer import optimize_route, RouteUnavailable
from backend.services.passage_options import port_blair_goal


@lru_cache(maxsize=1)
def load_grid(path):
    bundle = json.loads(path.read_bytes())
    return {**bundle, 'metadata': {'corridor_status': 'AVAILABLE'}}


def check(args):
    origin, destination, path, departure, hours = args
    grid = load_grid(path)
    case = {'port': origin['name'], 'id': origin['id'], 'goal': port_blair_goal(origin, destination)}
    try:
        result = optimize_route(origin, destination, grid['marine'], speed_knots=12,
            reference_fuel_tpd=20, planned_at=departure, weather=grid['weather'],
            forecast_loader=lambda *args: grid, recorded_forecast_loader=lambda *args: grid,
            departure_window_hours=hours)
    except RouteUnavailable as exc:
        return {**case, 'status': 'UNAVAILABLE', 'reason': str(exc)}
    complete = result['evidence']['complete_comparison']
    assert result['baseline']['speed_knots'] == result['optimized']['speed_knots'] == 12
    assert result['baseline']['departure_time'] == result['optimized']['departure_time']
    assert result['forecast_data']['maximum_interpolation_radius_km'] == 100
    for i in (0, -1):
        assert result['baseline']['coordinates'][i] == result['optimized']['coordinates'][i]
    timing = result['departure_window']
    if timing['best']:
        assert timing['options'][0]['combined_pct'] == result['savings']['fuel_pct']
    return {**case, 'status': result['evidence']['status'],
            'coverage_pct': result['evidence']['minimum_coverage_pct'],
            'baseline_type': result['baseline']['route_source']['type'],
            'search_limited': bool(result['optimization']['single_arrival_limits']
                                   or result['optimization']['search']['limit_reached']),
            'paths': len(result['candidates']),
            'shortcuts': result['optimization']['straightened_variants_evaluated'],
            'offsets': result['optimization']['offset_variants_evaluated'],
            'connector_shortcut_km': result['optimization']['connector_shortcut_km'],
            'scheduled': result['savings'] if complete else None,
            'baseline_t': result['baseline']['fuel_t'] if complete else None,
            'optimized_t': result['optimized']['fuel_t'] if complete else None,
            'departure_window': timing}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--grid', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--departure', required=True)
    parser.add_argument('--ports', nargs='+')
    parser.add_argument('--hours', type=int, choices=(6,12,24,48,72,96), default=72)
    parser.add_argument('--workers', type=int, choices=range(1,5), default=1)
    args = parser.parse_args()
    ports = {p['id']: p for p in records('ports')}
    dest = ports['port-blair-1730088743']
    all_origins = [p for p in ports.values() if port_blair_goal(p, dest)]
    first = ['mangaluru','chennai','kochi','visakhapatnam-1730089189','mumbai','kolkata']
    origins = [ports[key] for key in args.ports] if args.ports else sorted(
        all_origins, key=lambda p: first.index(p['id']) if p['id'] in first else len(first))
    if not all(port_blair_goal(p, dest) for p in origins):
        parser.error('Use Indian mainland port IDs.')
    raw = args.grid.read_bytes()
    snapshot = json.loads(raw)
    if any(utc_time(row['downloaded_at']) > utc_time(args.departure)
           for kind in ('marine','weather') for row in snapshot[kind]):
        parser.error('A forecast was downloaded after the scheduled departure.')
    report = {'destination': dest['name'], 'departure': args.departure, 'speed_knots': 12,
              'reference_tpd': 20, 'window_hours': args.hours,
              'basis': 'Forecast model only. Later departures exclude fuel spent waiting. No measured voyage results.',
              'radius_km': 100, 'grid_sha256': hashlib.sha256(raw).hexdigest(),
              'model_summary': model_summary(snapshot),
              'samples': {kind: len(snapshot[kind]) for kind in ('marine','weather')},
              'expected': len(origins), 'cases': []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    jobs = [(p, dest, args.grid, args.departure, args.hours) for p in origins]
    with ProcessPoolExecutor(args.workers) as pool:
        for case in pool.map(check, jobs):
            report['cases'].append(case)
            args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
            print(len(report['cases']),case['port'],case['status'],(case.get('scheduled') or {}).get('fuel_pct'),
                  ((case.get('departure_window') or {}).get('best') or {}).get('combined_pct'),flush=True)
