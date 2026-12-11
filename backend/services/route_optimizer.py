import heapq
import math
import time
from collections import defaultdict
from datetime import timedelta
from backend.services.route_environment import RouteEnvironment
from backend.services.geospatial import get_land_mask,haversine,bearing
from backend.models.fuel_model import segment_estimate,WIND_MODEL_ASSUMPTIONS
from backend.services.forecast_environment import select_forecast,utc_time,iso,numeric,SPEED_FACTORS
from backend.services.data_catalog import records
from backend.services.port_access import APPROACHES, PortAccessError, grid_endpoint
from backend.services import palk_passage
from backend.services.route_search import arrival_candidates
from backend.services.voyage_tracks import local_legs, select_itinerary, MAX_AGE

class RouteUnavailable(ValueError):
    pass

ENVIRONMENT_FLAGS = ('current_available', 'waves_available', 'wind_available')


def complete_forecasts(run):
    """Check actual segment inputs, not rounded coverage percentages."""
    segments = [segment for segment in run['segments'] if segment['distance_nm'] > 0]
    return bool(segments) and all(all(segment.get(flag, False) for flag in ENVIRONMENT_FLAGS)
                                  for segment in segments)


def select_supported_run(runs):
    baseline = runs[0]
    if not complete_forecasts(baseline):
        return baseline
    eligible = [run for run in runs if complete_forecasts(run)
                and run['fuel_t'] <= baseline['fuel_t'] + 1e-9]
    return min(eligible, key=lambda run: (run['ranking_cost_t'], run['fuel_t']))


def nearest_environment(lat,lon,marine,max_distance_km=600,planned_at=None):
    valid=[x for x in marine if x.get('latitude') is not None and x.get('longitude') is not None]
    if not valid:
        return {}
    item=min(valid,key=lambda m:haversine((lat,lon),(m['latitude'],m['longitude'])))
    distance=haversine((lat,lon),(item['latitude'],item['longitude']))
    return {**select_forecast(item,planned_at),'sample_distance_km':round(distance,1)} if distance<=max_distance_km else {}

def optimize_route(origin, destination, marine, speed_knots=12, reference_fuel_tpd=24,
                   safety_buffer_km=1, land=None, planned_at=None, weather=None, forecast_loader=None,
                   forecast_enricher=None, voyage_legs=None):
    """Compare a recorded or estimated passage and bounded time-aware candidates at equal STW.

    Several arrival labels per node explore time-dependent alternatives within
    explicit runtime bounds. No globally optimal voyage is certified.
    """
    forecast_reference = utc_time(planned_at)
    started = time.perf_counter()
    timings = {}
    supplied_land = land is not None
    land = land or get_land_mask(safety_buffer_km)
    if land is None:
        raise RouteUnavailable('A coastline land polygon is required. Run data acquisition before routing.')
    a = (float(origin['latitude']), float(origin['longitude']))
    b = (float(destination['latitude']), float(destination['longitude']))
    if not supplied_land and not all(-3 <= p[0] <= 28 and 57 <= p[1] <= 98 for p in (a, b)):
        raise RouteUnavailable('The downloaded routing coastline covers the Indian Ocean region only. Choose regional ports.')
    if haversine(a, b) < 3:
        raise RouteUnavailable('Choose two distinct ports at least 3 km apart.')
    if haversine(a, b) > 3500:
        raise RouteUnavailable('This regional routing graph supports port pairs up to 3,500 km apart.')
    cutoff = min(utc_time(), forecast_reference)
    voyage = select_itinerary(local_legs(cutoff) if voyage_legs is None else voyage_legs,
                              str(origin.get('id')), str(destination.get('id')), land, (origin, destination))
    minlat, maxlat = min(a[0], b[0]) - 1.7, max(a[0], b[0]) + 1.7
    minlon, maxlon = min(a[1], b[1]) - 1.7, max(a[1], b[1]) + 1.7
    cross_peninsula = ((a[1] < 78.5 < b[1] or b[1] < 78.5 < a[1])
                       and (a[0] > 8.5 or b[0] > 8.5))
    if cross_peninsula:
        minlat, minlon, maxlon = min(minlat, 5.0), min(minlon, 74.0), max(maxlon, 82.5)
    near_crossing = (minlon < palk_passage.EAST and maxlon > palk_passage.WEST and
                     minlat < palk_passage.NORTH and maxlat > palk_passage.SOUTH)
    if near_crossing:
        # The grid needs room to go south and east of Sri Lanka even when both
        # selected ports lie close to the strait.
        minlat, minlon, maxlon = min(minlat, 5.0), min(minlon, 79.0), max(maxlon, 82.5)
    for port in (origin, destination):
        if not voyage and port.get('id') in APPROACHES:
            lat, lon = APPROACHES[port['id']][0]
            minlat, maxlat = min(minlat, lat-.4), max(maxlat, lat+.4)
            minlon, maxlon = min(minlon, lon-.4), max(maxlon, lon+.4)
    if voyage:
        positions = [p for _, points in voyage for p in points]
        minlat, maxlat = min(minlat, min(y for y, x in positions)-.2), max(maxlat, max(y for y, x in positions)+.2)
        minlon, maxlon = min(minlon, min(x for y, x in positions)-.2), max(maxlon, max(x for y, x in positions)+.2)
    step = max(.10, (maxlat - minlat) / 115, (maxlon - minlon) / 115)
    rows, cols = math.ceil((maxlat - minlat) / step), math.ceil((maxlon - minlon) / step)
    nodes = {}
    for y in range(rows + 1):
        for x in range(cols + 1):
            point = (minlat + y * step, minlon + x * step)
            if not land.is_land(*point):
                nodes[y, x] = point
    if not nodes:
        raise RouteUnavailable('No navigable water nodes in this regional graph.')
    offsets = [(dy, dx) for dy in range(-2, 3) for dx in range(-2, 3)
               if (dy or dx) and math.gcd(abs(dy), abs(dx)) == 1]
    geometry_cache, rejected, visited = {}, set(), set()
    distance_component = set()
    field = RouteEnvironment(marine, weather)
    forecast_metadata = {}
    fuel_lower_bound_per_nm = 0.0
    remaining_distance = {}
    sea_remaining = {}
    search_limits = []

    terminal_links = defaultdict(list)

    def heuristic(node):
        if node not in remaining_distance:
            remaining_distance[node] = haversine(nodes[node], nodes[end]) / 1.852
        return sea_remaining.get(node, remaining_distance[node]) * fuel_lower_bound_per_nm

    def edge_data(p, q):
        return {'distance_nm': haversine(p, q) / 1.852, 'heading': bearing(p, q),
                'start': p, 'end': q, 'midpoint': ((p[0]+q[0])/2, (p[1]+q[1])/2)}

    def neighbors(node):
        candidates = list(terminal_links.get(node, ()))
        if node[0] >= 0:
            candidates.extend((node[0]+dy, node[1]+dx) for dy, dx in offsets)
        for other in candidates:
            key = node, other
            if other not in nodes or key in rejected:
                continue
            if key not in geometry_cache:
                p, q = nodes[node], nodes[other]
                if land.blocks_cargo_edge(p, q):
                    rejected.update((key, (other, node)))
                    continue
                geometry_cache[key] = edge_data(p, q)
            yield other, geometry_cache[key]

    def condition_estimate(distance_nm, heading, env, when):
        result = segment_estimate(distance_nm, heading, speed_knots,
                                  reference_fuel_tpd, env, reference_speed=speed_knots)
        current_speed = numeric(env.get('current_speed_ms')) if env.get('current_available') else None
        wave_period = numeric(env.get('wave_period')) if env.get('waves_available') else None
        result.update(environment_available=env.get('complete_environment', False),
                      current_speed_ms=current_speed if current_speed is not None and current_speed >= 0 else None,
                      wave_period=wave_period if wave_period is not None and wave_period >= 0 else None,
                      current_available=env.get('current_available', False),
                      waves_available=env.get('waves_available', False),
                      wind_available=env.get('wind_available', False),
                      forecast_status=env.get('forecast_status', 'UNAVAILABLE'),
                      wind_forecast_status=env.get('wind_forecast_status', 'UNAVAILABLE'),
                      observation_time=env.get('observation_time'),
                      observation_age_hours=env.get('observation_age_hours'),
                      forecast_at=iso(when), coverage_end=env.get('coverage_end'),
                      sample_distance_km=env.get('sample_distance_km'),
                      nearest_sample_distance_km=env.get('nearest_sample_distance_km'),
                      oldest_download_at=env.get('oldest_download_at'))
        # This disclosed allowance ranks uncertain routes; it is never reported as
        # consumed fuel or used to increase displayed fuel/carbon savings.
        missing = sum(not result[key] for key in ('current_available', 'waves_available', 'wind_available')) / 3
        result['uncertainty_allowance_t'] = result['fuel_t'] * .25 * missing
        return result

    def estimate(edge, elapsed):
        when = forecast_reference + timedelta(hours=elapsed)
        env = field.at(*edge['midpoint'], planned_at=when)
        return condition_estimate(edge['distance_nm'], edge['heading'], env, when)

    def reconstruct(previous, node):
        path = [node]
        while node in previous:
            node = previous[node]
            path.append(node)
        return path[::-1]

    def estimate_baseline():
        # Dijkstra uses only distance travelled. No destination heuristic or forecasts.
        distance_component.clear()
        distances, previous = {start: 0.0}, {}
        queue = [(0.0, start)]
        while queue:
            distance, node = heapq.heappop(queue)
            if node in distance_component:
                continue
            distance_component.add(node)
            if node == end:
                return reconstruct(previous, node)
            for neighbor, edge in neighbors(node):
                proposed = distance + edge['distance_nm']
                if proposed < distances.get(neighbor, math.inf):
                    distances[neighbor] = proposed
                    previous[neighbor] = node
                    heapq.heappush(queue, (proposed, neighbor))
        raise RouteUnavailable('No land-clear connection was found between these offshore endpoints.')

    def search_fuel(fixed_time, departure_offset, deadline):
        costs, elapsed, previous = {start: 0.0}, {start: 0.0}, {}
        queue, closed = [(0.0, 0.0, start)], set()
        while queue:
            if time.monotonic() >= deadline:
                message = 'Departure-snapshot search reached its 15-second limit.' if fixed_time else 'Single-arrival search reached its 15-second limit.'
                if message not in search_limits:
                    search_limits.append(message)
                raise RouteUnavailable(message)
            _, value, node = heapq.heappop(queue)
            if node in closed:
                continue
            closed.add(node)
            visited.add(node)
            if node == end:
                return reconstruct(previous, node)
            for nxt, edge in neighbors(node):
                if nxt in closed:
                    continue
                segment = estimate(edge, departure_offset + (0 if fixed_time else elapsed[node]))
                if not math.isfinite(segment['fuel_t']) or not segment.get('navigable', True):
                    continue
                proposed = value + segment['fuel_t'] + segment['uncertainty_allowance_t']
                if proposed < costs.get(nxt, math.inf):
                    costs[nxt] = proposed
                    elapsed[nxt] = elapsed[node] + segment['duration_hours']
                    previous[nxt] = node
                    heapq.heappush(queue, (proposed + 1.15 * heuristic(nxt), proposed, nxt))
        raise RouteUnavailable('No feasible lower-fuel candidate found.')

    def evaluate(path, departure_offset=0):
        elapsed, segments = 0.0, []
        for x, y in zip(path, path[1:]):
            edge = geometry_cache[x, y]
            remaining, traveled = edge['distance_nm'], 0.0
            while remaining > 1e-9:
                when = forecast_reference + timedelta(hours=departure_offset + elapsed)
                fraction = traveled / edge['distance_nm']
                p, q = edge['start'], edge['end']
                position = (p[0] + fraction * (q[0] - p[0]), p[1] + fraction * (q[1] - p[1]))
                # A tie at :30 selects the earlier forecast instant, but the
                # positive-duration interval after the tie uses the next hour.
                conditions_when = when + timedelta(microseconds=1) if when.minute == 30 and when.second == 0 and when.microsecond == 0 else when
                env = field.at(*position, planned_at=conditions_when)
                horizon = utc_time(env['coverage_end']) if env.get('coverage_end') else None
                # The final forecast slot is valid at its instant, not for an
                # additional hour. Probe just beyond it before moving forward.
                if horizon is not None and horizon <= when:
                    conditions_when = when + timedelta(microseconds=1)
                    env = field.at(*position, planned_at=conditions_when)
                    horizon = utc_time(env['coverage_end']) if env.get('coverage_end') else None
                whole = condition_estimate(remaining, edge['heading'], env, conditions_when)
                if not math.isfinite(whole['fuel_t']) or not whole.get('navigable', True):
                    return None
                # Nearest-hour forecasts change at half-hours. Final evaluation
                # splits there and at expiry rather than extending stale effects.
                boundary = when.replace(minute=30, second=0, microsecond=0)
                if boundary <= when:
                    boundary += timedelta(hours=1)
                duration_limit = (boundary - when).total_seconds() / 3600
                if horizon is not None and horizon > when:
                    duration_limit = min(duration_limit, (horizon - when).total_seconds() / 3600)
                duration = min(whole['duration_hours'], duration_limit)
                distance = min(remaining, whole['speed_over_ground'] * duration)
                segment = condition_estimate(distance, edge['heading'], env, conditions_when)
                end_fraction = (traveled + distance) / edge['distance_nm']
                segment.update(position=[position[1], position[0]],
                    end_position=[p[1] + end_fraction * (q[1] - p[1]), p[0] + end_fraction * (q[0] - p[0])])
                segments.append(segment)
                elapsed += segment['duration_hours']
                traveled += distance
                remaining -= distance
        return {'path': path, 'segments': segments,
                'duration_hours': elapsed,
                'fuel_t': sum(s['fuel_t'] for s in segments),
                'ranking_cost_t': sum(s['fuel_t'] + s['uncertainty_allowance_t'] for s in segments)}

    sections = []
    track_details = []
    modelled_joins = []
    if voyage:
        baseline_path = []
        grid_nodes = list(nodes)
        exact = {nodes[n]: n for n in grid_nodes}

        def recorded_node(point):
            if point not in exact:
                key = (-1, len(exact))
                exact[point] = key
                nodes[key] = point
            return exact[point]

        def attach_terminal(node):
            if node[0] >= 0 or node in terminal_links:
                return
            point = nodes[node]
            nearest = sorted((haversine(point, nodes[n]), n) for n in grid_nodes
                             if abs(point[0]-nodes[n][0]) <= 3*step and abs(point[1]-nodes[n][1]) <= 3*step)
            for _, neighbor in nearest[:12]:
                if not land.blocks_cargo_edge(point, nodes[neighbor]):
                    terminal_links[node].append(neighbor)
                    terminal_links[neighbor].append(node)

        port_names = {str(p['id']): p['name'] for p in records('ports')}
        for leg, points in voyage:
            section = []
            for point in points:
                node = recorded_node(point)
                if not section or section[-1] != node:
                    section.append(node)
            for node in (section[0], section[-1]):
                attach_terminal(node)
            if baseline_path and baseline_path[-1] != section[0]:
                left, right = nodes[baseline_path[-1]], nodes[section[0]]
                geometry_cache[baseline_path[-1],section[0]] = edge_data(left, right)
                modelled_joins.append([[left[1],left[0]], [right[1],right[0]]])
            for left, right in zip(section, section[1:]):
                geometry_cache[left,right] = edge_data(nodes[left], nodes[right])
            baseline_path.extend(section[1:] if baseline_path and section[0] == baseline_path[-1] else section)
            sections.append(section)
            track_details.append({'origin':leg.origin, 'destination':leg.destination, 'mmsi':leg.mmsi,
                                  'origin_name':port_names.get(leg.origin, leg.origin),
                                  'destination_name':port_names.get(leg.destination, leg.destination),
                                  'vessel':leg.fixes[0].name, 'sources':sorted({f.source for f in leg.fixes}),
                                  'departure':iso(leg.fixes[0].time), 'arrival':iso(leg.fixes[-1].time),
                                  'position_count':len(points)})
        start, end = baseline_path[0], baseline_path[-1]
        same_voyage = all(a.sequence == b.sequence and b.ordinal == a.ordinal+1
                          for (a,_), (b,_) in zip(voyage, voyage[1:]))
        source_type = 'direct' if len(voyage)==1 else 'same_ship' if same_voyage else 'combined'
        label = {'direct':'Recorded direct voyage','same_ship':'Recorded voyage with stops',
                 'combined':'Combined recorded legs'}[source_type]
        port_access_method = 'recorded_offshore_positions'
    else:
        try:
            start = grid_endpoint(origin, land, nodes, step, terminal_links, (-2, 0))
            end = grid_endpoint(destination, land, nodes, step, terminal_links, (-2, 1))
        except PortAccessError as exc:
            raise RouteUnavailable(str(exc)) from exc
        if haversine(nodes[start], nodes[end]) < .001:
            raise RouteUnavailable('These ports share the same modelled sea approach. The grid cannot compare their harbour passage.')
        if (abs(nodes[start][0] - nodes[end][0]) <= 2.5 * step and
                abs(nodes[start][1] - nodes[end][1]) <= 2.5 * step and
                not land.blocks_cargo_edge(nodes[start], nodes[end])):
            terminal_links[start].append(end)
            terminal_links[end].append(start)
        port_access_method = 'coastline_checked_approach'
        baseline_path = estimate_baseline()
        sections = [baseline_path]
        source_type, label = 'estimated', 'Estimated sea route'
    port_access_warnings = []
    endpoints = {}
    for role, port, pin, node in (('origin', origin, a, start), ('destination', destination, b, end)):
        point = nodes[node]
        gap = haversine(pin, point)
        reference = APPROACHES.get(port.get('id')) if not voyage else None
        endpoint_label = reference[1] if reference else 'Recorded ship position' if voyage else 'Modelled harbour-side water point'
        endpoints[role] = {'label': endpoint_label, 'coordinates': [point[1], point[0]],
                           'source_url': reference[2] if reference else None,
                           'distance_to_port_pin_km': round(gap, 2)}
        if reference or gap > .1:
            name = port.get('name') or port.get('id') or 'Port'
            port_access_warnings.append(f'{name}: both routes use {endpoint_label} ({gap:.1f} km from the port marker in a straight line). The remaining harbour or river passage is excluded from distance, time, fuel and CO2.')
    passage_start, passage_end = start, end
    source = {'type': source_type, 'label': label, 'legs': track_details, 'estimated_joins': modelled_joins,
              'history_days': MAX_AGE.days, 'as_of': iso(cutoff),
              'required_stops': [leg.destination for leg, _ in voyage[:-1]]}
    timings['baseline_geometry_seconds'] = round(time.perf_counter() - started, 3)
    phase = time.perf_counter()
    if forecast_loader is not None:
        snapshot = forecast_loader([[nodes[n][1], nodes[n][0]] for n in baseline_path], land)
        marine, weather = snapshot['marine'], snapshot['weather']
        forecast_metadata = snapshot.get('metadata', {})
        # Dense corridor requests support a smaller spatial interpolation radius.
        # Fallback regional-only missions retain and disclose the original limit.
        radius = 100 if forecast_metadata.get('corridor_status') == 'AVAILABLE' else 300
        field = RouteEnvironment(marine, weather, max_distance_km=radius)
    timings['forecast_preparation_seconds'] = round(time.perf_counter() - phase, 3)
    phase = time.perf_counter()
    # An optimistic fuel bound directs the search toward the destination without
    # changing the fuel model. Even a perfectly following peak current cannot
    # beat this calm-water rate per mile. Unknown/current-free inputs use zero.
    peak_current_ms = 0.0
    for sample in marine:
        hourly = sample.get('hourly') or {}
        factor = SPEED_FACTORS.get((sample.get('hourly_units') or {}).get('ocean_current_velocity'))
        if factor is not None:
            for value in hourly.get('ocean_current_velocity', []):
                value = numeric(value)
                if value is not None:
                    peak_current_ms = max(peak_current_ms, value * factor)
        value = numeric(sample.get('current_speed_ms'))
        if value is not None:
            peak_current_ms = max(peak_current_ms, value)
    if marine:
        fuel_lower_bound_per_nm = reference_fuel_tpd / 24 / (speed_knots + peak_current_ms * 1.94384449)
        # Shortest remaining *sea* distance is a much stronger lower bound than
        # a straight line across India. Geometry is reused by all fuel searches.
    if marine and len(sections) == 1:
        sea_remaining[end] = 0.0
        pending = [(0.0, end)]
        while pending:
            value, node = heapq.heappop(pending)
            if value > sea_remaining[node]:
                continue
            for nxt, edge in neighbors(node):
                proposed = value + edge['distance_nm']
                if proposed < sea_remaining.get(nxt, float('inf')):
                    sea_remaining[nxt] = proposed
                    heapq.heappush(pending, (proposed, nxt))
    timings['sea_distance_index_seconds'] = round(time.perf_counter() - phase, 3)
    baseline_run = evaluate(baseline_path)
    if baseline_run is None:
        raise RouteUnavailable('The baseline route cannot be traversed at the requested speed under the available current forecast.')
    runs = [baseline_run]
    signatures = {tuple(baseline_path)}
    # Independent time-aware and departure-snapshot searches provide alternatives.
    # Every candidate, including the conventional baseline, is then evaluated with
    # actual cumulative voyage times and exactly the same physical model.
    phase = time.perf_counter()
    def through_stops(fixed_time):
        nonlocal start, end
        path, elapsed = [], 0.0
        deadline = time.monotonic() + 15
        for section in sections:
            start, end = section[0], section[-1]
            remaining_distance.clear()
            if path and path[-1] != start:
                join = evaluate([path[-1], start], elapsed)
                if join is None:
                    return None
                elapsed += join['duration_hours']
            try:
                part = search_fuel(fixed_time, elapsed, deadline)
            except RouteUnavailable:
                part = section
            result = evaluate(part, elapsed)
            if result is None:
                return None
            elapsed += result['duration_hours']
            path.extend(part[1:] if path and path[-1] == start else part)
        return path

    for fixed_time in ((False, True) if marine or weather else ()):
        candidate = through_stops(fixed_time)
        if candidate and tuple(candidate) not in signatures:
            signatures.add(tuple(candidate))
            run = evaluate(candidate)
            if run is not None:
                runs.append(run)
    start, end = passage_start, passage_end
    remaining_distance.clear()
    timings['single_arrival_search_seconds'] = round(time.perf_counter() - phase, 3)
    phase = time.perf_counter()
    if (marine or weather) and len(sections) == 1:
        additional, search_stats = arrival_candidates(start, end, neighbors, estimate,
            max_hours=max(baseline_run['duration_hours'] * 1.5, baseline_run['duration_hours'] + 8), heuristic=heuristic)
    else:
        additional, search_stats = [], {'expanded_labels': 0, 'limit_reached': False,
            'reason': 'Single-arrival alternatives preserve intermediate stops.' if len(sections)>1
                      else 'No environmental samples; no forecast-based route benefit can be established.'}
    for candidate in additional:
        signature = tuple(candidate)
        if signature not in signatures:
            signatures.add(signature)
            run = evaluate(candidate)
            if run is not None:
                runs.append(run)
    timings['multi_arrival_search_seconds'] = round(time.perf_counter() - phase, 3)
    # A candidate can leave the initially sampled baseline corridor. Obtain
    # forecasts at its actual uncovered positions before accepting its savings.
    # Accumulate the data and re-evaluate ALL paths with one shared field; never
    # compare a newly covered candidate with an older baseline estimate.
    phase = time.perf_counter()
    repair = {'attempts': 0, 'maximum_attempts': 2, 'budget_seconds': 20,
              'requested_positions': 0, 'note': None}
    attempted_positions = set()
    repair_deadline = time.monotonic() + repair['budget_seconds']
    if forecast_enricher is not None:
        for _ in range(repair['maximum_attempts']):
            provisional = min((run for run in runs if run['fuel_t'] <= baseline_run['fuel_t'] + 1e-9),
                              key=lambda run: (run['ranking_cost_t'], run['fuel_t']))
            needs_data = [run for run in (baseline_run, provisional) if not complete_forecasts(run)]
            positions = sorted({tuple(segment[key]) for run in needs_data for segment in run['segments']
                                if not all(segment.get(flag, False) for flag in ENVIRONMENT_FLAGS)
                                for key in ('position', 'end_position')})
            remaining_budget = repair_deadline - time.monotonic()
            identity = tuple(positions)
            if not positions or identity in attempted_positions or remaining_budget < .1:
                break
            attempted_positions.add(identity)
            repair['attempts'] += 1
            repair['requested_positions'] += len(positions)
            snapshot = {'marine': marine, 'weather': weather or [], 'metadata': forecast_metadata}
            try:
                expanded = forecast_enricher([list(point) for point in positions], land, snapshot,
                                            budget_seconds=remaining_budget)
            except (OSError, ValueError, RuntimeError) as exc:
                repair['note'] = f'Additional forecasts could not be obtained ({type(exc).__name__}); incomplete candidates cannot claim fuel savings.'
                break
            marine, weather = expanded['marine'], expanded['weather']
            forecast_metadata = expanded.get('metadata', forecast_metadata)
            field = RouteEnvironment(marine, weather, max_distance_km=field.max_distance_km)
            reevaluated = [evaluate(run['path']) for run in runs]
            if reevaluated[0] is None:
                raise RouteUnavailable('The baseline route cannot be traversed at the requested speed under the additional current forecasts.')
            runs = [run for run in reevaluated if run is not None]
            baseline_run = runs[0]
    repair['remaining_incomplete_candidates'] = sum(not complete_forecasts(run) for run in runs[1:])
    timings['forecast_gap_repair_seconds'] = round(time.perf_counter() - phase, 3)
    optimized_run = select_supported_run(runs)
    complete_comparison = complete_forecasts(baseline_run) and complete_forecasts(optimized_run)

    def summarize(run):
        path, segments = run['path'], run['segments']
        totals = {key: sum(s[key] for s in segments)
                  for key in ('distance_nm', 'duration_hours', 'fuel_t', 'co2_t')}
        distance = max(totals['distance_nm'], .001)
        statuses = defaultdict(int)
        for segment in segments:
            statuses[segment['forecast_status']] += 1
        times = sorted(s['observation_time'] for s in segments if s['observation_time'])
        ages = [s['observation_age_hours'] for s in segments if s['observation_age_hours'] is not None]
        downloads = [s['oldest_download_at'] for s in segments if s.get('oldest_download_at')]
        sample_distances = [s['sample_distance_km'] for s in segments if s.get('sample_distance_km') is not None]
        coverage = {name: round(100 * sum(s['distance_nm'] for s in segments if s.get(flag)) / distance, 1)
                    for name, flag in (('forecast_coverage_pct', 'environment_available'),
                                       ('current_coverage_pct', 'current_available'),
                                       ('wave_coverage_pct', 'waves_available'),
                                       ('wind_coverage_pct', 'wind_available'))}
        effects = {name: round(sum(s.get(key, 0) for s in segments), 4)
                   for name, key in (('calm_water_fuel_t', 'calm_fuel_t'),
                                     ('current_effect_t', 'current_fuel_delta_t'),
                                     ('wave_effect_t', 'wave_fuel_t'),
                                     ('wind_effect_t', 'wind_fuel_t'))}
        effects['attribution_order'] = 'calm -> currents -> waves -> wind'
        def covered_mean(value_key, available_key):
            covered = [s for s in segments if s.get(available_key) and s.get(value_key) is not None]
            covered_distance = sum(s['distance_nm'] for s in covered)
            return round(sum(s[value_key] * s['distance_nm'] for s in covered) / covered_distance, 3) if covered_distance else None
        return {**{k: round(v, 3) for k, v in totals.items()}, **coverage,
                'coordinates': [[nodes[n][1], nodes[n][0]] for n in path],
                'mean_current_knots': covered_mean('current_knots', 'current_available'),
                'mean_current_speed_ms': covered_mean('current_speed_ms', 'current_available'),
                'mean_wave_height': covered_mean('wave_height', 'waves_available'),
                'mean_wave_period': covered_mean('wave_period', 'waves_available'),
                'mean_wind_speed_ms': covered_mean('wind_speed_ms', 'wind_available'),
                'environment_mean_basis': 'Distance-weighted mean over the forecast-covered portion only; unknown conditions are not counted as calm.',
                'environment_effects': effects, 'land_intersections': 0,
                'has_complete_forecasts': complete_forecasts(run),
                'segments': len(segments), 'speed_knots': speed_knots,
                'departure_time': iso(forecast_reference),
                'arrival_time': iso(forecast_reference + timedelta(hours=totals['duration_hours'])),
                'forecast': {'provenance': 'MODEL FORECAST', 'requested_time': iso(forecast_reference),
                    'selection': 'Forecasts along cumulative voyage times; evaluation splits at hourly selection and expiry boundaries and interpolates nearby valid samples.',
                    'coverage_label': 'Complete current, wave and wind coverage' if complete_forecasts(run) else 'Incomplete forecast coverage; unobserved effects are not applied and the estimate has limited support.',
                    'observation_time_range': [times[0], times[-1]] if times else [],
                    'maximum_observation_age_hours': max(ages) if ages else None,
                    'oldest_download_at': min(downloads) if downloads else None,
                    'download_times_known': bool(downloads) and all(s.get('oldest_download_at') for s in segments
                        if any(s.get(flag) for flag in ('current_available', 'waves_available', 'wind_available'))),
                    'maximum_sample_distance_km': round(max(sample_distances), 1) if sample_distances else None,
                    'segment_status_counts': dict(statuses)},
                'voyage_conditions': [{k: s.get(k) for k in ('forecast_at', 'distance_nm', 'duration_hours', 'current_knots', 'current_speed_ms', 'wave_height', 'wave_period', 'wind_speed_ms', 'fuel_t', 'forecast_status', 'wind_forecast_status', 'position', 'end_position', *ENVIRONMENT_FLAGS)} for s in segments]}

    baseline, optimized = summarize(baseline_run), summarize(optimized_run)
    baseline['route_source'] = source
    if baseline_run['path'] == optimized_run['path']:
        optimized['route_source'] = source
    fuel_saved = max(0, baseline_run['fuel_t'] - optimized_run['fuel_t'])
    savings = {'fuel_t': round(fuel_saved, 3),
               'fuel_pct': round(100 * fuel_saved / max(baseline_run['fuel_t'], .0001), 2),
               'co2_t': round(sum(s['co2_t'] for s in baseline_run['segments']) - sum(s['co2_t'] for s in optimized_run['segments']), 3),
               'distance_nm': round(baseline['distance_nm'] - optimized['distance_nm'], 2),
               'eta_minutes': round((optimized['duration_hours'] - baseline['duration_hours']) * 60, 1)}
    minimum_coverage = min(r[k] for r in (baseline, optimized)
                           for k in ('current_coverage_pct', 'wave_coverage_pct', 'wind_coverage_pct'))
    any_coverage = any(segment.get(flag, False) for run in (baseline_run, optimized_run)
                       for segment in run['segments'] for flag in ENVIRONMENT_FLAGS)
    evidence_status = 'SUPPORTED' if complete_comparison else 'LIMITED' if any_coverage else 'INSUFFICIENT'
    evidence_notes = ['Fuel and windage parameters are illustrative and require vessel-specific calibration; these are model estimates, not measured voyage savings.',
                      f'Coverage means valid model fields were available within the {field.max_distance_km:g} km sampling radius; it does not establish forecast accuracy or local navigational safety.']
    baseline_note = (f'{label}. No qualifying recorded itinerary was found. The full baseline is estimated using a land-clear minimum-distance search (Dijkstra).'
                     if not voyage else f'{label}. Ship positions determine the baseline. Both passages visit the same stops in order; time and fuel at berth are excluded.')
    if modelled_joins:
        baseline_note += ' Short connections between recorded endpoints at intermediate ports are estimated on both passages.'
    evidence_notes.append(baseline_note)
    if near_crossing:
        evidence_notes.append(palk_passage.PASSAGE_NOTE)
    if forecast_metadata.get('note'):
        evidence_notes.append(forecast_metadata['note'])
    if repair['note']:
        evidence_notes.append(repair['note'])
    if repair['remaining_incomplete_candidates']:
        evidence_notes.append('Alternative passages with remaining forecast gaps were excluded from fuel-saving selection.')
    if search_stats['limit_reached'] or search_limits:
        evidence_notes.append('The route search reached a calculation limit; other lower-fuel passages may exist beyond the assessed candidates.')
    used_downloads = [r['forecast']['oldest_download_at'] for r in (baseline, optimized) if r['forecast']['oldest_download_at']]
    oldest_download = min(used_downloads) if used_downloads else None
    download_age = max(0, (utc_time() - utc_time(oldest_download)).total_seconds() / 3600) if oldest_download else None
    freshness = 'UNKNOWN' if download_age is None or not all(r['forecast']['download_times_known'] for r in (baseline, optimized)) else 'STALE' if download_age >= 6 else 'FRESH'
    if freshness != 'FRESH':
        evidence_notes.append('Forecast download age is unknown.' if freshness == 'UNKNOWN' else 'Some forecasts used in this comparison were downloaded more than six hours ago; newer model runs may be available.')
    evidence_notes.extend(port_access_warnings)
    if not complete_comparison:
        evidence_notes.append('At least one environmental field is unavailable for part of the voyage. Missing conditions are unknown, not measured calm water; no positive fuel saving is claimed for an incomplete comparison.')
    if savings['fuel_pct'] < 1:
        evidence_notes.append('The small estimated difference should not be treated as a demonstrated operational saving without a quantified model-error assessment.')
    if baseline_run['path'] == optimized_run['path']:
        evidence_notes.append('The baseline route was retained because no lower-fuel alternative qualified with complete forecasts on both passages.' if not complete_comparison or repair['remaining_incomplete_candidates'] else 'The assessed alternative routes did not improve on the baseline route under these conditions; zero saving is valid.')
    horizon = min((s['coverage_end'] for r in (baseline_run, optimized_run) for s in r['segments'] if s.get('coverage_end')), default=None)
    return {'baseline': baseline, 'optimized': optimized, 'savings': savings,
            'passage_restrictions': {'palk_through_passage_excluded': True,
                                     'palk_region_in_graph': near_crossing,
                                     'sources': [palk_passage.PORT_SOURCE, palk_passage.SHIPPING_SOURCE]},
            'fuel_model': {'reference_burn_tpd': reference_fuel_tpd, 'reference_speed_knots': speed_knots,
                           'vessel_calibrated': False, 'wind': WIND_MODEL_ASSUMPTIONS},
            'forecast_reference_time': iso(forecast_reference), 'origin': origin, 'destination': destination,
            'candidates': [{'coordinates': [[nodes[n][1], nodes[n][0]] for n in r['path']],
                            'objective': label if r is baseline_run else 'time-aware estimated fuel',
                            'has_complete_forecasts': complete_forecasts(r),
                            'fuel_t': round(r['fuel_t'], 3)} for r in runs],
            'optimization': {'method': 'Bounded multi-arrival search plus single-arrival and departure-snapshot alternatives; all candidates evaluated along actual voyage times.',
                             'candidates_evaluated': len(runs), 'same_speed': True,
                             'search': search_stats,
                             'single_arrival_limits': search_limits,
                             'forecast_gap_repair': repair,
                             'positive_savings_require_complete_forecasts': True,
                             'timings': {**timings, 'total_seconds': round(time.perf_counter() - started, 3)},
                             'guaranteed_global_optimum': False,
                             'evaluation': 'Candidates are re-evaluated in subsegments split at hourly forecast-selection and coverage-end boundaries.',
                             'missing_data_ranking_allowance': 'Up to 25% of estimated segment fuel, proportional to missing current/wave/wind fields. Ranking only; never added to reported fuel or savings.'},
            'evidence': {'status': evidence_status,
                         'label': {'SUPPORTED': 'Forecast-supported model estimate', 'LIMITED': 'Partially supported estimate', 'INSUFFICIENT': 'Insufficient forecast support'}[evidence_status],
                         'notes': evidence_notes, 'minimum_coverage_pct': minimum_coverage,
                         'complete_comparison': complete_comparison,
                         'comparison': 'Same cruise speed; same departure; both evaluated with voyage-time forecasts.',
                         'forecast_horizon_end': horizon},
            'forecast_data': {**forecast_metadata, 'status': freshness, 'oldest_download_at': oldest_download,
                              'download_age_hours': round(download_age, 2) if download_age is not None else None,
                              'maximum_interpolation_radius_km': field.max_distance_km},
            'uncertainty': {'status': 'UNQUANTIFIED', 'validated_with_ship_records': False,
                            'message': 'Forecast and fuel prediction errors have not been measured for this passage. Estimated savings are not guaranteed.'},
            'graph': {'water_nodes': len(nodes), 'evaluated_nodes': len(visited | distance_component),
                      'evaluated_edges': len(geometry_cache), 'land_rejected_edges': len(rejected), 'grid_degrees': step},
            'port_access': {'origin_offshore_distance_km': round(haversine(a, nodes[start]), 2),
                            'destination_offshore_distance_km': round(haversine(b, nodes[end]), 2),
                            'version': 1, 'method': port_access_method, **endpoints,
                            'harbour_approaches_included': False, 'warnings': port_access_warnings},
            'explanation': f"At the same {speed_knots:g} kt cruise speed and departure time, the optimal route estimates {savings['fuel_pct']:.2f}% ({savings['fuel_t']:.3f} t) less fuel than the baseline route. Both passages use current, wave and wind forecasts at expected segment entry times. Arrival changes by {savings['eta_minutes']:+.1f} minutes. {evidence_notes[0]}",
            'assumptions': ['Fuel-efficiency decision support; not a certified navigational route.',
                baseline_note,
                f'Operator reference burn is {reference_fuel_tpd:g} t/day at the same requested {speed_knots:g} kt speed through water on both routes. No speed reduction or optimized-only fuel discount is applied.',
                f'Comparison endpoints use the {port_access_method} method; unresolved harbour approaches are excluded. Generalized land buffer is approximately {safety_buffer_km:g} km. Bathymetry, charted hazards, traffic rules and legal restrictions are not validated.',
                f'Current vectors, waves and wind are spatially interpolated from nearby valid model forecasts within {field.max_distance_km:g} km, at cumulative voyage times. Final evaluation splits segments at hourly selection and expiry boundaries; conditions are constant within each evaluated subsegment.',
                'Expired forecasts and missing fields are never substituted with stale conditions. Missing effects are not applied to reported fuel. A disclosed uncertainty allowance discourages poorly covered candidates during search; it is not consumed fuel.',
                'Wave resistance and generic windage are illustrative physical approximations, not a vessel-calibrated performance model. CO2 uses the default HFO conversion factor 3.114 t/t.',
                'Search uses bounded arrival labels and a finite regional grid. The selected route is the best assessed eligible candidate under the disclosed ranking, not a proven global optimum. Zero saving is valid.',
                *evidence_notes]}
