"""Separate retrospective 12 kn simulations for adjacent public port calls.

A port pair supplies times and places only. Never write a simulated position,
route or saving into the AIS archive, FleetImpact.report or mission totals.
"""
import hashlib
import html
import json
import logging
import re
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

import httpx

from backend import config
from backend.services import fleet_paths
from backend.services.data_catalog import records
from backend.services.fleet_impact import IST, india_day, passage_totals, summarise
from backend.services.forecast_environment import iso, utc_time
from backend.services.geospatial import get_land_mask, haversine
from backend.services.route_forecasts import corridor_points
from backend.services.route_optimizer import optimize_route, RouteUnavailable
from backend.services.vessel_profiles import PROFILES
from scripts.refresh_route_forecasts import MARINE_URL, WIND_URL, WIND_FIELDS, write_atomic

logger = logging.getLogger(__name__)
ROOT = config.CACHED / 'fleet' / 'port_pairs'
SEED = config.PROCESSED / 'fleet_cases' / 'port_pairs.json'
# Fixed public sources. No URL, vessel name or itinerary is accepted from a request.
WATCH = {
    'one-motivator': '9475624',
    'dp-world-jeddah': '9972787',
    'esl-mombasa': '9848778',
    'wan-hai-312': '9248693',
    'tirua': '9612882',
    'kapitan-abonosimov': '9936496',
    'msc-romane': '9745653',
    'cma-cgm-fort-st-georges': '9261918',
    'dp-world-indus': '9571325',
    'ssl-gujarat': '9137533',
    'msc-mundra-viii': '9294989',
    'ssf-dynamic': '9329631',
    'zhong-gu-tai-yuan': '9933860',
    'kota-nipah': '9593696',
    'seaspan-brilliance': '9685334',
    'maersk-florence': '9969053',
    'kmtc-nhava-sheva': '9375501',
    # Additional container ships with a published domestic pair in the December review.
    'ssl-bharat': '9141314',
    'ssl-mumbai': '9137545',
    'sm-kaveri': '9236042',
    'ssl-krishna': '9239898',
    'dp-world-chennai': '9326782',
    'spirit-of-bertram': '9673642',
    'ever-brave': '9784130',
    'ts-singapore': '9464687',
    'interasia-momentum': '9400825',
    'wan-hai-361': '9554688',
    'wan-hai-317': '9342712',
    'snl-haikou': '9936862',
    'sitc-cagayan': '9845740',
    'sol-promise': '9363156',
    'one-recommendation': '9952713',
    'msc-justice-viii': '9450351',
    'sm-mahi': '9236511',
    'kmtc-dubai': '9723928',
    'ever-lenient': '9604146',
    'msc-shrinika-v': '9292230',
    'marsa-zenith': '9238698',
    'gulf-barakah': '9464314',
    'msc-regulus': '9465291',
    'ren-jian-26': '9450947',
    'kmtc-mundra': '9347449',
}
PORTS = {
    'INNSA':'jawaharlal-nehru-port-1730088461', 'INMUN':'nga-745',
    'INMAA':'chennai', 'INVTZ':'visakhapatnam-1730089189', 'INNML':'mangaluru',
    'INCOK':'kochi', 'INHZR':'nga-301', 'INTUT':'tuticorin-1730087497',
    'INPAV':'nga-980', 'INIXY':'kandla-1730088745', 'INBOM':'mumbai',
    'INENR':'nga-742', 'INHLD':'nga-1124', 'INCCU':'kolkata', 'INPRT':'nga-1011',
}
STAMP = r'([A-Z][a-z]{2}) (\d{1,2}), (\d{4}), (\d{2}):(\d{2})(?![\d]| \(approximate\))'
MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
SOURCE = 'https://skypace.com/vessels/'
DAYS = 30
VERSION = 'port-pair-1'


def _time(event, line):
    found = re.search(r'\b' + event + ' ' + STAMP, line)
    if found:
        month, day, year, hour, minute = found.groups()
        return datetime(int(year), MONTHS.index(month)+1, int(day), int(hour), int(minute), tzinfo=IST)


def parse_calls(page, slug, now):
    """Use only the dated history in port local time. Schedules and ETAs never qualify."""
    imo = WATCH[slug]
    title = re.search(r'<title>([^<]+?) \(IMO (\d{7})\)', page)
    history = re.search(r'<p data-past-calls-tz>port local time</p>\s*<ul data-past-calls>(.*?)</ul>', page, re.S)
    if not title or title[2] != imo or not history or '<dt>Vessel type</dt><dd>Container Ship</dd>' not in page:
        raise ValueError('Unconfirmed vessel, class or history format')
    # Preserve every intervening call, including unknown and foreign ports.
    calls = []
    for part in re.findall(r'<li\b[^>]*>(.*?)</li>', history[1], re.S):
        line = html.unescape(part.split('<')[0].split(';')[0])
        code = re.search(r'\((IN[A-Z0-9]{3})\)', line.partition(':')[0])
        calls.append((PORTS.get(code[1]) if code else None, line))
    if not calls or len(calls) != len(re.findall(r'<li\b',history[1])):
        raise ValueError('Incomplete port call list')
    rows = []
    for (dest, last), (origin, first) in zip(calls, calls[1:]):
        if not origin or not dest or dest == origin:
            continue
        departed = _time('departed', first)
        # A destination ETA or an anchorage sighting alone is insufficient.
        moored = _time('moored', last)
        arrived = moored or _time('arrived', last)
        if not departed or not arrived or not departed < arrived <= now:
            continue
        if not 0 <= (india_day(now)-india_day(arrived)).days < DAYS:
            continue
        if arrived - departed > timedelta(days=10):
            continue
        rows.append(dict(id=imo+'-'+iso(departed), imo=imo, ship=html.unescape(title[1]),
                         origin_id=origin, destination_id=dest,
                         departure=iso(departed), arrival=iso(arrived),
                         event='moored' if moored else 'arrived', profile='Container ship',
                         source=SOURCE+slug, checked=iso(now)))
    return rows


MARINE_FIELDS = 'wave_height,wave_direction,wave_period,ocean_current_velocity,ocean_current_direction'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def public_response(client, url, **kwargs):
    """Retry a dropped connection or temporary upstream outage once."""
    try:
        return client.get(url, **kwargs).raise_for_status()
    except httpx.HTTPStatusError as error:
        if error.response.status_code not in (502, 503, 504):
            raise
    except httpx.TransportError:
        pass
    time.sleep(1)
    return client.get(url, **kwargs).raise_for_status()


class PastWeather:
    """Fetch hourly model values for past dates, outside the operational forecast archive."""
    def __init__(self, client, folder, now):
        self.client, self.folder, self.now = client, folder, now
        self.prior_passages = ()
        self.units = 0
        self.start = time.monotonic()

    def fetch(self, url, fields, points, start, end):
        params = dict(latitude=','.join(str(p[0]) for p in points),
                      longitude=','.join(str(p[1]) for p in points),
                      timezone='UTC', cell_selection='sea', hourly=fields,
                      start_date=str(start), end_date=str(end))
        if url == WIND_URL:
            params['wind_speed_unit'] = 'ms'
        path = self.folder / (digest([url,params])+'.json')
        if path.exists():
            return json.loads(path.read_bytes())
        # Leave headroom for other Open-Meteo requests from this installation.
        if self.units + len(points) > 420:
            time.sleep(max(0, 61 - (time.monotonic()-self.start)))
            self.start, self.units = time.monotonic(), 0
        self.units += len(points)
        result = public_response(self.client, url, params=params).json()
        rows = result if isinstance(result, list) else [result]
        if len(rows) != len(points):
            raise ValueError('Partial weather response')
        for r in rows:
            if r.get('utc_offset_seconds') != 0 or not r.get('hourly',{}).get('time'):
                raise ValueError('Missing hourly UTC data')
            r['downloaded_at'] = iso(utc_time())
        if end < self.now.date():
            write_atomic(path, rows)
        return rows

    def load(self, coordinates, land, departure):
        points, spacing = corridor_points(coordinates, land, spacing_km=45, width_km=40, max_points=81)
        nm = sum(haversine(a[::-1], b[::-1]) for a,b in zip(coordinates, coordinates[1:]))/1.852
        end = min(self.now.date(), (departure+timedelta(hours=nm/12*1.5+12)).date())
        data = {}
        for kind, url, fields in (('marine',MARINE_URL,MARINE_FIELDS), ('weather',WIND_URL,WIND_FIELDS)):
            rows = []
            for i in range(0, len(points), 30):
                rows.extend(self.fetch(url, fields, points[i:i+30], departure.date(), end))
            # Disallow even a nearest-hour lookup after the analysis cutoff.
            for r in rows:
                hours = r['hourly']
                n = sum(utc_time(t) <= self.now for t in hours['time'])
                r['hourly'] = {key:series[:n] for key,series in hours.items()}
            data[kind] = rows
        times = [r['downloaded_at'] for rows in data.values() for r in rows]
        data['metadata'] = dict(snapshot_id=digest(data)[:20], corridor_status='AVAILABLE',
                                first_download=min(times), last_download=max(times), spacing_km=spacing)
        return data


def screen_time(row, baseline_nm):
    """Prototype plausibility filter, independent of fuel use or direction of savings."""
    elapsed = (utc_time(row['arrival'])-utc_time(row['departure'])).total_seconds()/3600
    sailing = baseline_nm / 12
    # Delays, missing calls and speed differences cannot be disambiguated here.
    if elapsed > 2 * sailing + 24 or elapsed < sailing * .4:
        return {'status':'timing', 'elapsed_hours':round(elapsed, 1),
                'nominal_hours':round(sailing, 1)}


def assess(row, ports, archive):
    departure = utc_time(row['departure'])
    model = PROFILES['chattanooga']
    field = {}

    def loader(coordinates, land):
        field.update(archive.load(coordinates, land, departure))
        return field

    try:
        result = optimize_route(ports[row['origin_id']], ports[row['destination_id']], [],
            speed_knots=12, reference_fuel_tpd=model.reference_tpd, planned_at=departure,
            weather=[], vessel_profile_id=model.id, voyage_legs=[], forecast_loader=loader)
    except RouteUnavailable:
        return {'status':'route'}
    except (httpx.HTTPError, ValueError, OSError):
        logger.warning('Port-call weather unavailable for %s', row['id'], exc_info=True)
        return {'status':'weather'}
    base, green = result['baseline'], result['optimized']
    source = base['route_source']
    if (source['type'] != 'estimated' or not source.get('traffic_density',{}).get('used')
            or any(base['coordinates'][i] != green['coordinates'][i] for i in (0,-1))
            or any(p['land_intersections'] or p['speed_knots'] != 12 or
                   utc_time(p['departure_time']) != departure for p in (base,green))):
        return {'status':'route'}
    timing = screen_time(row, base['distance_nm'])
    if timing:
        return timing
    if any(utc_time(p['arrival_time']) > archive.now for p in (base, green)):
        return {'status':'recent'}
    if not result['evidence']['complete_comparison'] or not all(
            p['has_complete_forecasts'] for p in (base, green)):
        return {'status':'partial'}
    totals = passage_totals(base, green, model, field)
    if totals['status']=='included' and field:
        candidate = {**row, **totals}
        try:
            result = fleet_paths.expand(candidate, archive.prior_passages,
                fleet_paths.from_weather(field), get_land_mask(1), totals['snapshot'])
            fleet_paths.update(candidate, result)
            if 'path_search' in candidate:
                return {key:candidate[key] for key in (*totals, 'path_search')}
        except Exception:
            # A failed extra search must not remove a previously assessed trip.
            logger.exception('Retaining original comparison for %s', row['id'])
    return totals


REASONS = {
    'timing': 'Unusual time between calls',
    'included': 'Assessed', 'route': 'Route checks failed', 'partial': 'Incomplete weather coverage',
    'recent': 'Waiting for past weather', 'weather': 'Weather unavailable',
    'error': 'Calculation failed', 'conflict': 'Conflicting port calls',
}


def read_report(path):
    try:
        report = json.loads(path.read_bytes())
        if report.get('version') == VERSION and isinstance(report.get('voyages'), list):
            return report
    except (OSError, ValueError):
        pass
    return {}


def select_calls(previous, fetched, now):
    """A successful history replaces that ship's old list, including corrections.
    Keep dated results for temporarily unavailable sources. Do not count overlaps.
    """
    seen, conflict = {}, set()
    retained = [r for r in previous if r['source'].removeprefix(SOURCE) not in fetched]
    for row in retained + [r for group in fetched.values() for r in group]:
        slug = row['source'].removeprefix(SOURCE)
        if row['source'] != SOURCE+slug or WATCH.get(slug) != row['imo']:
            continue
        arrival = utc_time(row['arrival'])
        if arrival > now or not 0 <= (india_day(now)-india_day(arrival)).days < DAYS:
            continue
        old = seen.get(row['id'])
        if old and signature(old) != signature(row):
            conflict.add(row['id'])
        seen[row['id']] = row
    per_ship = defaultdict(list)
    for row in seen.values():
        for other in per_ship[row['imo']]:
            if max(utc_time(r['departure']) for r in (row,other)) < min(
                    utc_time(r['arrival']) for r in (row,other)):
                conflict.update((row['id'],other['id']))
        per_ship[row['imo']].append(row)
    return sorted(seen.values(), key=lambda r:r['arrival'], reverse=True), conflict


def signature(row):
    return tuple(row[key] for key in ('imo','origin_id','destination_id','departure','arrival','event'))


def daily_summary(rows, today):
    days = {str(today-timedelta(days=i)):[] for i in reversed(range(DAYS))}
    for row in rows:
        day = str(india_day(utc_time(row['arrival'])))
        if day in days:
            days[day].append(row)
    return [summarise(dict(date=day, reports=0, vessels={r['imo'] for r in voyages},
                           voyages=voyages)) for day,voyages in days.items()]


def fetch_history(client, slug, now):
    try:
        page = public_response(client, SOURCE+slug).text
        return parse_calls(page, slug, now)
    except (httpx.HTTPError, ValueError):
        logger.warning('No usable port history from %s', slug)
        return None


class PortPairs:
    """Manual, single-worker refresh. Reads never initiate external requests."""
    def __init__(self, folder=ROOT, seed=SEED):
        self.folder, self.seed = folder, seed
        self.path = folder / 'report.json'
        self.lock = threading.Lock()
        self.running = False
        self.progress = ''
        self.last_started = 0

    def cached(self):
        # An older local report may predate the expansion of the monitored fleet.
        # Never replace a newer successful local refresh with an older sample.
        return max((read_report(self.path),read_report(self.seed)),
                   key=lambda report:report.get('checked') or '')

    def report(self):
        report = self.cached()
        now = utc_time()
        today = india_day(now)
        rows, _ = select_calls(report.get('voyages', []), {}, now)
        try:
            saved = json.loads(self.seed.with_name('fleet_path_search.json').read_bytes())
            paths = saved.get('trips',{}) if saved.get('version')==fleet_paths.VERSION else {}
        except (OSError, ValueError, AttributeError):
            paths = {}
        for row in rows:
            row.pop('wind_assist', None)  # Older cached studies are separate from routing.
            if not row.get('path_search') and isinstance(paths,dict) and row['id'] in paths:
                try:
                    fleet_paths.update(row, paths[row['id']])
                except (KeyError,TypeError,ValueError,IndexError,AttributeError):
                    logger.warning('Invalid cached alternatives for %s',row['id'])
        return dict(daily=daily_summary(rows, today), voyages=rows, reasons=REASONS,
                    checked=report.get('checked'), scanned=report.get('scanned',0),
                    watched=len(WATCH), running=self.running, progress=self.progress)

    def start(self):
        with self.lock:
            if self.running:
                return
            if self.last_started and time.monotonic()-self.last_started < 900:
                self.progress = 'Already checked recently. Allow 15 minutes between checks.'
                return
            self.last_started = time.monotonic()
            self.running = True
            self.progress = 'Checking public port histories…'
            threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            with httpx.Client(timeout=30) as client:
                self.refresh(client, utc_time())
            self.progress = 'Refresh finished.'
        except Exception:
            self.progress = 'Refresh failed. Last available results retained.'
            logger.exception('Port history update failed')
        finally:
            self.running = False

    def refresh(self, client, now):
        previous = self.cached().get('voyages', [])
        cache = {signature(r):r for r in previous if r['status'] in ('included','timing')}
        with ThreadPoolExecutor(max_workers=3) as pool:
            pages = pool.map(lambda slug:fetch_history(client,slug,now), WATCH)
            fetched = {slug:rows for slug,rows in zip(WATCH, pages) if rows is not None}
        if not fetched:
            raise ValueError('No port history available')
        selected, conflicts = select_calls(previous, fetched, now)
        ports = {p['id']:p for p in records('ports')}
        archive = PastWeather(client, self.folder/'weather', now)
        archive.prior_passages = tuple(cache[signature(r)] for r in selected
                                       if r['id'] not in conflicts and signature(r) in cache)
        voyages = []
        for number, item in enumerate(selected, 1):
            self.progress = f'Checking passage {number} of {len(selected)}…'
            row = {k:item[k] for k in ('id','ship','imo','source','checked','departure','arrival',
                                       'origin_id','destination_id','event','profile')}
            row.update(origin=ports[row['origin_id']]['name'], destination=ports[row['destination_id']]['name'])
            if row['id'] in conflicts:
                row['status'] = 'conflict'
            elif signature(row) in cache:
                row = {**cache[signature(row)], **row}
            else:
                try:
                    row.update(assess(row, ports, archive))
                except Exception:
                    logger.exception('Comparison failed for %s', row['id'])
                    row['status'] = 'error'
            voyages.append(row)
        write_atomic(self.path, dict(version=VERSION, checked=iso(now), scanned=len(fetched), voyages=voyages))
