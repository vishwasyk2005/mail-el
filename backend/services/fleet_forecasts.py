"""Keep dated model downloads for replay. Never reconstruct a forecast using later data."""
import hashlib
import json
import logging
from datetime import timedelta
from functools import lru_cache

from backend import config
from backend.services.ais_time import parse_time
from backend.services.forecast_environment import iso
from backend.services.geospatial import haversine
from scripts.refresh_route_forecasts import write_atomic

logger = logging.getLogger(__name__)
ROOT = config.CACHED / 'fleet'
KINDS = ('marine', 'weather')


def archive(bundle, folder=None):
    """Save a regional release once, independently of the rolling route cache."""
    stamp = parse_time((bundle.get('metadata') or {}).get('refreshed_at'))
    if not stamp or not all(bundle.get(k) for k in KINDS):
        return
    path = (folder or ROOT / 'forecasts') / (stamp.strftime('%Y%m%dT%H%M%S%f') + '.json')
    if not path.exists():
        write_atomic(path, bundle)


def archive_regional(forecasts):
    try:
        archive(forecasts.snapshot())
    except (OSError, ValueError):
        logger.exception('Unable to archive the regional forecast for fleet analysis')


@lru_cache(maxsize=512)
def _release(path, mtime, size):
    # Read each cached corridor once to index by the actual download, never mtime.
    try:
        meta = json.loads(path.read_bytes()).get('metadata', {})
        return parse_time(meta.get('refreshed_at'))
    except (OSError, ValueError, AttributeError):
        return None


def available_forecasts():
    releases = []
    for folder in (ROOT / 'forecasts', config.CACHED / 'route_forecasts'):
        for path in folder.glob('*.json'):
            try:
                stat = path.stat()
                stamp = _release(path, stat.st_mtime_ns, stat.st_size)
                if stamp:
                    releases.append((stamp, path))
            except OSError:
                continue
    return sorted(releases, reverse=True)


def departure_field(leg, releases):
    """Nearest-time available grid per point, no hindsight, within 100 km at scoring."""
    start = leg.fixes[0].time
    # Pre-filter far-away grids only. The route engine checks distance and
    # forecast validity again for every hour and segment of both voyages.
    points = [f.point for f in leg.fixes]
    south, north = min(p[0] for p in points)-3, max(p[0] for p in points)+3
    west, east = min(p[1] for p in points)-3, max(p[1] for p in points)+3
    rows = {k:{} for k in KINDS}
    for stamp, path in releases:
        if not start - timedelta(hours=24) <= stamp <= start:
            continue
        try:
            doc = json.loads(path.read_bytes())
            # A rolling corridor file may have been replaced since indexing.
            if parse_time(doc['metadata']['refreshed_at']) != stamp:
                continue
            for kind in KINDS:
                for row in doc[kind]:
                    at = parse_time(row.get('downloaded_at'))
                    if not at or not start - timedelta(hours=24) <= at <= start:
                        continue
                    lat, lon = float(row['latitude']), float(row['longitude'])
                    if not (south <= lat <= north and west <= lon <= east):
                        continue
                    key = lat, lon
                    if key not in rows[kind] or at > rows[kind][key][0]:
                        rows[kind][key] = (at, row)
        except (KeyError, ValueError, TypeError, OSError, AttributeError):
            continue
    if not all(rows.values()):
        return None
    if any(not any(haversine(point, coord) <= 100 for coord in group)
           for point in (points[0], points[-1]) for group in rows.values()):
        return None
    data = {k:[v[1] for _,v in sorted(rows[k].items())] for k in KINDS}
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:20]
    latest = max(v[0] for group in rows.values() for v in group.values())
    data['metadata'] = {'corridor_status':'AVAILABLE', 'snapshot_id':digest, 'last_download':iso(latest)}
    return data
