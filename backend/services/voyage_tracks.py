"""Build recent directed sea passages from time-stamped ship positions."""
import csv
import json
import math
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from bisect import bisect_left, bisect_right
from itertools import accumulate
from shapely.geometry import LineString, Point

from backend.config import DATA
from backend.services.ais_time import parse_time
from backend.services.data_catalog import records
from backend.services.geospatial import haversine
from backend.services.port_access import recorded_endpoint
from backend.services.palk_passage import crosses_shoals

MAX_AGE = timedelta(days=180)
MAX_GAP = timedelta(hours=1)
PORT_RADIUS_KM = 6


@dataclass(frozen=True)
class Fix:
    time: datetime
    point: tuple
    speed: float
    source: str
    kind: str
    name: str


@dataclass(frozen=True)
class Leg:
    origin: str
    destination: str
    mmsi: str
    sequence: tuple
    ordinal: int
    fixes: tuple

    @property
    def vessel_class(self):
        types = {fix.kind for fix in self.fixes if fix.kind}
        return next(iter(types)) if len(types) == 1 else ''


def _kind(value):
    value = str(value or '').strip().lower()
    if value.isdigit():
        return {'6': 'passenger', '7': 'cargo', '8': 'tanker'}.get(value[:1], '') if len(value) == 2 else ''
    return next((k for k in ('cargo', 'container', 'passenger', 'tanker', 'bulk carrier') if k in value), '')


def _fix(row, source):
    mmsi = str(row.get('mmsi', '')).strip()
    t = parse_time(row.get('timestamp') or row.get('date / time in utc'))
    try:
        p = float(row.get('latitude', row.get('lat'))), float(row.get('longitude', row.get('lon')))
        speed = float(row['speed']) if row.get('speed') not in ('', None) else math.inf
    except (TypeError, KeyError, ValueError):
        return None
    if not (len(mmsi) == 9 and mmsi.isdigit() and t and -3 <= p[0] <= 28 and 57 <= p[1] <= 98):
        return None
    return mmsi, Fix(t, p, speed, source, _kind(row.get('type') or row.get('vessel type (ais)')),
                     str(row.get('name') or row.get('vessel name (ais)') or '').strip())


@lru_cache(maxsize=2)
def _load_files(files):
    ships = defaultdict(dict)
    for filename, _, _size in files:
        path = Path(filename)
        with path.open(encoding='utf-8-sig', errors='replace', newline='') as stream:
            if path.suffix.lower() == '.csv':
                rows = csv.DictReader(stream)
                rows.fieldnames = [k.strip().lower() for k in (rows.fieldnames or [])]
                provider = 'MyShipTracking' if path.parent.name == 'myshiptracking' else 'VesselFinder'
                source = provider + ' / ' + path.name
            else:
                rows = _recordings(stream)
                source = 'AISStream / ' + path.name
            for row in rows:
                result = _fix(row, source)
                if result:
                    mmsi, fix = result
                    ships[mmsi][fix.time] = fix
    return {k: sorted(v.values(), key=lambda f: f.time) for k, v in ships.items()}


def _recordings(stream):
    for line in stream:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get('source') == 'AISStream PositionReport':
            yield row


def _port_visits(block, nearby):
    visits = []
    first = 0
    current = None
    for index in range(len(block) + 1):
        port = nearby(block[index]) if index < len(block) else None
        if current == port:
            continue
        if current and block[index-1].time - block[first].time >= timedelta(minutes=10):
            # Merge repeated slow periods within a single harbour stay only.
            previous = visits[-1] if visits else None
            stayed_near = previous and previous[0] == current and all(
                haversine(f.point, block[first].point) <= 2 * PORT_RADIUS_KM
                for f in block[previous[2]+1:first])
            if stayed_near:
                visits[-1] = current, visits[-1][1], index-1
            else:
                visits.append((current, first, index-1))
        current, first = port, index
    return visits


def port_lookup(ports):
    cells = defaultdict(list)
    for port in ports:
        point = (float(port['latitude']), float(port['longitude']))
        cells[(math.floor(point[0]), math.floor(point[1]))].append((point, str(port['id'])))

    def nearby(fix):
        if not 0 <= fix.speed <= 1:
            return None
        lat, lon = (math.floor(x) for x in fix.point)
        candidates = ((haversine(fix.point, p), port_id) for y in range(lat-1, lat+2)
                      for x in range(lon-1, lon+2) for p, port_id in cells.get((y, x), ()))
        distance, port = min(candidates, default=(math.inf, None))
        return port if distance <= PORT_RADIUS_KM else None
    return nearby


def continuous_blocks(fixes, cutoff):
    block = []
    for fix in fixes:
        if not cutoff - MAX_AGE <= fix.time <= cutoff:
            continue
        if block:
            gap = fix.time - block[-1].time
            miles = haversine(fix.point, block[-1].point) / 1.852
            if gap > MAX_GAP or miles > 45 * gap.total_seconds() / 3600 + .12:
                yield block
                block = []
        block.append(fix)
    if block:
        yield block


def extract_legs(ships, ports, cutoff):
    nearby = port_lookup(ports)

    for vessel, fixes in ships.items():
        for block in continuous_blocks(fixes, cutoff):
            yield from _legs(vessel, block, nearby)


def _legs(vessel, block, nearby):
    visits = _port_visits(block, nearby)
    for index, (a, b) in enumerate(zip(visits, visits[1:])):
        fixes = tuple(block[a[2]:b[1]+1])
        if a[0] != b[0] and len(fixes) >= 3 and haversine(fixes[0].point, fixes[-1].point) >= PORT_RADIUS_KM:
            yield Leg(a[0], b[0], vessel, (vessel, block[0].time), index, fixes)


def local_ship_positions():
    raw = DATA / 'raw'
    paths = sorted([*raw.glob('live_ais_recording_*.jsonl'), *(raw / 'vesselfinder').glob('*.csv'),
                    *(raw / 'myshiptracking').glob('*.csv')])
    files = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths)
    return _load_files(files)


def local_legs(cutoff):
    ports = [p for p in records('ports') if -3 <= p['latitude'] <= 28 and 57 <= p['longitude'] <= 98]
    return extract_legs(local_ship_positions(), ports, cutoff)


def partial_passage(ships, ports, origin, destination, cutoff, land):
    """Verified pieces of one interrupted passage with observed calls at both ports."""
    if not origin.get('id') or not destination.get('id'):
        return []
    # Most regional ships never approached both ports. Avoid indexing or
    # interpreting their unrelated fixes as evidence for this port pair.
    ends = [(float(p['latitude']), float(p['longitude'])) for p in (origin, destination)]
    def near(point, fix):
        return (fix.speed <= 1 and abs(fix.point[0]-point[0]) < .07 and abs(fix.point[1]-point[1]) < .07)
    nearby = None
    best, best_nm = [], 0.
    for vessel, fixes in ships.items():
        if not all(any(near(p, f) for f in fixes) for p in ends):
            continue
        if nearby is None:
            nearby = port_lookup(ports)
        blocks = list(continuous_blocks(fixes, cutoff))
        calls = [(port, i, first, last) for i, block in enumerate(blocks)
                 for port, first, last in _port_visits(block, nearby)]
        for departure, arrival in zip(calls, calls[1:]):
            a, i, _, last = departure
            b, j, first, _ = arrival
            if (a, b) != (origin['id'], destination['id']) or i == j:
                continue
            if not (recorded_endpoint(origin, blocks[i][last].point, land) and
                    recorded_endpoint(destination, blocks[j][first].point, land)):
                continue
            chunks = [blocks[i][last:], *blocks[i+1:j], blocks[j][:first+1]]
            # An implausible jump or long silence cannot link the two calls.
            def plausible_gap(left, right):
                hours = (right[0].time-left[-1].time).total_seconds()/3600
                return 1 < hours <= 24 and haversine(left[-1].point, right[0].point)/1.852 <= 45*hours+.12
            if not all(plausible_gap(x, y) for x, y in zip(chunks, chunks[1:])):
                continue
            fragments = []
            length = 0.
            for chunk in chunks:
                offshore = [n for n, f in enumerate(chunk) if not land.is_land(*f.point)]
                if len(offshore) < 2:
                    continue
                fixes_at_sea = chunk[offshore[0]:offshore[-1]+1]
                points = [f.point for f in fixes_at_sea]
                edges = [(p,q) for p,q in zip(points, points[1:]) if p != q]
                if not edges or any(land.blocks_cargo_edge(p,q) for p,q in edges):
                    continue
                if haversine(points[0], points[-1]) < 3:
                    continue
                fragments.append({'points':points, 'mmsi':vessel, 'sources':sorted({f.source for f in fixes_at_sea}),
                                  'start_time':fixes_at_sea[0].time.isoformat(), 'end_time':fixes_at_sea[-1].time.isoformat()})
                length += sum(haversine(p,q)/1.852 for p,q in edges)
            if length > best_nm:
                best, best_nm = fragments, length
    return best


def fit_fragment(connector, points, step, blocked):
    """Locate forward-running observations on one connector, outside fixed lanes."""
    if len(connector) < 2:
        return None
    line = LineString(connector)
    offsets = [0., *accumulate(math.dist(p,q) for p,q in zip(connector, connector[1:]))]
    start, end = (line.project(Point(p)) for p in (points[0], points[-1]))
    if start >= end:
        return None
    i = max(0, bisect_right(offsets, start)-1)
    j = min(len(connector)-1, bisect_left(offsets, end))
    if i >= j or max(haversine(connector[i], points[0]), haversine(connector[j], points[-1])) > 2*step*111:
        return None
    if any(p != q and blocked(p,q) for p,q in zip([connector[i], *points], [*points, connector[j]])):
        return None
    if not LineString([*connector[:i+1], *points, *connector[j:]]).is_simple:
        return None
    return i, j


def candidate_itineraries(legs, origin, destination, land, ports=()):
    """Return every eligible track in the first available tier and stop count."""
    outgoing = defaultdict(list)
    catalogue = {str(p['id']): p for p in records('ports')}
    catalogue.update((str(p['id']), p) for p in ports if 'id' in p)
    @lru_cache(maxsize=4096)
    def harbour_side(port_id, point):
        return port_id in catalogue and recorded_endpoint(catalogue[port_id], point, land)

    for leg in sorted(legs, key=lambda leg: (leg.fixes[-1].time, leg.mmsi), reverse=True):
        if any(crosses_shoals(a.point, b.point) for a, b in zip(leg.fixes, leg.fixes[1:])):
            continue
        # Exclude harbour approaches clipped by the generalized land buffer.
        valid = [i for i, fix in enumerate(leg.fixes) if not land.is_land(*fix.point)]
        if len(valid) < 2:
            continue
        first, last = valid[0], valid[-1]
        points = tuple(f.point for f in leg.fixes[first:last+1])
        if (len(set(points)) < 2 or haversine(points[0],points[-1]) < 1 or
                haversine(points[0], leg.fixes[0].point) > PORT_RADIUS_KM or
                haversine(points[-1], leg.fixes[-1].point) > PORT_RADIUS_KM or
                any(land.intersects(a, b) for a, b in zip(points, points[1:]) if a != b) or
                not harbour_side(leg.origin, points[0]) or not harbour_side(leg.destination, points[-1]) or
                not harbour_side(leg.origin, leg.fixes[0].point) or
                not harbour_side(leg.destination, leg.fixes[-1].point)):
            continue
        outgoing[leg.origin].append((leg, points))

    direct = [[item] for item in outgoing[origin] if item[0].destination == destination]
    if direct:
        return direct

    # Prune dead ends without discarding two different voyages that share a
    # connection. Their elapsed times and fuel costs may differ at that point.
    incoming = defaultdict(set)
    for port, options in outgoing.items():
        for leg, _ in options:
            incoming[leg.destination].add(port)
    reachable = {destination}
    pending = [destination]
    while pending:
        predecessors = incoming[pending.pop()] - reachable
        reachable.update(predecessors)
        pending.extend(predecessors)
    if origin not in reachable:
        return []

    for combine in (False, True):
        queue = deque([(origin, [], {origin})])
        matches = []
        while queue:
            port, path, used = queue.popleft()
            if matches and len(path) >= len(matches[0]):
                break
            for leg, points in outgoing.get(port, ()):
                if leg.destination in used or leg.destination not in reachable:
                    continue
                if path:
                    prev, prev_points = path[-1]
                    consecutive = prev.sequence == leg.sequence and prev.ordinal + 1 == leg.ordinal
                    if not consecutive and (not combine or not leg.vessel_class or
                                             leg.vessel_class != path[0][0].vessel_class):
                        continue
                    if combine and any(l.vessel_class != leg.vessel_class for l, _ in path):
                        continue
                    gap = haversine(prev_points[-1], points[0])
                    if gap > 2 * PORT_RADIUS_KM or (gap and land.blocks_cargo_edge(prev_points[-1], points[0])):
                        continue
                candidate = path + [(leg, points)]
                if leg.destination == destination:
                    matches.append(candidate)
                elif not matches:
                    queue.append((leg.destination, candidate, used | {leg.destination}))
        if matches:
            return matches
    return []


def select_itinerary(legs, origin, destination, land, ports=()):
    """Geometry-only lookup for callers that do not supply a voyage fuel model."""
    matches = candidate_itineraries(legs, origin, destination, land, ports)
    return matches[0] if matches else []
