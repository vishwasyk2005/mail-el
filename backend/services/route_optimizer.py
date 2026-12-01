import heapq
import math
import time
from collections import defaultdict
from datetime import timedelta
from backend.services.route_environment import RouteEnvironment
from backend.services.geospatial import get_land_mask,haversine,bearing
from backend.models.fuel_model import segment_estimate,WIND_MODEL_ASSUMPTIONS
from backend.services.forecast_environment import select_forecast,utc_time,iso,numeric,SPEED_FACTORS
from backend.services.route_search import arrival_candidates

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
                   forecast_enricher=None):
    """Compare a shortest sea path and bounded time-aware candidates at equal STW.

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
    minlat, maxlat = min(a[0], b[0]) - 1.7, max(a[0], b[0]) + 1.7
    minlon, maxlon = min(a[1], b[1]) - 1.7, max(a[1], b[1]) + 1.7
    cross_peninsula = ((a[1] < 78.5 < b[1] or b[1] < 78.5 < a[1])
                       and (a[0] > 8.5 or b[0] > 8.5))
    if cross_peninsula:
        minlat, minlon, maxlon = min(minlat, 5.0), min(minlon, 74.0), max(maxlon, 82.5)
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
    start = min(nodes, key=lambda n: haversine(a, nodes[n]))
    end = min(nodes, key=lambda n: haversine(b, nodes[n]))
    initial_start, initial_end = start, end
    port_access_method = 'nearest_offshore'
    port_access_limit_km = 80
    port_access_warnings = []
    if start == end:
        raise RouteUnavailable('Both ports snap to the same offshore grid node. Choose farther-apart ports; this grid cannot resolve their passage.')
    if haversine(a, nodes[start]) > 150 or haversine(b, nodes[end]) > 150:
        raise RouteUnavailable('A port could not be connected to the regional offshore grid within 150 km. Harbour and inland approaches cannot be modeled by this grid.')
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

    def heuristic(node, objective='fuel'):
        if node not in remaining_distance:
            remaining_distance[node] = haversine(nodes[node], nodes[end]) / 1.852
        distance = sea_remaining.get(node, remaining_distance[node]) if objective != 'distance' else remaining_distance[node]
        return distance * (1 if objective == 'distance' else fuel_lower_bound_per_nm)

    def neighbors(node):
        for dy, dx in offsets:
            other = (node[0] + dy, node[1] + dx)
            key = (node, other)
            if other not in nodes or key in rejected:
                continue
            if key not in geometry_cache:
                p, q = nodes[node], nodes[other]
                if land.intersects(p, q):
                    rejected.update((key, (other, node)))
                    continue
                geometry_cache[key] = {
                    'distance_nm': haversine(p, q) / 1.852, 'heading': bearing(p, q),
                    'start': p, 'end': q,
                    'midpoint': ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)}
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

    def search(objective, fixed_time=False):
        deadline = time.monotonic() + 15 if objective != 'distance' else float('inf')
        costs, elapsed, previous = {start: 0}, {start: 0}, {}
        queue, closed = [(heuristic(start, objective), 0, start)], set()
        if objective == 'distance':
            distance_component.clear()
        while queue:
            if time.monotonic() >= deadline:
                search_limits.append('Departure-snapshot search reached its 15-second limit.' if fixed_time else 'Single-arrival search reached its 15-second limit.')
                raise RouteUnavailable('Candidate search time budget reached; assessed passages remain available.')
            _, value, node = heapq.heappop(queue)
            if node in closed:
                continue
            closed.add(node)
            visited.add(node)
            if objective == 'distance':
                distance_component.add(node)
            if node == end:
                path = [end]
                while path[-1] != start:
                    path.append(previous[path[-1]])
                return path[::-1]
            for nxt, edge in neighbors(node):
                if nxt in closed:
                    continue
                if objective == 'distance':
                    weight = edge['distance_nm']
                    duration = weight / speed_knots
                else:
                    segment = estimate(edge, 0 if fixed_time else elapsed[node])
                    if not math.isfinite(segment['fuel_t']) or not segment.get('navigable', True):
                        continue
                    weight = segment['fuel_t'] + segment['uncertainty_allowance_t']
                    duration = segment['duration_hours']
                proposed = value + weight
                if proposed < costs.get(nxt, float('inf')):
                    costs[nxt], elapsed[nxt], previous[nxt] = proposed, elapsed[node] + duration, node
                    priority = heuristic(nxt, objective) * (1 if objective == 'distance' else 1.15)
                    heapq.heappush(queue, (proposed + priority, proposed, nxt))
        raise RouteUnavailable('No land-clear connection was found at the requested speed. Try a regional port pair or reduce the safety buffer.')

    def reconnect_offshore_endpoints():
        """Find nearby endpoints sharing actual land-clear graph connectivity.

        River/harbour cells can be water yet isolated at this cartographic scale.
        The fallback excludes their approach instead of drawing a connector over
        land or changing coastline constraints. Working nearest-node routes never
        enter this fallback, so their endpoints and physical comparison stay put.
        """
        nonlocal start, end, port_access_method, port_access_limit_km
        origins = sorted((haversine(a, point), node) for node, point in nodes.items()
                         if haversine(a, point) <= 150)
        destinations = sorted((haversine(b, point), node) for node, point in nodes.items()
                              if haversine(b, point) <= 150)
        if not origins or not destinations:
            raise RouteUnavailable('No connected offshore endpoints were found within 150 km of both ports. The excluded harbour approaches exceed this regional model limit.')
        # Reuse the source component already traversed by a failed distance
        # search, then inspect only other components near a possible origin.
        labels = {node: 0 for node in distance_component}
        next_label = 1
        for _, candidate in origins:
            if candidate in labels:
                continue
            label = next_label
            next_label += 1
            labels[candidate] = label
            pending = [candidate]
            while pending:
                node = pending.pop()
                for other, _ in neighbors(node):
                    if other not in labels:
                        labels[other] = label
                        pending.append(other)
        nearest_origins, nearest_destinations = {}, {}
        for distance, node in origins:
            nearest_origins.setdefault(labels[node], (distance, node))
        for distance, node in destinations:
            if node in labels:
                nearest_destinations.setdefault(labels[node], (distance, node))
        common = nearest_origins.keys() & nearest_destinations.keys()
        candidates = [(nearest_origins[label][0] + nearest_destinations[label][0],
                       nearest_origins[label][1], nearest_destinations[label][1])
                      for label in common
                      if nearest_origins[label][1] != nearest_destinations[label][1]]
        if not candidates:
            raise RouteUnavailable('No land-clear sea passage connects offshore points within 150 km of both ports. This grid cannot resolve their harbour or river approaches.')
        _, start, end = min(candidates)
        remaining_distance.clear()
        port_access_method = 'connected_offshore_fallback'
        port_access_limit_km = 150
        for port, point, old_node, new_node in ((origin, a, initial_start, start),
                                               (destination, b, initial_end, end)):
            approach_km = haversine(point, nodes[new_node])
            if new_node != old_node or approach_km > 80:
                name = str(port.get('name') or port.get('id') or 'Selected port')
                port_access_warnings.append(
                    f'Sea passage only: {name} harbour/river approach (~{approach_km:.1f} km) is excluded from reported distance, time, fuel and CO2. Both routes use the same connected offshore endpoint; the excluded approach is not a navigationally verified connector.')

    def evaluate(path):
        elapsed, segments = 0.0, []
        for x, y in zip(path, path[1:]):
            edge = geometry_cache[x, y]
            remaining, traveled = edge['distance_nm'], 0.0
            while remaining > 1e-9:
                when = forecast_reference + timedelta(hours=elapsed)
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

    if haversine(a, nodes[start]) > 80 or haversine(b, nodes[end]) > 80:
        reconnect_offshore_endpoints()
        baseline_path = search('distance')
    else:
        try:
            baseline_path = search('distance')
        except RouteUnavailable:
            reconnect_offshore_endpoints()
            baseline_path = search('distance')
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
    for fixed_time in ((False, True) if marine or weather else ()):
        try:
            candidate = search('fuel', fixed_time=fixed_time)
        except RouteUnavailable:
            continue
        signature = tuple(candidate)
        if signature not in signatures:
            signatures.add(signature)
            run = evaluate(candidate)
            if run is not None:
                runs.append(run)
    timings['single_arrival_search_seconds'] = round(time.perf_counter() - phase, 3)
    phase = time.perf_counter()
    # Preserve the previous candidates while exploring several arrivals at a
    # node. Later arrivals can encounter different currents or wave conditions.
    if marine or weather:
        additional, search_stats = arrival_candidates(start, end, neighbors, estimate,
            max_hours=max(baseline_run['duration_hours'] * 1.5, baseline_run['duration_hours'] + 8), heuristic=heuristic)
    else:
        additional, search_stats = [], {'expanded_labels': 0, 'limit_reached': False,
            'reason': 'No environmental samples; no forecast-based route benefit can be established.'}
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
            'fuel_model': {'reference_burn_tpd': reference_fuel_tpd, 'reference_speed_knots': speed_knots,
                           'vessel_calibrated': False, 'wind': WIND_MODEL_ASSUMPTIONS},
            'forecast_reference_time': iso(forecast_reference), 'origin': origin, 'destination': destination,
            'candidates': [{'coordinates': [[nodes[n][1], nodes[n][0]] for n in r['path']],
                            'objective': 'shortest distance' if r is baseline_run else 'time-aware estimated fuel',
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
            'graph': {'water_nodes': len(nodes), 'evaluated_nodes': len(visited),
                      'evaluated_edges': len(geometry_cache), 'land_rejected_edges': len(rejected), 'grid_degrees': step},
            'port_access': {'origin_offshore_distance_km': round(haversine(a, nodes[start]), 2),
                            'destination_offshore_distance_km': round(haversine(b, nodes[end]), 2),
                            'method': port_access_method, 'maximum_offshore_distance_km': port_access_limit_km,
                            'harbour_approaches_included': False, 'warnings': port_access_warnings},
            'explanation': f"At the same {speed_knots:g} kt cruise speed and departure time, the optimal route estimates {savings['fuel_pct']:.2f}% ({savings['fuel_t']:.3f} t) less fuel than the baseline route. Both passages use current, wave and wind forecasts at expected segment entry times. Arrival changes by {savings['eta_minutes']:+.1f} minutes. {evidence_notes[0]}",
            'assumptions': ['Fuel-efficiency decision support; not a certified navigational route.',
                'Baseline route means the shortest land-clear sea path used for comparison. Optimal route means the selected best assessed eligible candidate under the disclosed fuel and forecast-coverage ranking; it is not a proven global optimum.',
                f'Operator reference burn is {reference_fuel_tpd:g} t/day at the same requested {speed_knots:g} kt speed through water on both routes. No speed reduction or optimized-only fuel discount is applied.',
                f'Port coordinates are snapped to offshore grid nodes; harbour approaches are excluded. Generalized land buffer is approximately {safety_buffer_km:g} km. Bathymetry, charted hazards, traffic rules and legal restrictions are not validated.',
                f'Current vectors, waves and wind are spatially interpolated from nearby valid model forecasts within {field.max_distance_km:g} km, at cumulative voyage times. Final evaluation splits segments at hourly selection and expiry boundaries; conditions are constant within each evaluated subsegment.',
                'Expired forecasts and missing fields are never substituted with stale conditions. Missing effects are not applied to reported fuel. A disclosed uncertainty allowance discourages poorly covered candidates during search; it is not consumed fuel.',
                'Wave resistance and generic windage are illustrative physical approximations, not a vessel-calibrated performance model. CO2 uses the default HFO conversion factor 3.114 t/t.',
                'Search uses bounded arrival labels and a finite regional grid. The selected route is the best assessed eligible candidate under the disclosed ranking, not a proven global optimum. Zero saving is valid.',
                *evidence_notes]}
