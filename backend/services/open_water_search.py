"""Probe both sides of forecast-expensive stretches of the baseline."""
from bisect import bisect_left
from itertools import accumulate
import math

from shapely.geometry import LineString

from backend.services.geospatial import bearing, haversine, project


def flank_candidates(path, sections, fixed, coordinates, segments, blocked):
    """Yield baseline index ranges and alternate coordinates; preserve stops and gates."""
    points = [coordinates[node] for node in path]
    miles = [0., *accumulate(haversine(a, b)/1.852 for a, b in zip(points, points[1:]))]
    ends = list(accumulate(s['distance_nm'] for s in segments))
    if not ends:
        return
    def pressure(left, right):
        # Mean modelled tonnes per mile, on the time-evaluated path.
        total = 0.
        for i in range(bisect_left(ends, left), len(ends)):
            seg = segments[i]
            begin = ends[i] - seg['distance_nm']
            if begin >= right:
                break
            overlap = min(ends[i], right) - max(begin, left)
            if overlap > 0 and seg['distance_nm'] and any(seg.get(k) for k in
                    ('current_available', 'waves_available', 'wind_available')):
                total += overlap * seg['fuel_t']/seg['distance_nm']
        return total/(right-left)

    windows = []
    cursor = 0
    for section in sections:
        # Consecutive recorded legs can have a short, modelled port join.
        if path[cursor] != section[0]:
            cursor += 1
        last = cursor + len(section)-1
        if (section[0], section[-1]) not in fixed:
            first = cursor
            while first < last and miles[last]-miles[first] >= 60:
                end = min(last, bisect_left(miles, miles[first]+150, first+1, last))
                if end-first >= 2:
                    score = pressure(miles[first], miles[end])
                    if score > 0:
                        windows.append((score, first, end))
                first = max(first+1, (first+end)//2)
        cursor = last
    selected = []
    for _, first, end in sorted(windows, reverse=True):
        if any(first < other_end and end > other_first for other_first, other_end in selected):
            continue
        selected.append((first, end))
        heading = bearing(points[first], points[end])
        for km in (15., -15., 35., -35.):
            variant = [points[first]]
            for i in range(first+1, end):
                t = (miles[i]-miles[first])/(miles[end]-miles[first])
                variant.append(project(*points[i], abs(km)*math.sin(math.pi*t)**2,
                                       heading + (90 if km > 0 else -90)))
            variant.append(points[end])
            if any(blocked(a, b) for a, b in zip(variant, variant[1:])):
                continue
            if LineString(points[:first]+variant+points[end+1:]).is_simple:
                yield first, end, variant
        if len(selected) == 3:
            break
