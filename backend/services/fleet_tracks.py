"""Read archived positions and validate fleet-only user imports."""
import csv
import hashlib
import io
import json
from functools import lru_cache

from backend.services.fleet_forecasts import ROOT
from backend.services.forecast_environment import iso, utc_time
from backend.services.voyage_tracks import _fix, local_ship_positions
from scripts.refresh_route_forecasts import write_atomic

IMPORTS = ROOT / 'imports'
MAX_BYTES = 20 * 1024 * 1024
ALIASES = {'time':'timestamp', 'date / time in utc':'timestamp', 'lat':'latitude',
           'lon':'longitude', 'lng':'longitude', 'sog':'speed', 'speed_knots':'speed',
           'vessel type (ais)':'type', 'ship_type':'type', 'vessel_type':'type',
           'vessel name (ais)':'name', 'ship_name':'name'}


def import_positions(raw, source, folder=None):
    label = ' '.join(source.split())
    if not 3 <= len(label) <= 90:
        raise ValueError('Enter the provider or dataset name (3 to 90 characters).')
    if len(raw) > MAX_BYTES:
        raise ValueError('Choose a CSV up to 20 MB. Split larger archives by month or ship.')
    try:
        stream = io.StringIO(raw.decode('utf-8-sig'), newline='')
    except UnicodeDecodeError:
        raise ValueError('Save the positions as a UTF-8 CSV file.') from None
    try:
        reader = csv.DictReader(stream, strict=True)
        names = [s.strip().lower() for s in (reader.fieldnames or [])]
        reader.fieldnames = [ALIASES.get(s, s) for s in names]
        required = {'mmsi', 'timestamp', 'latitude', 'longitude', 'speed', 'type'}
        if not required.issubset(reader.fieldnames) or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError('Use distinct columns for mmsi, timestamp, latitude, longitude, speed and type.')
        now, rows = utc_time(), {}
        for row in reader:
            item = _fix(row, label)
            if not item or not 0 <= item[1].speed <= 45 or not item[1].time <= now or None in row:
                raise ValueError(f'Check the vessel ID, time, position and speed in row {reader.line_num}. '
                                 'Use completed observations in the Indian Ocean region, UTC and knots.')
            key, fix = item
            at = iso(utc_time(fix.time))
            value = {'mmsi':key,'timestamp':at,'latitude':fix.point[0],'longitude':fix.point[1],
                     'speed':fix.speed,'type':(row.get('type') or '').strip()[:60],
                     'name':fix.name[:90]}
            if rows.get((key, at), value) != value:
                raise ValueError(f'Conflicting reports for one vessel and time in row {reader.line_num}.')
            rows[key, at] = value
    except csv.Error:
        raise ValueError('This file is not a readable CSV.') from None
    if not rows:
        raise ValueError('The file has no position records.')
    ordered = [rows[k] for k in sorted(rows)]
    digest = hashlib.sha256(json.dumps(ordered, sort_keys=True).encode()).hexdigest()
    path = (folder or IMPORTS) / (digest + '.json')
    if not path.exists():
        write_atomic(path, {'source':label, 'positions':ordered})
    return {'positions':len(rows), 'ships':len({m for m,t in rows}),
            'latest':max(t for m,t in rows), 'id':digest[:12]}


@lru_cache(maxsize=64)
def _imported(path, stamp):
    data = json.loads(path.read_bytes())
    source = 'Imported / ' + data['source']
    return [_fix(row,source) for row in data['positions']]


def fleet_ships(folder=None):
    ships = {m:{x.time:x for x in group} for m,group in local_ship_positions().items()}
    conflicts = set()
    for path in sorted((folder or IMPORTS).glob('*.json')):
        for item in _imported(path, path.stat().st_mtime_ns):
            if not item:
                continue
            mmsi, fix = item
            group = ships.setdefault(mmsi, {})
            old = group.get(fix.time)
            if old and (old.point != fix.point or (old.kind and fix.kind and old.kind != fix.kind)):
                conflicts.add((mmsi, fix.time))
            elif not old or not old.kind and fix.kind:
                group[fix.time] = fix
    # Conflicts are marked as unusable and excluded from voyage scoring.
    return {m: sorted(group.values(), key=lambda x:x.time) for m,group in ships.items()}, conflicts
