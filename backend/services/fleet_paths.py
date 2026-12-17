"""Additional route choices for the 12 kn port-call study, without changing the reference."""
from datetime import timedelta
import hashlib
import json
import math

from shapely.geometry import LineString

from backend.services import shipping_lanes
from backend.services.forecast_environment import utc_time
from backend.services.geospatial import bearing, haversine, project
from backend.services.open_water_search import flank_candidates
from backend.services.passage_fuel import PassageFuel, edge_data
from backend.services.passage_options import straighten
from backend.services.route_environment import RouteEnvironment
from backend.services.route_optimizer import complete_forecasts
from backend.services.vessel_profiles import PROFILES, CARBON

VERSION = 'fleet-paths-1'
PROFILE = PROFILES['chattanooga']
POLYGONS = [s.interior() for s in
            (shipping_lanes.COASTAL, shipping_lanes.OFFSHORE, shipping_lanes.DONDRA)]
LANES = [(p.bounds,p) for p in POLYGONS]


def identity(row):
    keys = ('id','origin_id','destination_id','departure','arrival','snapshot','profile',
            'baseline_path','optimal_path','baseline_t','optimal_t','saved_t','co2_t')
    return hashlib.sha256(json.dumps([VERSION, *(row.get(k) for k in keys)],
                                     separators=(',',':')).encode()).hexdigest()


def points(path):
    return tuple((lat,lon) for lon,lat in path)


def protected(path):
    """Preserve the approach legs and every original lane crossing in order."""
    return tuple(i for i,(a,b) in enumerate(zip(path,path[1:]))
                 if i in (0,len(path)-2) or shipping_lanes.crosses_lane_interior(a,b,LANES))


def sections(path):
    slots = list(range(len(path)))
    parts, fixed, cursor = [], set(), 0
    for i in protected(path):
        if i > cursor:
            parts.append(slots[cursor:i+1])
        parts.append([i,i+1])
        fixed.add((i,i+1))
        cursor = i+1
    return slots, parts, fixed


def networks(path, others, width, spacing):
    """Build cross sections along a checked path, including nearby alternatives."""
    _, parts, fixed = sections(path)
    yield (path[0],),False
    nearby = {p for line in others for p in line[2:-2]}
    for part in parts:
        left,right = part[0],part[-1]
        if (left,right) in fixed:
            yield (path[right],),True
            continue
        walked=0.
        for i in part[1:-1]:
            walked+=haversine(path[i-1],path[i])
            if walked<spacing or haversine(path[i],path[right])<spacing*.45:
                continue
            walked=0.
            center=path[i]
            angle=bearing(path[i-1],path[i+1])
            options=[center]
            for km in width:
                options.extend(project(*center,km,angle+delta) for delta in (90,-90))
            # For a different voyage we only borrow geometry. Include points
            # near this cross section without reversing the direction of travel.
            peers=[]
            for p in nearby:
                d=haversine(center,p)
                if 1<d<=width[-1] and abs(d*math.cos(math.radians(bearing(center,p)-angle)))<spacing*.3:
                    peers.append((d,p))
            options.extend(p for _,p in sorted(peers)[:3])
            yield tuple(dict.fromkeys(options)),False
        yield (path[right],),False


def combine(path, others, width, spacing, fuel, field, blocked):
    """Dynamic programming proposes a linked sequence of detours.

    The midpoint estimate here is only for proposing geometry. All finalists
    are then integrated again at the true passage times from departure.
    """
    layers=networks(path,others,width,spacing)
    next(layers)
    states=[(0.,0.,(path[0],))]
    for options,fixed in layers:
        new=[]
        for end in options:
            best=None
            for spent,hours,chain in states:
                start=chain[-1]
                if start==end or (not fixed and blocked(start,end)):
                    continue
                edge=edge_data(start,end)
                nm=edge['distance_nm']
                if nm<.001:
                    continue
                when=fuel.departure+timedelta(hours=hours+nm/(2*fuel.speed_knots))
                env=field.at(*edge['midpoint'],planned_at=when)
                if not env['complete_environment'] or not env['wind_available']:
                    continue
                leg=fuel.estimate(nm,edge['heading'],env,when)
                if not leg['navigable'] or not leg['waves_available']:
                    continue
                cost=spent+leg['fuel_t']
                if best is None or cost<best[0]:
                    best=(cost,hours+leg['duration_hours'],chain+(end,))
            if best is not None:
                new.append(best)
        if not new:
            return None
        states=new
    # Keep long shortcuts at the same spatial sampling scale as Green Route.
    chain=min(states)[2]
    result=[chain[0]]
    keep={(path[i],path[i+1]) for i in protected(path)}
    for a,b in zip(chain,chain[1:]):
        steps=1 if (a,b) in keep else math.ceil(haversine(a,b)/20)
        result.extend((a[0]+(b[0]-a[0])*k/steps,a[1]+(b[1]-a[1])*k/steps)
                      for k in range(1,steps))
        result.append(b)
    return tuple(result)


def peers(row,rows):
    """Only use accepted tracks in the same direction with identical constraints."""
    paths={}
    for other in rows:
        if (other.get('status')=='included' and other['id']!=row['id']
                and other['origin_id']==row['origin_id'] and other['destination_id']==row['destination_id']
                and other.get('baseline_path')==row.get('baseline_path')
                and other.get('optimal_path')):
            paths[points(other['optimal_path'])]=None
    return tuple(paths)


def expand(row,rows,field,land,weather_id):
    if row.get('status')!='included' or row.get('profile')!=PROFILE.ship_type:
        return None
    fuel=PassageFuel(12,PROFILE.reference_tpd,utc_time(row['departure']),PROFILE)
    baseline,original=points(row['baseline_path']),points(row['optimal_path'])
    if len(original)<2 or (baseline[0],baseline[-1])!=(original[0],original[-1]):
        return None
    def blocked(a,b):
        return land.blocks_cargo_edge(a,b) or shipping_lanes.crosses_lane_interior(a,b,LANES)
    def replay(path):
        run=fuel.evaluate((edge_data(a,b) for a,b in zip(path,path[1:])),field)
        if run and complete_forecasts(run):
            return run
    base,old=replay(baseline),replay(original)
    if not base or not old or any(abs(run['fuel_t']-row[k])>.0001
                                 for run,k in ((base,'baseline_t'),(old,'optimal_t'))):
        return None
    candidates={baseline:base,original:old}
    seen=set(candidates)
    locks=tuple((original[i],original[i+1]) for i in protected(original))
    def consider(path):
        if not path:
            return
        path=tuple(path)
        if path in seen:
            return
        seen.add(path)
        if (len(path)<2 or path[0]!=original[0] or path[-1]!=original[-1]
                or not LineString(path).is_simple
                or tuple((path[i],path[i+1]) for i in protected(path))!=locks
                or any(land.blocks_cargo_edge(a,b) for a,b in zip(path,path[1:]))):
            return
        trial=replay(path)
        if trial:
            candidates[path]=trial
    for path in peers(row,rows):
        consider(path)
    shared=len(candidates)-len({baseline,original})
    def best():
        return min(candidates,key=lambda path:candidates[path]['fuel_t'])
    for width,spacing in [((8,20,40,65,90),38),((4,10,20,35,55),23),((2,5,10,17),12)]:
        seed=best()
        consider(combine(seed,tuple(candidates),width,spacing,fuel,field,blocked))
        seed=best()
        slots,parts,fixed=sections(seed)
        anchors={idx for pair in fixed for idx in pair}
        consider(straighten(slots,anchors,seed,blocked))
        for left,right,part in flank_candidates(slots,parts,fixed,seed,candidates[seed]['segments'],blocked):
            consider(seed[:left]+tuple(part)+seed[right+1:])
    winner=best()
    result=dict(version=VERSION,key=identity(row),paths=len(candidates),shared=shared,
                tested=len(seen),prior_t=row['optimal_t'],weather_id=weather_id,extra_t=0.)
    # A restored archive can reproduce the old costs approximately but still
    # differ. Never substitute such a replay into the published comparison.
    if weather_id!=row['snapshot'] or winner in (original,baseline):
        return result
    run=candidates[winner]
    new=math.fsum(s['fuel_t'] for s in run['segments'])
    if new<row['optimal_t']-1e-8 and new<row['baseline_t']:
        result.update(extra_t=row['optimal_t']-new,optimal_t=new,
                      optimal_nm=round(math.fsum(s['distance_nm'] for s in run['segments']),3),
                      optimal_path=[list(q[::-1]) for q in winner])
    return result


def update(row,record):
    if (not record or row.get('status')!='included' or record.get('version')!=VERSION
            or record.get('key')!=identity(row)):
        return
    stats={key:record[key] for key in ('paths','shared','tested','extra_t','prior_t')}
    stats['matched']=record['weather_id']==row['snapshot']
    if (record['extra_t']<0 or not math.isfinite(record['extra_t'])
            or record['prior_t']!=row['optimal_t'] or not 1<=record['paths']<=record['tested']):
        return
    if record['extra_t']>0:
        chosen=record['optimal_t']
        path=record['optimal_path']
        if (record['weather_id']!=row['snapshot'] or not 0<chosen<min(row['optimal_t'],row['baseline_t'])
                or any(path[i]!=row['baseline_path'][i] for i in (0,-1))
                or not math.isclose(row['optimal_t']-chosen,record['extra_t'],abs_tol=1e-9)):
            return
        row.update(optimal_path=path,optimal_t=chosen,optimal_nm=record['optimal_nm'],
                   saved_t=row['baseline_t']-chosen,
                   co2_t=row['co2_t']+record['extra_t']*CARBON[PROFILE.variable_fuel])
    row['path_search']=stats


def from_weather(data):
    return RouteEnvironment(data['marine'],data['weather'],max_distance_km=100,require_wave_parameters=True)
