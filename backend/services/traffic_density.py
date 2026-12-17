"""Historical commercial AIS report density used only for estimated route geometry."""
from functools import lru_cache
import math
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
from shapely.geometry import LineString

from backend.config import PROCESSED
from backend.services.geospatial import haversine

CATALOG = 'https://datacatalog.worldbank.org/search/dataset/0037580/global-shipping-traffic-density'
ARCHIVE = 'https://datacatalogfiles.worldbank.org/ddh-published/0037580/5/DR0045405/shipdensity_commercial_.zip'
MAX_DISTANCE_PREMIUM = 0.10


def refine_connector(points, traffic, blocked):
    """Remove grid zigzags only where historical traffic supports a shorter line.

    No forecast, speed or fuel data enter this decision. Preserve both approach
    edges and never join across a lane, intermediate call or recorded fragment.
    """
    if len(points) < 5:
        return points

    def metrics(path):
        km = weighted = supported = 0.
        for a,b in zip(path, path[1:]):
            length = haversine(a,b)
            factor, fraction = traffic.edge(a,b)
            km += length
            weighted += factor * length
            supported += fraction * length
        return km, weighted / max(km, 1e-9), supported / max(km, 1e-9)

    result = points[:2]
    i = 1
    while i < len(points)-2:
        a = points[i]
        for j in range(min(i+6, len(points)-2), i+1, -1):
            b = points[j]
            length = haversine(a,b)
            if length < .01 or length > 150 or blocked(a,b):
                continue
            count = math.ceil(length / 20)
            line = [a, *((a[0]+(b[0]-a[0])*k/count, a[1]+(b[1]-a[1])*k/count)
                          for k in range(1,count)), b]
            old_km, old_factor, old_support = metrics(points[i:j+1])
            km, factor, support = metrics(line)
            if (km >= old_km-.01 or support <= 0 or support+1e-9 < old_support
                    or factor > old_factor+1e-9 or any(blocked(p,q) for p,q in zip(line,line[1:]))):
                continue
            result.extend(line[1:])
            i = j
            break
        else:
            i += 1
            result.append(points[i])
    result.append(points[-1])
    return result if LineString(result).is_simple else points


class TrafficGrid:
    def __init__(self, counts, west, north, step):
        if counts.ndim != 2 or counts.size == 0 or counts.dtype.kind not in 'ui' or not counts.any():
            raise ValueError('Expected a non-empty grid of AIS report counts')
        if not all(math.isfinite(x) for x in (west, north, step)) or step <= 0:
            raise ValueError('Invalid traffic grid coordinates')
        self.west, self.north, self.step = west, north, step
        self.rows, self.cols = counts.shape
        # Saturating the preference limits the influence of busy anchorages.
        cutoffs = np.percentile(counts[counts > 0], np.arange(1, 96))
        ranks = np.searchsorted(cutoffs, counts, side='right')
        self.strength = (np.maximum(ranks, counts > 0) / len(cutoffs)).tolist()

    def sample(self, lat, lon):
        col = math.floor((lon-self.west)/self.step)
        row = math.floor((self.north-lat)/self.step)
        if 0 <= col < self.cols and 0 <= row < self.rows:
            return self.strength[row][col]
        return 0.

    def edge(self, a, b):
        """Mean traffic preference and fraction with historical reports on this edge."""
        dy, dx = b[0]-a[0], b[1]-a[1]
        n = max(1, math.ceil(2*max(abs(dx), abs(dy))/self.step))
        strength = positive = 0
        for i in range(n):
            t = (i+.5)/n
            value = self.sample(a[0]+dy*t, a[1]+dx*t)
            strength += value
            positive += value > 0
        return 1 + MAX_DISTANCE_PREMIUM*(1-strength/n), positive/n

    def overlaps(self, south, west, north, east):
        return (east > self.west and west < self.west+self.cols*self.step
                and south < self.north and north > self.north-self.rows*self.step)


@lru_cache(maxsize=2)
def _read_grid(path, stamp, size):
    with np.load(path, allow_pickle=False) as data:
        if data['format_version'].item() != 1 or data['source_url'].item() != ARCHIVE:
            raise ValueError('Unrecognized commercial shipping data')
        return TrafficGrid(data['counts'], *map(float, data['west_north_step']))


def load_grid(path=None):
    path = Path(path or PROCESSED / 'commercial_traffic.npz')
    try:
        stat = path.stat()
        return _read_grid(path, stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, KeyError, EOFError, BadZipFile):
        return None
