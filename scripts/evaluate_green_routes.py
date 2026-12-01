"""Evaluate all declared same-speed cases; retain zero/limited results and hashes."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.data_catalog import records
from backend.services.route_optimizer import optimize_route

CASES = [('mangaluru', 'kochi'), ('mangaluru', 'chennai'), ('mumbai', 'mangaluru'),
         ('mumbai', 'kolkata'), ('kochi', 'muscat'), ('kochi', 'mumbai')]
PORT_ALIASES = {'muscat': 'muscat-1730089259'}


def evaluate(planned_at, output):
    ports = {p['id']: p for p in records('ports')}
    marine, weather = records('marine'), records('weather')
    result = {'validation_type': 'Illustrative model evaluation, not measured voyage savings',
              'evaluated_at': datetime.now(timezone.utc).isoformat(), 'planned_at': planned_at,
              'speed_knots': 12, 'reference_fuel_tpd': 20,
              'marine_samples': len(marine), 'wind_samples': len(weather), 'cases': []}
    result['cache_sha256'] = {name: hashlib.sha256((ROOT / 'data/processed' / (name + '.json')).read_bytes()).hexdigest()
                              for name in ('marine', 'weather')}
    modules = ('backend/services/route_optimizer.py', 'backend/services/route_environment.py', 'backend/models/fuel_model.py')
    result['implementation_sha256'] = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in modules}
    for origin, destination in CASES:
        started = time.perf_counter()
        case = {'origin_id': origin, 'destination_id': destination}
        try:
            resolved_origin = PORT_ALIASES.get(origin, origin)
            resolved_destination = PORT_ALIASES.get(destination, destination)
            case['resolved_id'] = {'origin': resolved_origin, 'destination': resolved_destination}
            mission = optimize_route(ports[resolved_origin], ports[resolved_destination], marine, speed_knots=12,
                                     reference_fuel_tpd=20, planned_at=planned_at, weather=weather)
            case.update(status='OK', origin=ports[resolved_origin]['name'], destination=ports[resolved_destination]['name'],
                        **{key: mission[key] for key in ('baseline', 'optimized', 'savings', 'evidence', 'optimization', 'fuel_model')})
            assert mission['baseline']['speed_knots'] == mission['optimized']['speed_knots'] == 12
            assert mission['optimized']['fuel_t'] <= mission['baseline']['fuel_t'] + .001
            for path in ('baseline', 'optimized'):
                components = mission[path]['environment_effects']
                total = sum(components[k] for k in ('calm_water_fuel_t', 'current_effect_t', 'wave_effect_t', 'wind_effect_t'))
                assert abs(total - mission[path]['fuel_t']) < .001
        except Exception as exc:
            case.update(status='ERROR', error_type=type(exc).__name__, detail=str(exc))
        case['seconds'] = round(time.perf_counter() - started, 3)
        result['cases'].append(case)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
        print(json.dumps({k: case[k] for k in ('origin_id', 'destination_id', 'status', 'seconds', 'savings', 'detail') if k in case}), flush=True)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--planned-at', required=True, help='Departure ISO timestamp, preferably explicit UTC Z')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/green_route_validation.json')
    args = parser.parse_args()
    outcome = evaluate(args.planned_at, args.output)
    raise SystemExit(1 if any(c['status'] != 'OK' for c in outcome['cases']) else 0)
