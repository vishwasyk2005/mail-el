"""Replay the 51 published port-call comparisons at 9 knots, without touching live data."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
from functools import lru_cache
import json
import math
from pathlib import Path

from shapely.geometry import LineString

from backend.services import fleet_calls, fleet_paths
from backend.services.data_catalog import records
from backend.services.forecast_environment import utc_time
from backend.services.geospatial import get_land_mask
from backend.services.passage_fuel import PassageFuel, edge_data
from backend.services.route_environment import RouteEnvironment
from backend.services.route_optimizer import complete_forecasts, optimize_route
from scripts.compare_fleet_speeds import Offline, eligible, model, weather_data
from scripts.refresh_route_forecasts import write_atomic

SPEED = 9
ROOT = Path('.run/fleet-nine-knots')
DOCS = Path('docs')


def sample():
    with (DOCS/'fleet_path_comparison.csv').open(encoding='utf8') as f:
        prior = {r['trip']: r for r in csv.DictReader(f)}
    # Keep the exact sample across future refreshes of the rolling dashboard.
    frozen=ROOT/'cohort.json'
    report=json.loads(frozen.read_bytes()) if frozen.exists() else fleet_calls.PortPairs().cached()
    rows = [r for r in report['voyages'] if r['id'] in prior and r['status']=='included']
    if len(rows)!=51 or {r['id'] for r in rows} != set(prior):
        raise ValueError('The original cohort is no longer available')
    for row in rows:
        if row['baseline_t'] != float(prior[row['id']]['baseline_t']):
            raise ValueError('Changed route baseline')
    if not frozen.exists():
        write_atomic(frozen,{'checked':report['checked'],'voyages':rows})
    return sorted(rows, key=lambda r: -r['baseline_t'])


@lru_cache
def ports():
    return {p['id']: p for p in records('ports')}


def load(row):
    archive = fleet_calls.PastWeather(Offline(), fleet_calls.ROOT/'weather',
                                     utc_time('2026-12-17T02:00:00Z'))
    return weather_data(row, archive, get_land_mask(1))


def cache(row):
    return ROOT/(fleet_paths.identity(row)+'.json')


def custom_search(row):
    """Repeat the original Chennai experiment for each historical departure."""
    data = load(row)
    departure = utc_time(row['departure'])
    snapshot = data['metadata']['snapshot_id']
    def loader(points, mask):
        if points != row['baseline_path']:
            raise ValueError('Reference path changed for '+row['id'])
        return data
    result = optimize_route(ports()[row['origin_id']], ports()[row['destination_id']], [],
                            speed_knots=SPEED, reference_fuel_tpd=model(SPEED,departure,2).reference_fuel_tpd,
                            planned_at=departure, weather=[], voyage_legs=[], forecast_loader=loader)
    base, green = result['baseline'], result['optimized']
    if (base['coordinates']!=row['baseline_path'] or not result['evidence']['complete_comparison']
            or any(p['land_intersections'] or p['speed_knots']!=SPEED
                   or utc_time(p['departure_time'])!=departure for p in (base,green))
            or any(base['coordinates'][i]!=green['coordinates'][i] for i in (0,-1))):
        raise ValueError('Invalid search for '+row['id'])
    write_atomic(cache(row), dict(snapshot=snapshot, path=green['coordinates'],
        baseline=base['fuel_t'], selected=green['fuel_t'], pct=result['savings']['fuel_pct'],
        candidates=[c['coordinates'] for c in result['candidates']]))
    return result['savings']['fuel_pct']


def batch(fn, rows, workers):
    if not rows:
        return
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(fn, r):r for r in rows}
        for i, job in enumerate(as_completed(pending), 1):
            r = pending[job]
            print(i, len(rows), r['origin'], r['destination'], job.result(), flush=True)


def lane(row):
    return row['origin'], row['destination']


@lru_cache
def priority():
    # Allocate extra search effort by fuel demand alone, before looking at savings.
    totals=Counter()
    with (DOCS/'fleet_low_speed_sensitivity.csv').open(encoding='utf8') as f:
        for r in csv.DictReader(f):
            if r['speed_kn']=='9' and r['rate_basis']=='exploratory_power_2':
                totals[lane(r)]+=float(r['baseline_t'])
    return {route for route, _ in totals.most_common(6)}


@lru_cache
def pool():
    paths=json.loads(fleet_calls.SEED.with_name('fleet_path_search.json').read_bytes())['trips']
    rows=sample()
    for r in rows:
        full=json.loads(cache(r).read_bytes())
        r['custom']=full['path']
        r['previous']=r['optimal_path']
        fleet_paths.update(r,paths[r['id']])
    return rows


def alternatives(row):
    for r in pool():
        if (lane(row)==lane(r) and r['baseline_path']==row['baseline_path']):
            for key in ('custom','previous','optimal_path'):
                yield fleet_paths.points(r[key])


def locks(path):
    return tuple((path[i],path[i+1]) for i in fleet_paths.protected(path))


def refine(row):
    """Build a shared set of paths. Recalculate every score in its own model."""
    data=load(row)
    raw=json.loads(cache(row).read_bytes())
    if data['metadata']['snapshot_id']!=raw['snapshot']:
        raise ValueError('Archived weather changed')
    dep=utc_time(row['departure'])
    field=fleet_paths.from_weather(data)
    custom=RouteEnvironment(data['marine'],data['weather'],max_distance_km=100)
    vessel=model(SPEED,dep,2)
    models={'custom':(PassageFuel(SPEED,vessel.reference_fuel_tpd,dep),custom),
            'vessel':(vessel,field),'vessel_cubic':(model(SPEED,dep,3),field)}
    land=get_land_mask(1)
    base,first=map(fleet_paths.points,(row['baseline_path'],raw['path']))
    direct=fleet_paths.points(row['optimal_path'])
    # Preserve the approaches and lane crossings accepted by the original graph.
    accepted={locks(p) for p in (base,first,direct)}
    seen=set()
    costs={name:{} for name in models}
    def blocked(a,b):
        return (land.blocks_cargo_edge(a,b) or
                fleet_paths.shipping_lanes.crosses_lane_interior(a,b,fleet_paths.LANES))
    def consider(p):
        if not p or tuple(p) in seen:
            return
        p=tuple(p)
        seen.add(p)
        if ((p[0],p[-1])!=(base[0],base[-1]) or locks(p) not in accepted
                or not LineString(p).is_simple or any(land.blocks_cargo_edge(a,b) for a,b in zip(p,p[1:]))):
            return
        for name,(fuel,weather) in models.items():
            trial=eligible(fuel,weather,p)
            if trial:
                costs[name][p]=(trial['fuel_t'],trial['duration_hours'])
    def best(name):
        return min(costs[name],key=costs[name].get)
    for p in (base,first,direct):
        consider(p)
    if any(base not in scores or first not in scores for scores in costs.values()):
        raise ValueError('Could not evaluate the reference and custom paths for '+row['id'])
    for path, key in ((base,'baseline'),(first,'selected')):
        if abs(costs['custom'][path][0]-raw[key])>.00051:
            raise ValueError('Failed to reproduce custom fuel')
    for p in raw['candidates']:
        consider(fleet_paths.points(p))
    for p in alternatives(row):
        consider(p)
    high=lane(row) in priority()
    stages=[((8,20,40,65,90),38),((4,10,20,35,55),23),((2,5,10,17),12)]
    if high:
        stages.extend([((5,15,30,50,75,100),32),((2,5,9,14,22),16),((1,3,6,10),9)])
    for i,(width,spacing) in enumerate(stages):
        # Search both cost surfaces. Use a bounded set of peer waypoints.
        peers=tuple(dict.fromkeys((base,first,direct,*(best(k) for k in models),*alternatives(row))))
        for name in ('vessel','custom'):
            seed=best(name)
            if high and i==3:
                seed=base
            fuel,weather=models[name]
            consider(fleet_paths.combine(seed,peers,width,spacing,fuel,weather,blocked))
            seed=best(name)
            slots,parts,fixed=fleet_paths.sections(seed)
            anchors={n for edge in fixed for n in edge}
            consider(fleet_paths.straighten(slots,anchors,seed,blocked))
            if i in (0,2,4):
                segments=eligible(fuel,weather,seed)['segments']
                for left,right,part in fleet_paths.flank_candidates(slots,parts,fixed,seed,segments,blocked):
                    consider(seed[:left]+tuple(part)+seed[right+1:])
    window=(utc_time(row['arrival'])-dep).total_seconds()/3600
    results=[]
    paths={}
    for name,scores in costs.items():
        path=best(name)
        b,h=scores[base]
        g,t=scores[path]
        paths[name]=[p[::-1] for p in path]
        results.append(dict(trip=row['id'],origin=row['origin'],destination=row['destination'],
            departure=row['departure'],reported_arrival=row['arrival'],model=name,
            speed_kn=SPEED,calm_tpd=models[name][0].reference_fuel_tpd,
            snapshot=raw['snapshot'],restored=raw['snapshot']!=row['snapshot'],priority=high,
            paths=len(scores),baseline_t=b,initial_path_t=scores[first][0],green_t=g,
            saved_t=b-g,saving_pct=100*(b-g)/b,available_hours=window,baseline_hours=h,
            green_hours=t,baseline_on_time=h<=window,green_on_time=t<=window,
            fits_both=max(h,t)<=window,source=row['source']))
    write_atomic(cache(row).with_suffix('.refined.json'),dict(items=results,paths=paths))
    return [round(r['saving_pct'],3) for r in results]


def totals(group):
    b,g,first=(math.fsum(r[k] for r in group) for k in ('baseline_t','green_t','initial_path_t'))
    if not b:
        raise ValueError('A positive baseline is required')
    return dict(trips=len(group),baseline_t=b,first_search_t=first,
                first_pct=100*(b-first)/b,green_t=g,saved_t=b-g,saving_pct=100*(b-g)/b,
                extra_kg=1000*(first-g),improved=sum(r['green_t']<r['initial_path_t']-1e-8 for r in group),
                baseline_on_time=sum(r['baseline_on_time'] for r in group),
                green_on_time=sum(r['green_on_time'] for r in group),
                both_on_time=sum(r['fits_both'] for r in group),paths=sum(r['paths'] for r in group))


def export(name, rows):
    with (DOCS/name).open('w',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def verify(row):
    """Re-evaluate saved paths from scratch before reporting a fleet percentage."""
    result=json.loads(cache(row).with_suffix('.refined.json').read_bytes())
    trial=json.loads(cache(row).read_bytes())
    data=load(row)
    dep=utc_time(row['departure'])
    window=(utc_time(row['arrival'])-dep).total_seconds()/3600
    land=get_land_mask(1)
    base,initial,previous=map(fleet_paths.points,(row['baseline_path'],trial['path'],row['optimal_path']))
    allowed={locks(p) for p in (base,initial,previous)}
    for item in result['items']:
        name=item['model']
        if item['snapshot']!=data['metadata']['snapshot_id']:
            raise ValueError('Weather mismatch')
        custom=name=='custom'
        fuel=PassageFuel(9,8.625,dep) if custom else model(9,dep,3 if name=='vessel_cubic' else 2)
        weather=RouteEnvironment(data['marine'],data['weather'],100,require_wave_parameters=not custom)
        green=fleet_paths.points(result['paths'][name])
        for p,key in ((base,'baseline'),(green,'green'),(initial,'initial_path')):
            if ((p[0],p[-1])!=(base[0],base[-1]) or not LineString(p).is_simple
                    or locks(p) not in allowed or any(land.blocks_cargo_edge(a,b) for a,b in zip(p,p[1:]))):
                raise ValueError('Invalid route geometry')
            run=fuel.evaluate((edge_data(a,b) for a,b in zip(p,p[1:])),weather)
            if (not run or not complete_forecasts(run)
                    or abs(run['fuel_t']-item[key+'_t'])>1e-8
                    or any(s['reference_speed_knots']!=9 for s in run['segments'])):
                raise ValueError('Fuel replay failed')
            if key!='initial_path' and (abs(run['duration_hours']-item[key+'_hours'])>1e-8
                    or (run['duration_hours']<=window)!=item[key+'_on_time']):
                raise ValueError('Timing replay failed')
    return 'verified'


def report(rows):
    groups={name:[] for name in ('custom','vessel','vessel_cubic')}
    details=[]
    for row in rows:
        replay=json.loads(cache(row).with_suffix('.refined.json').read_bytes())
        by_name={r['model']:r for r in replay['items']}
        if set(by_name)!=set(groups) or len(replay['items'])!=len(groups):
            raise ValueError('Missing or duplicate comparison')
        out={k:by_name['custom'][k] for k in ('trip','origin','destination','departure',
            'reported_arrival','available_hours','speed_kn','priority','snapshot','restored','source')}
        for name, group in groups.items():
            r=by_name[name]
            if (r['trip']!=row['id'] or r['speed_kn']!=9 or r['snapshot']!=out['snapshot']
                    or not 0<r['green_t']<=min(r['baseline_t'],r['initial_path_t'])):
                raise ValueError('Invalid paired trip')
            group.append(r)
            out.update({name+'_'+k:r[k] for k in ('calm_tpd','paths','baseline_t','initial_path_t',
                'green_t','saved_t','saving_pct','baseline_hours','green_hours','green_on_time','fits_both')})
        details.append(out)
    summaries=[]
    for name,group in groups.items():
        overall=totals(group)
        print(name,overall)
        if name=='custom':
            print('High fuel routes',totals([r for r in group if r['priority']]))
        summaries.append(dict(model=name,origin='All',destination='All',priority='',**overall))
        by_route=[]
        for key in sorted(set(map(lane,group))):
            subset=[r for r in group if lane(r)==key]
            by_route.append(dict(model=name,origin=key[0],destination=key[1],
                                 priority=key in priority(),**totals(subset)))
        summaries.extend(sorted(by_route,key=lambda r:-r['baseline_t']))
    export('fleet_9kn_voyages.csv',details)
    export('fleet_9kn_routes.csv',summaries)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--resume', action='store_true', help='Reuse local full-search results')
    args=parser.parse_args()
    rows=sample()
    batch(custom_search, [r for r in rows if not args.resume or not cache(r).exists()], args.workers)
    batch(refine,[r for r in rows if not args.resume or not cache(r).with_suffix('.refined.json').exists()],
          args.workers)
    batch(verify, rows, args.workers)
    report(rows)


if __name__=='__main__':
    main()
