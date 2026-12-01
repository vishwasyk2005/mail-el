"""Export the exact saved routes' wave/current/wind forecasts without re-routing.

Directions and wave period are reconstructed only when the retained forecast
bundle matches the saved content hash. Saved wave/wind/current values are also
checked, so a newer forecast cannot silently replace the original comparison.
"""
import csv
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.models.fuel_model import current_projection
from backend.services.geospatial import bearing, get_land_mask
from backend.services.route_environment import RouteEnvironment
from backend.services.route_forecasts import RouteForecasts

CASES = [('nga-1011-to-chennai', 'Paradip to Chennai'),
         ('nga-1011-to-nga-742', 'Paradip to Kamarajar Port')]
DESTINATION = ROOT / 'docs' / 'route_environment_data'


def weighted_summary(rows, key):
    valid = [row for row in rows if row.get(key) is not None]
    distance = sum(row['distance_nm'] for row in valid)
    total = sum(row['distance_nm'] for row in rows)
    return {'distance_weighted_mean': round(sum(row[key] * row['distance_nm'] for row in valid) / distance, 6) if distance else None,
            'minimum': round(min(row[key] for row in valid), 6) if valid else None,
            'maximum': round(max(row[key] for row in valid), 6) if valid else None,
            'coverage_pct': round(100 * distance / total, 6) if total else 0}


def export():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    provider = RouteForecasts(enabled=False)
    land = get_land_mask(1)
    summary = {'source': 'Exact saved model forecast comparisons; no new API download or route calculation.',
        'direction_convention': 'Current bearings point TOWARD flow. Wind and wave bearings identify where they come FROM. Degrees clockwise from north.',
        'averages': 'Distance-weighted over evaluated voyage segments; min/max are along the evaluated path, not regional bounds.',
        'wave_period_note': 'Period is provided as forecast context; it does not enter the current fuel formula.',
        'limitation': 'Interpolated numerical model forecasts and illustrative vessel model; not sensor measurements or calibrated voyage fuel.',
        'cases': []}
    for name, label in CASES:
        mission = json.loads((ROOT / '.run' / 'route-examples' / f'{name}.json').read_text(encoding='utf-8'))
        snapshot = provider.for_corridor(mission['baseline']['coordinates'], land)
        expected = mission['forecast_data']['snapshot_id']
        if snapshot['metadata']['snapshot_id'] != expected:
            raise RuntimeError(f'{label}: retained forecast snapshot differs; original directions/period cannot be asserted')
        field = RouteEnvironment(snapshot['marine'], snapshot['weather'],
                                 max_distance_km=mission['forecast_data']['maximum_interpolation_radius_km'])
        all_rows = []
        case = {'route': label, 'mission_id': mission['id'], 'snapshot_id': expected,
                'departure_utc': mission['forecast_reference_time'],
                'speed_through_water_knots': mission['baseline']['speed_knots'],
                'reference_fuel_tpd': mission['fuel_model']['reference_burn_tpd'],
                'savings': mission['savings'], 'paths': {}}
        for variant in ('baseline', 'optimized'):
            path = mission[variant]
            coordinates = path['coordinates']
            leg = 0
            rows = []
            for index, segment in enumerate(path['voyage_conditions']):
                lon, lat = segment['position']
                env = field.at(lat, lon, segment['forecast_at'])
                a, b = coordinates[leg], coordinates[leg + 1]
                heading = bearing((a[1], a[0]), (b[1], b[0]))
                checks = [('wave_height', segment['wave_height']), ('wind_speed_ms', segment['wind_speed_ms'])]
                for key, value in checks:
                    if not math.isclose(env[key], value, rel_tol=1e-9, abs_tol=1e-9):
                        raise RuntimeError(f'{label} {variant} segment{index}: saved {key} does not match reconstructed snapshot')
                assistance = current_projection(env['current_speed_ms'], env['current_direction'], heading)
                if not math.isclose(assistance, segment['current_knots'], rel_tol=1e-8, abs_tol=1e-8):
                    raise RuntimeError(f'{label} {variant} segment{index}: saved current projection differs')
                row = {'route': label, 'variant': variant, 'segment': index + 1,
                    'forecast_at_utc': segment['forecast_at'], 'latitude': lat, 'longitude': lon,
                    'end_latitude': segment['end_position'][1], 'end_longitude': segment['end_position'][0],
                    'distance_nm': segment['distance_nm'], 'duration_hours': segment['duration_hours'],
                    'course_degrees': heading,
                    'current_speed_ms': env['current_speed_ms'], 'current_speed_knots': env['current_speed_ms'] * 1.94384449,
                    'current_direction_towards_deg': env['current_direction'],
                    'current_assistance_knots': segment['current_knots'],
                    'wave_height_m': env['wave_height'], 'wave_period_seconds': env['wave_period'],
                    'wave_direction_from_deg': env['wave_direction'],
                    'wind_speed_ms': env['wind_speed_ms'], 'wind_speed_knots': env['wind_speed_ms'] * 1.94384449,
                    'wind_direction_from_deg': env['wind_direction'],
                    'estimated_fuel_t': segment['fuel_t'],
                    'maximum_sample_distance_km': env['sample_distance_km'],
                    'oldest_download_at_utc': env['oldest_download_at'],
                    'current_available': env['current_available'], 'wave_available': env['waves_available'],
                    'wind_available': env['wind_available']}
                rows.append(row)
                if all(abs(segment['end_position'][i] - b[i]) < 1e-8 for i in (0, 1)):
                    leg += 1
            metrics = {key: weighted_summary(rows, key) for key in ('wave_height_m', 'wave_period_seconds',
                'current_speed_ms', 'current_speed_knots', 'current_assistance_knots', 'wind_speed_ms', 'wind_speed_knots')}
            case['paths'][variant] = {'segments': len(rows), 'distance_nm': path['distance_nm'],
                'duration_hours': path['duration_hours'], 'fuel_t': path['fuel_t'], 'co2_t': path['co2_t'],
                'forecast_coverage_pct': {effect: path[f'{effect}_coverage_pct'] for effect in ('current', 'wave', 'wind')},
                'metrics': metrics, 'fuel_components_t': path['environment_effects']}
            all_rows.extend(rows)
        filename = f'{name}-waves-currents-wind.csv'
        with (DESTINATION / filename).open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(all_rows[0]))
            writer.writeheader()
            writer.writerows(all_rows)
        case['segment_csv'] = filename
        summary['cases'].append(case)
    (DESTINATION / 'summary.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == '__main__':
    export()
