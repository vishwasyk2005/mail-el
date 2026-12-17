"""Geometry and departure alternatives at the operator's fixed cruise speed."""
import math
import time
from datetime import timedelta

from shapely.geometry import LineString

from backend.services.forecast_environment import iso
from backend.services.geospatial import bearing, haversine, project
from backend.services.passage_fuel import edge_data


def optimize_offsets(points, anchors, blocked, fuel, field, complete, deadline):
    """Minimize fuel through a sequence of lateral choices at voyage time.

    Hold the original cruise speed and protected edges. Keep the cheapest
    covered arrival per position. The caller replays the full resulting path.
    """
    if len(points) < 6 or len(points) > 350:
        return None
    states = [(0., 0., [points[0]])]
    for i in range(1,len(points)):
        if time.monotonic() >= deadline:
            return None
        center = points[i]
        choices = [center]
        step = haversine(points[i-1],center)
        if 1 < i < len(points)-2 and center not in anchors and step > 3:
            normal = bearing(points[i-1],points[i+1]) + 90
            for distance in (4, 10, 20, 35):
                if distance <= 3*step:
                    choices.extend(project(*center, distance, normal+turn) for turn in (0,180))
        new_states = []
        for end in choices:
            best = None
            for spent,hours,path in states:
                start = path[-1]
                edge = edge_data(start,end)
                if (start,end) != (points[i-1],center) and (
                        edge['distance_nm']*1.852 > 1.5*step or blocked(start,end)):
                    continue
                run = fuel.evaluate([edge],field,hours)
                if not run or not complete(run):
                    continue
                cost = spent+run['fuel_t']
                if best is None or cost < best[0]:
                    best = cost, hours+run['duration_hours'], path+[end]
            if best is not None:
                new_states.append(best)
        if not new_states:
            return None
        states = new_states
    path = states[0][2]
    if path != points and LineString(path).is_simple:
        return path
    return None


def straighten(path, required, points, blocked):
    """Pull a path taut between mandatory points, retaining the terminal approaches.

    Every new segment follows a clear line of sight. Subdivide long shortcuts
    so they still sample changing weather along the way. Existing edges,
    including fixed lane sections, are returned verbatim.
    """
    if len(path) < 5:
        return None
    anchors = [i for i, node in enumerate(path)
               if node in required or i in (0, 1, len(path)-2, len(path)-1)]
    result = [points[path[0]]]
    changed = False
    for first, last in zip(anchors, anchors[1:]):
        i = first
        while i < last:
            a = points[path[i]]
            # Bound the number of shoreline tests on dense AIS traces.
            for j in range(min(i+20, last), i+1, -1):
                b = points[path[j]]
                if a == b or blocked(a, b):
                    continue
                count = math.ceil(haversine(a, b)/20)
                line = [a, *((a[0]+(b[0]-a[0])*k/count, a[1]+(b[1]-a[1])*k/count)
                             for k in range(1, count)), b]
                if any(blocked(left, right) for left, right in zip(line, line[1:])):
                    continue
                result.extend(line[1:])
                i = j
                changed = True
                break
            else:
                i += 1
                result.append(points[path[i]])
    if changed:
        line = LineString(result)
        # Resampling a straight leg can change floating-point sums and the
        # sample positions. It does not constitute a new route.
        if line.is_simple and line.hausdorff_distance(LineString([points[n] for n in path])) > 1e-8:
            return result
    return None


def port_blair_goal(origin, destination):
    """Requested comparison bands for the mainland Indian ports in the catalogue."""
    if destination.get('id') != 'port-blair-1730088743' or origin.get('country_code') != 'IND':
        return None
    lat, lon = float(origin['latitude']), float(origin['longitude'])
    if not (8 <= lat <= 24 and 68 <= lon <= 89):
        return None
    # Cape Comorin separates the two groups in the current port catalogue.
    if lon < 77.55:
        return {'coast': 'West', 'low_pct': 6, 'high_pct': 7.5}
    return {'coast': 'East', 'low_pct': 5, 'high_pct': 5.75}


def departure_options(paths, fuel, field, complete, hours, waiting_tpd=None):
    """Retain the scheduled baseline and separately account for rescheduling.

    Input paths are the original checked GeoJSON polylines, baseline first.
    Every departure must have complete conditions along its own baseline and
    selected path. Rank by fuel in tonnes without consulting a percentage goal.
    """
    if hours not in (6, 12, 24, 48, 72, 96) or (waiting_tpd is not None and
            (not math.isfinite(waiting_tpd) or waiting_tpd < 0)):
        raise ValueError('Invalid departure window or waiting fuel rate.')
    edges = [[edge_data((a[1], a[0]), (b[1], b[0])) for a,b in zip(path,path[1:])]
             for path in paths]
    result = {'window_hours': hours, 'step_hours': 6, 'speed_knots': fuel.speed_knots,
              'waiting_fuel_tpd': waiting_tpd, 'checked_paths': len(paths),
              'options': [], 'best': None, 'skipped_hours': []}
    original = None
    minimum = math.inf
    for delay in range(0, hours+1, 6):
        base = fuel.evaluate(edges[0], field, delay)
        if not base or not complete(base) or base['fuel_t'] <= 0:
            if not delay:
                result['reason'] = 'The scheduled baseline lacks complete forecast coverage.'
                return result
            result['skipped_hours'].append(delay)
            continue
        if not delay:
            original = base
        chosen, index, covered = base, 0, 1
        for i, route in enumerate(edges[1:], 1):
            trial = fuel.evaluate(route, field, delay)
            if trial and complete(trial):
                covered += 1
                if trial['fuel_t'] < chosen['fuel_t'] - 1e-9:
                    chosen, index = trial, i
        waiting = (waiting_tpd or 0) * delay / 24
        total = chosen['fuel_t'] + waiting
        saved = original['fuel_t'] - total
        departure = fuel.departure + timedelta(hours=delay)
        option = {
            'delay_hours': delay, 'departure': iso(departure),
            'arrival': iso(departure + timedelta(hours=chosen['duration_hours'])),
            'arrival_change_hours': round(delay + chosen['duration_hours'] - original['duration_hours'], 2),
            'candidate_index': index, 'covered_paths': covered,
            'baseline_t': round(base['fuel_t'], 4), 'underway_t': round(chosen['fuel_t'], 4),
            'waiting_t': round(waiting, 4) if waiting_tpd is not None else None,
            'total_t': round(total, 4), 'saved_t': round(saved, 4),
            'route_saved_t': round(base['fuel_t'] - chosen['fuel_t'], 4),
            'timing_saved_t': round(original['fuel_t'] - base['fuel_t'] - waiting, 4),
            'route_pct': round(100*(base['fuel_t'] - chosen['fuel_t']) / base['fuel_t'], 2),
            'combined_pct': round(100*saved / original['fuel_t'], 2),
        }
        result['options'].append(option)
        if total < minimum - 1e-9:
            minimum = total
            result['best'] = option
    return result
