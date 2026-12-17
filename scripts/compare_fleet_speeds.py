"""Offline equal-speed route study. Run python -m scripts.compare_fleet_speeds.

No changes to operational routing, port calls, or fuel records. Weather replays
require a local archive. A missing trip prevents a full-sample percentage.
"""
import argparse
import csv
import hashlib
from dataclasses import replace
from functools import lru_cache
import json
import math
from pathlib import Path

from backend.services import fleet_calls, shipping_lanes
from backend.services.forecast_environment import utc_time
from backend.services.geospatial import get_land_mask
from backend.services.open_water_search import flank_candidates
from backend.services.passage_fuel import PassageFuel, edge_data
from backend.services.route_environment import RouteEnvironment
from backend.services.route_optimizer import complete_forecasts
from backend.services.vessel_profiles import PROFILES

# Norse Management, March 2019, page 2, scantling draft 8.3 m.
# https://www.norseship.com/db/TC%20Chattanooga.pdf#page=2
# Main engine tonnes/day. The fleet profile adds one generator (3 t/day).
MAIN_TPD = {12:10., 13:11.5, 14:13.5, 15:16., 16:20., 16.5:22., 17:24., 17.5:27., 18:30.5}


def model(speed, departure, exponent=None):
    if speed in MAIN_TPD:
        rate = MAIN_TPD[speed]
    elif exponent in (2,3) and speed in (8,9,10,11):
        # Sensitivity check only. No measured rate or low-load engine curve
        # is available for this vessel below 12 knots.
        rate = MAIN_TPD[12] * (speed/12)**exponent
    else:
        raise ValueError('No reference burn for that speed')
    profile = replace(PROFILES['chattanooga'], speed_knots=speed, variable_tpd=rate)
    return PassageFuel(speed, profile.reference_tpd, departure, profile)


class Offline:
    def get(self, *args, **kwargs):
        raise FileNotFoundError('Missing local weather')


def weather_data(row, archive, land):
    try:
        data = archive.load(row['baseline_path'], land, utc_time(row['departure']))
    except FileNotFoundError:
        # Two historical downloads were preserved as time-truncated bundles.
        keys = ('id','origin_id','destination_id','departure','arrival','snapshot',
                'baseline_path','optimal_path','baseline_t','optimal_t')
        # Legacy archive key only. This file contains hourly sea and wind data.
        values = ['rotor-1', *(row[key] for key in keys)]
        key = hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()
        path = archive.folder.parent / 'wind_archive' / (key+'.json')
        data = json.loads(path.read_bytes())
    return data


def weather_for(row, archive, land):
    data = weather_data(row, archive, land)
    field = RouteEnvironment(data['marine'],data['weather'],max_distance_km=100,
                             require_wave_parameters=True)
    return field, data['metadata']['snapshot_id']


def coords(geojson):
    return tuple((lat,lon) for lon,lat in geojson)


@lru_cache(maxsize=5000)
def geometry(points):
    return [edge_data(a,b) for a,b in zip(points,points[1:])]


def eligible(fuel, field, path):
    run = fuel.evaluate(geometry(path),field)
    if run and complete_forecasts(run):
        return run


def alternatives(points, segments, land):
    # Keep terminal approaches and every published lane segment fixed.
    indices = list(range(len(points)))
    fixed = {(0,1),(len(points)-2,len(points)-1)}
    interiors = []
    for lane in (shipping_lanes.COASTAL, shipping_lanes.OFFSHORE, shipping_lanes.DONDRA):
        polygon = lane.interior()
        interiors.append((polygon.bounds,polygon))
    def blocked(a,b):
        return land.blocks_cargo_edge(a,b) or shipping_lanes.crosses_lane_interior(a,b,interiors)
    for i,(a,b) in enumerate(zip(points,points[1:])):
        if shipping_lanes.crosses_lane_interior(a,b,interiors):
            fixed.add((i,i+1))
    sections, start = [], 0
    for a,b in sorted(fixed):
        if a>start:
            sections.append(indices[start:a+1])
        sections.append([a,b])
        start = b
    for left,right,part in flank_candidates(indices,sections,fixed,points,segments,blocked):
        yield points[:left]+tuple(part)+points[right+1:]


def study(row, rows, archive, land, cases):
    departure = utc_time(row['departure'])
    base, green = coords(row['baseline_path']), coords(row['optimal_path'])
    field, snapshot = weather_for(row,archive,land)
    # Reuse only previously accepted geometry with the same directed endpoints
    # and exact baseline. Every candidate is rescored in this trip's own field.
    paths = dict.fromkeys([base,green])
    for other in rows:
        if (other['origin_id'],other['destination_id']) != (row['origin_id'],row['destination_id']):
            continue
        if other['baseline_path'] == row['baseline_path']:
            paths[coords(other['optimal_path'])]=None
    if any((p[0],p[-1]) != (base[0],base[-1]) for p in paths):
        raise ValueError('Changed endpoints')
    for speed,exponent in cases:
        fuel = model(speed,departure,exponent)
        ref = eligible(fuel,field,base)
        old = eligible(fuel,field,green)
        if speed==12 and (any(not run or abs(run['fuel_t']-row[key])>.0001 for run,key in
                              [(ref,'baseline_t'),(old,'optimal_t')])):
            raise ValueError('Could not reproduce original 12 kn route totals')
        output = dict(id=row['id'],origin=row['origin'],destination=row['destination'],
                      departure=row['departure'],speed_kn=speed,snapshot=snapshot,
                      restored=snapshot!=row['snapshot'],main_tpd=fuel.profile.variable_tpd,
                      aux_tpd=fuel.profile.fixed_tpd,
                      rate_basis='published' if not exponent else f'exploratory_power_{exponent}')
        if not ref:
            yield dict(**output,status='baseline_infeasible_or_missing_data')
            continue
        trials = {base:ref,green:old}
        for path in paths:
            if path not in trials:
                trials[path]=eligible(fuel,field,path)
        def cheapest():
            return min((p for p,v in trials.items() if v),key=lambda p:trials[p]['fuel_t'])
        seed=cheapest()
        for path in alternatives(seed,trials[seed]['segments'],land):
            if path not in trials:
                trials[path]=eligible(fuel,field,path)
        selected=cheapest()
        best=trials[selected]
        yield dict(**output,status='ok',baseline_t=ref['fuel_t'],selected_t=best['fuel_t'],
                   baseline_hours=ref['duration_hours'],selected_hours=best['duration_hours'],
                   eligible_paths=sum(v is not None for v in trials.values()),
                   saving_pct=100*(1-best['fuel_t']/ref['fuel_t']))


def check_example(archive,land):
    """Independent full search on a selected high-saving day, using custom rates."""
    from backend.services.route_optimizer import optimize_route
    from backend.services.data_catalog import records

    row=next(r for r in fleet_calls.read_report(fleet_calls.SEED)['voyages']
             if r['id']=='9784130-2026-12-05T06:25:00+05:30')
    ports={p['id']:p for p in records('ports')}
    departure=utc_time(row['departure'])
    data=archive.load(row['baseline_path'],land,departure)
    def loader(points, mask):
        if points!=row['baseline_path'] or data['metadata']['snapshot_id']!=row['snapshot']:
            raise ValueError('Baseline or weather differs from the selected report')
        return data
    results=[]
    for speed in (9,8):
        for exponent in (2,3):
            tpd=model(speed,departure,exponent).reference_fuel_tpd
            result=optimize_route(ports[row['origin_id']],ports[row['destination_id']],[],
                                  speed_knots=speed,reference_fuel_tpd=tpd,planned_at=departure,
                                  weather=[],voyage_legs=[],forecast_loader=loader)
            b,g=result['baseline'],result['optimized']
            if (not result['evidence']['complete_comparison'] or b['coordinates']!=row['baseline_path']
                or any(p['speed_knots']!=speed or p['land_intersections'] for p in (b,g))
                or any(g['coordinates'][i]!=b['coordinates'][i] for i in (0,-1))):
                raise ValueError('Invalid comparison')
            item=dict(origin=row['origin'],destination=row['destination'],departure=row['departure'],
                      reported_arrival=row['arrival'],speed_kn=speed,custom_rate_tpd=tpd,
                      assumption=f'exploratory_power_{exponent}',snapshot=row['snapshot'])
            for key in ('fuel_t','distance_nm','duration_hours','mean_current_knots'):
                item['baseline_'+key]=b[key]
                item['green_'+key]=g[key]
            item['saving_pct']=result['savings']['fuel_pct']
            results.append(item)
            print(speed,'kn',tpd,'t/day',item['saving_pct'],'%')
    with Path('docs/chennai_equal_speed_check.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--slow',action='store_true',help='Exploratory lower-speed cases only, plus 12 kn control')
    mode.add_argument('--example',action='store_true',help='Full custom-rate check of the 5 December example')
    args=parser.parse_args()
    cases=([(12,None)]+[(s,e) for s in range(8,12) for e in (2,3)]
           if args.slow else [(s,None) for s in MAIN_TPD])
    service=fleet_calls.PortPairs()
    archive=fleet_calls.PastWeather(Offline(),service.folder/'weather',utc_time())
    land=get_land_mask(1)
    if args.example:
        return check_example(archive,land)
    # Reproduce the earlier speed study before the separate path-search overlay.
    report=service.cached()
    now=utc_time()
    report['voyages'],_=fleet_calls.select_calls(report['voyages'],{},now)
    report['daily']=fleet_calls.daily_summary(report['voyages'],fleet_calls.india_day(now))
    rows=[r for r in report['voyages'] if r['status']=='included']
    if not rows:
        raise ValueError('No assessed trips')
    output=[]
    for i,row in enumerate(rows,1):
        output.extend(study(row,rows,archive,land,cases))
        if i%5==0 or i==len(rows):
            print('Assessed',i,'of',len(rows),flush=True)
    target=Path('docs/fleet_low_speed_sensitivity.csv' if args.slow else 'docs/fleet_equal_speed_trials.csv')
    with target.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in output for k in r)))
        writer.writeheader()
        writer.writerows(output)
    print('Report',report['checked'],'arrival dates',report['daily'][0]['date'],report['daily'][-1]['date'])
    for speed,exponent in cases:
        basis='published' if not exponent else f'exploratory_power_{exponent}'
        group=[r for r in output if r['speed_kn']==speed and r['status']=='ok' and r['rate_basis']==basis]
        if len(group)!=len(rows):
            print(speed,'kn',basis,'incomplete',len(group),'of',len(rows))
            continue
        b,g=(math.fsum(r[k] for r in group) for k in ('baseline_t','selected_t'))
        print(speed,'kn',basis,len(group),'trips',round(b,3),round(g,3),round(100*(1-g/b),4),'%')


if __name__=='__main__':
    run()
