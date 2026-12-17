"""Potential savings for recorded domestic legs, grouped by actual arrival day in India."""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import logging
import math
import threading

from backend.services.data_catalog import records, read_json
from backend.services.fleet_forecasts import ROOT, available_forecasts, departure_field
from backend.services.fleet_tracks import fleet_ships
from backend.services.forecast_environment import iso, utc_time
from backend.services.geospatial import haversine
from backend.services.route_optimizer import optimize_route, RouteUnavailable
from backend.services.vessel_profiles import PROFILES
from backend.services.voyage_tracks import extract_legs
from scripts.refresh_route_forecasts import write_atomic

logger = logging.getLogger(__name__)
IST = timezone(timedelta(hours=5,minutes=30))
DAY = timedelta(days=1)
PROXIES = {'container':'chattanooga', 'tanker':'damia', 'bulk carrier':'jinling-confidence'}
VERSION = 'fleet-1'
REASONS = {
    'class':'Vessel class unknown or unsupported',
    'conflict':'Conflicting vessel reports',
    'weather':'No matching departure forecast',
    'partial':'Incomplete forecast during voyage',
    'route':'Track or route failed model checks',
    'error':'Replay failed. Retry the analysis.',
    'pending':'Awaiting replay',
    'included':'Included',
}


def india_day(at):
    return at.astimezone(IST).date()


def _id(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True,default=str).encode()).hexdigest()


def inventory(day, now, ships, conflicts, ports):
    # The first slow arrival fix dates each leg. The 10-minute port stay
    # confirming that arrival is allowed to finish after midnight.
    first = day - 29 * DAY
    start = datetime.combine(first,time.min,IST)
    end = min(now, datetime.combine(day + DAY,time.min,IST))
    cutoff = min(now, end + timedelta(hours=1))
    regional = [p for p in ports if -3 <= float(p['latitude']) <= 28 and 57 <= float(p['longitude']) <= 98]
    domestic = {str(p['id']):p for p in regional if p.get('country_code') in ('IND','IN') or p.get('country')=='India'}
    days = {first+i*DAY:{'date':str(first+i*DAY),'reports':0,'vessels':set(),'voyages':[]} for i in range(30)}
    latest, cells = None, defaultdict(set)
    near_port, local_ships = defaultdict(set), set()
    locations = [(p['name'],(float(p['latitude']),float(p['longitude']))) for p in domestic.values()]
    for m, positions in ships.items():
        for f in positions:
            if f.time > now:
                continue
            if latest is None or f.time > latest:
                latest = f.time
            if not start <= f.time < end:
                continue
            d = india_day(f.time)
            days[d]['reports'] += 1
            days[d]['vessels'].add(m)
            if d == day:
                cells[tuple(math.floor(v*4)/4+.125 for v in f.point)].add(m)
                candidates = ((haversine(f.point,pt),name) for name,pt in locations
                              if abs(pt[0]-f.point[0]) < .25 and abs(pt[1]-f.point[1]) < .3)
                distance, name = min(candidates, default=(math.inf,None))
                if distance <= 25:
                    near_port[name].add(m)
                    local_ships.add(m)
    jobs, seen = {}, set()
    # Include neighbouring countries when identifying stops. A foreign call
    # must never be erased to manufacture a domestic passage.
    for leg in extract_legs(ships, regional, cutoff):
        departure, arrival = leg.fixes[0].time, leg.fixes[-1].time
        if not (start <= arrival < end and leg.origin in domestic and leg.destination in domestic):
            continue
        identity = (leg.mmsi,leg.origin,leg.destination,departure,arrival)
        if identity in seen:
            continue
        seen.add(identity)
        profile = PROXIES.get(leg.vessel_class)
        origin, dest = domestic[leg.origin], domestic[leg.destination]
        key = _id([VERSION,identity,leg.fixes,profile,origin,dest])
        reason = 'pending' if profile else 'class'
        if any((leg.mmsi,f.time) in conflicts for f in leg.fixes):
            reason = 'conflict'
        if reason == 'pending':
            jobs[key] = (leg,origin,dest,PROFILES[profile])
        row = {'id':key,'ship':leg.fixes[0].name or leg.mmsi,'mmsi':leg.mmsi,
               'origin':origin['name'],'destination':dest['name'],'departure':iso(departure),
               'arrival':iso(arrival),'reports':len(leg.fixes),'kind':leg.vessel_class or None,
               'profile':PROFILES[profile].ship_type.title() if profile else None,'status':reason,
               'sources':sorted({f.source for f in leg.fixes})}
        days[india_day(arrival)]['voyages'].append(row)
    return days,jobs,{'ports':len(domestic),'latest':iso(latest),'nearby':len(local_ships),
                      'near_ports':sorted([(p,len(ids)) for p,ids in near_port.items()],key=lambda x:-x[1]),
                      'cells':[[lon,lat,len(ids)] for (lat,lon),ids in cells.items()]}


def evaluate(leg, origin, destination, profile, field):
    """One actual track as the only baseline. Never choose a high-burn comparator."""
    if field is None:
        return {'status':'weather'}
    try:
        result = optimize_route(origin,destination,field['marine'],12,profile.reference_tpd,
                weather=field['weather'],vessel_profile_id=profile.id,planned_at=leg.fixes[0].time,
                voyage_legs=[leg],require_direct_track=True,recorded_forecast_loader=lambda *_:field)
    except RouteUnavailable:
        return {'status':'route'}
    baseline, green = result['baseline'], result['optimized']
    source = baseline['route_source']
    if (source['type'] != 'direct' or len(source['legs']) != 1 or
            source['legs'][0]['mmsi'] != leg.mmsi or source['legs'][0]['arrival'] != iso(leg.fixes[-1].time)
            or any(baseline['coordinates'][i] != green['coordinates'][i] for i in (0,-1))
            or any(path['speed_knots'] != 12 or utc_time(path['departure_time']) != leg.fixes[0].time
                   or path['land_intersections'] for path in (baseline,green))):
        return {'status':'route'}
    if not result['evidence']['complete_comparison'] or not all(
            p['has_complete_forecasts'] for p in (baseline,green)):
        return {'status':'partial'}
    return passage_totals(baseline, green, profile, field)


def passage_totals(baseline, green, profile, field):
    """Shared arithmetic only. Evidence checks belong to each independent report."""
    def totals(path):
        # Avoid multiplying rounded route totals across the fleet.
        fuel = math.fsum(v['fuel_t'] for v in path['voyage_conditions'])
        fixed = math.fsum(v['duration_hours'] for v in path['voyage_conditions'])*profile.fixed_tpd/24
        desc = profile.describe()
        co2 = (fuel-fixed)*desc['variable_co2_factor'] + fixed*desc['fixed_co2_factor']
        return fuel,co2,fixed
    base, base_co2, base_fixed = totals(baseline)
    optimal, opt_co2, opt_fixed = totals(green)
    if not all(math.isfinite(v) and v > 0 for v in (base,optimal,base_co2,opt_co2)):
        return {'status':'route'}
    return {'status':'included','baseline_t':base,'optimal_t':optimal,
            **({'mgo_saved_t':base_fixed-opt_fixed} if profile.fixed_fuel=='MGO' else {}),
            'saved_t':base-optimal,'co2_t':base_co2-opt_co2,
            'baseline_nm':baseline['distance_nm'],'optimal_nm':green['distance_nm'],
            'baseline_path':baseline['coordinates'],'optimal_path':green['coordinates'],
            'snapshot':field['metadata']['snapshot_id'],'download':field['metadata']['last_download']}


def summarise(day):
    rows = day['voyages']
    used = [v for v in rows if v['status']=='included']
    result = {'date':day['date'],'reports':day['reports'],'ships':len(day['vessels']),
              'completed':len(rows),'included':len(used),'pending':sum(v['status']=='pending' for v in rows)}
    for k in ('baseline_t','optimal_t','saved_t','co2_t'):
        result[k] = math.fsum(r[k] for r in used) if used else None
    # Port-call simulations use a single container profile. AIS tracks can
    # also include all-MDO tankers and HFO/MGO bulk carriers.
    result['mdo_saved_t'] = math.fsum(r['saved_t'] for r in used if r.get('kind')=='tanker')
    bulk = [r for r in used if r.get('kind')=='bulk carrier']
    result['mgo_saved_t'] = (math.fsum(r['mgo_saved_t'] for r in bulk)
                             if all('mgo_saved_t' in r for r in bulk) else None)
    result['percent'] = result['saved_t'] / result['baseline_t'] * 100 if used else None
    return result


class FleetImpact:
    """One background worker for the last 30 arrival days. No mission writes."""
    def __init__(self, folder=ROOT):
        self.folder = folder
        self.lock = threading.Lock()
        self.running = False
        self.failed = set()
        self.stop = threading.Event()

    def _cache(self, key):
        return self.folder / 'replays' / (key + '.json')

    def _run(self, jobs):
        try:
            releases = available_forecasts()
            for key, job in jobs:
                if self.stop.is_set():
                    return
                try:
                    result = evaluate(*job,departure_field(job[0],releases))
                    write_atomic(self._cache(key),result)
                except Exception:
                    logger.exception('Fleet replay failed for %s',key[:12])
                    self.failed.add(key)
        except Exception:
            self.failed.update(k for k,_ in jobs)
            logger.exception('Fleet archive could not be indexed')
        finally:
            with self.lock:
                self.running = False

    def report(self, day=None, *, analyse=False, now=None):
        now = now or utc_time()
        today = india_day(now)
        if day and day > today:
            raise ValueError('Choose today or an earlier arrival date in India.')
        ships, conflicts = fleet_ships()
        latest = max((f.time for group in ships.values() for f in group if f.time<=now),default=None)
        day = day or (india_day(latest) if latest else today)
        days,jobs,meta = inventory(day,now,ships,conflicts,records('ports'))
        waiting = []
        for d in reversed(days.values()):
            for row in d['voyages']:
                key = row['id']
                if key not in jobs:
                    continue
                try:
                    saved = json.loads(self._cache(key).read_bytes())
                except (ValueError,OSError):
                    saved = None
                if saved and not (analyse and saved['status'] in ('weather','partial')):
                    row.update(saved)
                elif key in self.failed and not analyse:
                    row['status'] = 'error'
                else:
                    waiting.append((key,jobs[key]))
        with self.lock:
            if analyse and waiting and not self.running:
                self.failed.clear()
                self.running = True
                threading.Thread(target=self._run,args=(waiting,),name='fleet-replay',daemon=True).start()
            active = self.running
        history = [summarise(d) for d in days.values()]
        return {**meta,'day':str(day),'today':str(today),'latest_day':str(india_day(latest)) if latest else None,
                'daily':history,'voyages':days[day]['voyages'],'reasons':REASONS,
                'running':active,'pending':len(waiting),'speed':12,
                'scope':'Domestic voyages by arrival day, IST','source_count':len(ships),
                'port_calls':read_json('fleet_port_calls.json',{}).get('daily',[])}
