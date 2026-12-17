"""Reproduce a port-pair simulation for a documented voyage without creating an AIS track."""
import gzip
import hashlib
import json
import math
from datetime import timedelta

from shapely.geometry import box, shape

from backend import config
from backend.services.data_catalog import records, read_json
from backend.services.forecast_environment import iso, utc_time
from backend.services.route_optimizer import optimize_route
from backend.services.vessel_profiles import PROFILES
from scripts.refresh_route_forecasts import write_atomic

ROOT = config.PROCESSED / 'fleet_cases'
OUTPUT = config.ROOT / 'frontend' / 'lib' / 'chennai-replay.json'


def read_archive():
    voyage = json.loads((ROOT/'dp-world-indus-649.json').read_bytes())
    field = json.loads(gzip.decompress((ROOT/'chennai-20261211.json.gz').read_bytes()))
    digest = hashlib.sha256(json.dumps(field,sort_keys=True).encode()).hexdigest()
    if digest != voyage['forecast_sha256']:
        raise ValueError('The original forecast snapshot has changed.')
    return voyage, field


def snapshot(field, departure, hours):
    selected = {}
    for kind in ('marine','weather'):
        selected[kind] = [r for r in field[kind] if r.get('downloaded_at') and
                          departure-timedelta(hours=hours) <= utc_time(r['downloaded_at']) <= departure]
        if not selected[kind]:
            raise ValueError('No archived pre-departure sample for ' + kind)
    digest = hashlib.sha256(json.dumps(selected,sort_keys=True).encode()).hexdigest()
    times = [utc_time(r['downloaded_at']) for group in selected.values() for r in group]
    selected['metadata'] = {'snapshot_id':digest[:20], 'corridor_status':'AVAILABLE',
                            'first_download':iso(min(times)), 'last_download':iso(max(times))}
    return selected


def run(voyage, field, hours):
    departure = utc_time(voyage['departure'])
    forecasts = snapshot(field, departure, hours)
    ports = {p['id']:p for p in records('ports')}
    model = PROFILES['chattanooga']
    # Neither port calls nor three fixes near one harbour supply a historical
    # course. Use the standard traffic-based planning baseline for this study.
    result = optimize_route(ports[voyage['origin']],ports[voyage['destination']],forecasts['marine'],
        speed_knots=12, reference_fuel_tpd=model.reference_tpd, planned_at=departure,
        weather=forecasts['weather'], vessel_profile_id=model.id, voyage_legs=[],
        forecast_loader=lambda *_:forecasts)
    source = result['baseline']['route_source']
    if source['type'] != 'estimated' or not source.get('traffic_density',{}).get('used'):
        raise ValueError('Expected an estimated baseline using commercial traffic density.')
    if any(utc_time(result[k]['departure_time']) != departure or result[k]['speed_knots']!=12
           or result[k]['land_intersections'] for k in ('baseline','optimized')):
        raise ValueError('The comparison failed speed, departure or coastline checks.')
    if any(result['baseline']['coordinates'][i]!=result['optimized']['coordinates'][i] for i in (0,-1)):
        raise ValueError('Endpoints differ.')
    return result


def coast():
    # Clip the project's Natural Earth layer to the map in the case study.
    extent = box(78.7,12.25,84.7,18.55)
    polygons = []
    for feature in read_json('land.geojson')['features']:
        section = shape(feature['geometry']).intersection(extent).simplify(.008)
        for part in getattr(section,'geoms',[section]):
            if part.geom_type=='Polygon' and part.area>.0005:
                polygons.append([[round(x,4),round(y,4)] for x,y in part.exterior.coords])
    return polygons


def export(voyage, standard, study):
    if not study['evidence']['complete_comparison']:
        raise ValueError('Comparison lacks forecast coverage.')
    profile=study['fuel_model']['vessel_profile']
    def path_summary(path):
        if not path['has_complete_forecasts']:
            raise ValueError('Uncovered conditions.')
        return {'nm':path['distance_nm'],'fuel_t':math.fsum(
                    s['fuel_t'] for s in path['voyage_conditions']),
                'current_kn':path['mean_current_knots'],'hours':path['duration_hours'],
                'wave_m':path['mean_wave_height'],'wind_ms':path['mean_wind_speed_ms'],
                'coverage':path['forecast_coverage_pct'],'points':path['coordinates']}
    baseline, optimal = (path_summary(study[k]) for k in ('baseline','optimized'))
    return {'voyage':voyage, 'in_fleet_totals':False, 'baseline_kind':'estimated',
            'profile':profile['name'],'profile_url':profile['source_url'],
            'speed_kn':study['baseline']['speed_knots'], 'candidates':study['optimization']['candidates_evaluated'],
            'standard_coverage':standard['baseline']['forecast_coverage_pct'],
            'first_download':study['forecast_data']['first_download'],
            'last_download':study['forecast_data']['last_download'],
            'baseline':baseline,'optimal':optimal,'coast':coast()}


if __name__=='__main__':
    case, archived = read_archive()
    standard = run(case, archived, 24)
    study = run(case, archived, 48)
    data = export(case, standard, study)
    write_atomic(OUTPUT,data)
    print('Study only. Excluded from fleet totals.', study['savings'], 'Standard coverage',data['standard_coverage'])
