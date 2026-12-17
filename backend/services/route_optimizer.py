import heapq
import math
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from backend.services.route_environment import RouteEnvironment
from backend.services.geospatial import get_land_mask,haversine
from backend.models.fuel_model import WIND_MODEL_ASSUMPTIONS
from backend.services.passage_fuel import PassageFuel, edge_data
from backend.services.vessel_profiles import get_profile
from backend.services.passage_options import departure_options, port_blair_goal, straighten, optimize_offsets
from backend.services.forecast_environment import select_forecast,utc_time,iso,numeric,SPEED_FACTORS
from backend.services.data_catalog import records
from backend.services.port_access import PLANNING_APPROACHES, PortAccessError, connect_water_point, grid_endpoint
from backend.services import palk_passage, shipping_lanes, traffic_density
from backend.services.route_search import arrival_candidates
from backend.services.open_water_search import flank_candidates
from backend.services.voyage_tracks import local_legs, local_ship_positions, partial_passage, fit_fragment, candidate_itineraries, MAX_AGE

class RouteUnavailable(ValueError):
    pass

ENVIRONMENT_FLAGS = ('current_available', 'waves_available', 'wind_available')
OFFSET_SEARCH_BUDGET_SECONDS = 60


@dataclass
class VesselSearch:
    """Checked geometries, never another ship's costs, for one comparison."""
    constraints: tuple
    paths: list
    finish: Callable


def compare_searches(searches):
    """Replay the union of compatible candidates at each ship's own power limits."""
    pool = defaultdict(dict)
    for search in searches:
        pool[search.constraints].update(dict.fromkeys(search.paths))
    return [search.finish(pool[search.constraints]) for search in searches]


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
    best = min(eligible, key=lambda run: (run['ranking_cost_t'], run['fuel_t']))
    return best if best['fuel_t'] < baseline['fuel_t'] - 1e-9 else baseline


def nearest_environment(lat,lon,marine,max_distance_km=600,planned_at=None):
    valid=[x for x in marine if x.get('latitude') is not None and x.get('longitude') is not None]
    if not valid:
        return {}
    item=min(valid,key=lambda m:haversine((lat,lon),(m['latitude'],m['longitude'])))
    distance=haversine((lat,lon),(item['latitude'],item['longitude']))
    return {**select_forecast(item,planned_at),'sample_distance_km':round(distance,1)} if distance<=max_distance_km else {}

def recorded_points(voyage):
    # Flattening includes the checked water connection between recorded legs.
    return [point for _, points in voyage for point in points]


def highest_fuel_voyage(options, fuel, field):
    best, best_score = None, None
    feasible = covered = 0
    for option in options:
        points = recorded_points(option)
        edges = (edge_data(a, b) for a, b in zip(points, points[1:]) if a != b)
        run = fuel.evaluate(edges, field)
        if run is None:
            continue
        feasible += 1
        covered += int(complete_forecasts(run))
        # Coverage gates the saving, not the choice of the reference voyage.
        score = (run['fuel_t'], option[-1][0].fixes[-1].time)
        if best_score is None or score > best_score:
            best, best_score = option, score
    if best is None:
        raise RouteUnavailable('None of the eligible recorded paths can be traversed at this cruise speed under the available forecasts.')
    return best, {'method':'highest_estimated_fuel', 'eligible_paths':len(options),
                  'scored_paths':feasible, 'fully_covered_paths':covered}


def optimize_route(origin, destination, marine, speed_knots=12, reference_fuel_tpd=24,
                   safety_buffer_km=1, land=None, planned_at=None, weather=None, forecast_loader=None,
                   forecast_enricher=None, voyage_legs=None, recorded_forecast_loader=None,
                   departure_window_hours=0, waiting_fuel_tpd=None, vessel_profile_id=None,
                   defer_comparison=False, require_direct_track=False):
    """Compare a recorded or estimated passage and bounded time-aware candidates at equal STW.

    Several arrival labels per node explore time-dependent alternatives within
    explicit runtime bounds. No globally optimal voyage is certified.
    """
    forecast_reference = utc_time(planned_at)
    try:
        profile = get_profile(vessel_profile_id, speed_knots)
    except ValueError as exc:
        raise RouteUnavailable(str(exc)) from exc
    started = time.perf_counter()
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
    options = candidate_itineraries(local_legs(cutoff) if voyage_legs is None else voyage_legs,
                                    str(origin.get('id')), str(destination.get('id')), land, (origin, destination))
    if require_direct_track and (len(options) != 1 or len(options[0]) != 1):
        raise RouteUnavailable('Fleet analysis requires one complete recorded port-to-port passage.')
    fragments = []
    if not options and voyage_legs is None and origin.get('id') and destination.get('id'):
        fragments = partial_passage(local_ship_positions(), records('ports'), origin, destination, cutoff, land)
    fuel = PassageFuel(speed_knots, reference_fuel_tpd, forecast_reference, profile)
    snapshot = {'marine':marine, 'weather':weather or [], 'metadata':{}}
    if options and (forecast_loader or recorded_forecast_loader):
        paths = [[[lon, lat] for lat, lon in recorded_points(option)] for option in options]
        if recorded_forecast_loader:
            snapshot = recorded_forecast_loader(paths, land)
        elif len(paths) == 1:
            snapshot = forecast_loader(paths[0], land)
        else:
            # Legacy corridor loaders accept one polyline. Keep all their samples
            # in one shared field so every recorded path sees the same forecast.
            from backend.services.route_forecasts import merge_samples
            statuses = []
            notes = []
            for path in paths:
                loaded = forecast_loader(path, land)
                for kind in ('marine', 'weather'):
                    snapshot[kind] = merge_samples(snapshot[kind] or [], loaded[kind])
                info = loaded.get('metadata', {})
                statuses.append(info.get('corridor_status'))
                if info.get('note'):
                    notes.append(info['note'])
            snapshot['metadata'] = {'corridor_status':'AVAILABLE' if 'AVAILABLE' in statuses else 'UNAVAILABLE',
                                    'note':' '.join(dict.fromkeys(notes))}
    repair = {'attempts': 0, 'maximum_attempts': 2, 'budget_seconds': 20,
              'requested_positions': 0, 'note': None}
    while True:
        metadata = snapshot.get('metadata', {})
        field = RouteEnvironment(snapshot['marine'], snapshot['weather'],
                                 require_wave_parameters=profile is not None,
                                 max_distance_km=100 if metadata.get('corridor_status') == 'AVAILABLE' else 300)
        voyage, selection = highest_fuel_voyage(options, fuel, field) if options else ([], None)
        result, refined = _compare_passages(origin, destination, a, b, land, safety_buffer_km, cutoff, fuel,
            options, voyage, selection, field, snapshot, forecast_loader, forecast_enricher, repair, started, fragments,
            departure_window_hours, waiting_fuel_tpd, defer_comparison)
        if result is not None:
            return result
        # Refinement changed the winning track (and potentially its stops).
        # Rebuild with the shared snapshot and only the remaining repair budget.
        snapshot = refined


def _compare_passages(origin, destination, a, b, land, safety_buffer_km, cutoff, fuel, options,
                      voyage, selection, field, snapshot, forecast_loader, forecast_enricher, repair, started, fragments,
                      departure_window_hours, waiting_fuel_tpd, defer_comparison):
    timings = {}
    speed_knots, reference_fuel_tpd, forecast_reference = fuel.speed_knots, fuel.reference_fuel_tpd, fuel.departure
    marine, weather = snapshot['marine'], snapshot['weather']
    forecast_metadata = snapshot.get('metadata', {})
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
        if not voyage and port.get('id') in PLANNING_APPROACHES:
            lat, lon = PLANNING_APPROACHES[port['id']][0]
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
    fuel_lower_bound_per_nm = 0.0
    remaining_distance = {}
    sea_remaining = {}
    search_limits = []

    terminal_links = defaultdict(list)
    lane_interiors = []
    fixed_sections = set()
    traffic = None
    traffic_edges = {}

    def edge_traffic(left, right):
        key = (left, right) if left < right else (right, left)
        if key not in traffic_edges:
            traffic_edges[key] = traffic.edge(nodes[left], nodes[right])
        return traffic_edges[key]

    def heuristic(node):
        if node not in remaining_distance:
            remaining_distance[node] = haversine(nodes[node], nodes[end]) / 1.852
        return sea_remaining.get(node, remaining_distance[node]) * fuel_lower_bound_per_nm

    def neighbors(node):
        candidates = list(terminal_links.get(node, ()))
        if node[0] >= 0:
            candidates.extend((node[0]+dy, node[1]+dx) for dy, dx in offsets)
        for other in candidates:
            key = node, other
            if other not in nodes or key in rejected or key in fixed_sections:
                continue
            if key not in geometry_cache:
                p, q = nodes[node], nodes[other]
                if land.blocks_cargo_edge(p, q) or (lane_interiors and shipping_lanes.crosses_lane_interior(p, q, lane_interiors)):
                    rejected.update((key, (other, node)))
                    continue
                geometry_cache[key] = edge_data(p, q)
            yield other, geometry_cache[key]

    def estimate(edge, elapsed, model=fuel):
        when = forecast_reference + timedelta(hours=elapsed)
        env = field.at(*edge['midpoint'], planned_at=when)
        return model.estimate(edge['distance_nm'], edge['heading'], env, when)

    def reconstruct(previous, node):
        path = [node]
        while node in previous:
            node = previous[node]
            path.append(node)
        return path[::-1]

    def estimate_baseline(departure, arrival, *, use_traffic=True):
        # Traffic modifies the geometry search only. Fuel uses physical distance.
        distance_component.clear()
        distances, previous = {departure: 0.0}, {}
        queue = [(0.0, departure)]
        while queue:
            distance, node = heapq.heappop(queue)
            if node in distance_component:
                continue
            distance_component.add(node)
            if node == arrival:
                return reconstruct(previous, node)
            for neighbor, edge in neighbors(node):
                factor = edge_traffic(node, neighbor)[0] if traffic is not None and use_traffic else 1.
                proposed = distance + edge['distance_nm'] * factor
                if proposed < distances.get(neighbor, math.inf):
                    distances[neighbor] = proposed
                    previous[neighbor] = node
                    heapq.heappush(queue, (proposed, neighbor))
        raise RouteUnavailable('No land-clear connection was found between these offshore endpoints.')

    def search_fuel(fixed_time, departure_offset, deadline, model):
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
                segment = estimate(edge, departure_offset + (0 if fixed_time else elapsed[node]), model)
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
        edges = (geometry_cache[x, y] for x, y in zip(path, path[1:]))
        run = fuel.evaluate(edges, field, departure_offset)
        if run is not None:
            run['path'] = path
        return run

    sections = []
    track_details = []
    modelled_joins = []
    guidance = []
    guidance_warnings = []
    retained_fragments = []
    refined_sections = None
    connector_reduction_km = 0.
    earlier_connectors = []
    observed_edges = set()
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
        traffic = traffic_density.load_grid()
        if traffic is not None and not traffic.overlaps(minlat, minlon, maxlat, maxlon):
            traffic = None
        # Identify the applicable directional lanes before weighting connectors.
        baseline_path = estimate_baseline(start, end, use_traffic=False)
        sections = [baseline_path]
        matches = shipping_lanes.matching_lanes([nodes[n] for n in baseline_path])
        gates = []
        for scheme, _ in matches:
            interior = scheme.interior()
            lane_interiors.append((interior.bounds, interior))
        def crosses_lane(p, q):
            return shipping_lanes.crosses_lane_interior(p, q, lane_interiors)

        for index, (scheme, forward) in enumerate(matches):
            entry, exit_point = scheme.lane(forward)
            if land.blocks_cargo_edge(entry, exit_point):
                guidance_warnings.append(f'{scheme.name} could not be used with the regional coastline.')
                continue
            gate = []
            for side, point in enumerate((entry, exit_point)):
                grid_points = ((n, p) for n, p in nodes.items() if n[0] >= 0)
                gate.append(connect_water_point(point, land, grid_points, nodes, step, terminal_links,
                                                (-3, 2*index+side), crosses_lane))
            if None in gate:
                guidance_warnings.append(f'The grid could not connect both ends of {scheme.name}.')
                continue
            gates.append((scheme, forward, *gate))
        if matches:
            # Distances for the preliminary path did not enforce the lane interiors.
            geometry_cache.clear()
            sections = []
            previous_gate = start
            for scheme, forward, entry, exit_node in gates:
                if previous_gate != entry:
                    try:
                        connector = estimate_baseline(previous_gate, entry)
                    except RouteUnavailable:
                        guidance_warnings.append(f'No clear connection to the entrance of {scheme.name} was available.')
                        continue
                    sections.append(connector)
                geometry_cache[entry, exit_node] = edge_data(nodes[entry], nodes[exit_node])
                sections.append([entry, exit_node])
                fixed_sections.add((entry, exit_node))
                guidance.append({'name':scheme.name, 'source_url':scheme.source,
                    'direction':scheme.directions[0 if forward else 1],
                    'coordinates':[nodes[entry][::-1], nodes[exit_node][::-1]]})
                previous_gate = exit_node
            if previous_gate != end:
                try:
                    sections.append(estimate_baseline(previous_gate, end))
                except RouteUnavailable:
                    if not guidance:
                        raise
                    # An isolated lane exit is unusable. Try going around the
                    # matched schemes while keeping their interiors excluded.
                    for edge in fixed_sections:
                        geometry_cache.pop(edge, None)
                    fixed_sections.clear()
                    sections = [estimate_baseline(start, end)]
                    guidance_warnings.append('The lane itinerary could not reach the destination. Both routes bypass these lanes.')
                    guidance.clear()
            baseline_path = [sections[0][0], *(n for part in sections for n in part[1:])]
        elif traffic is not None:
            earlier_connectors.append(baseline_path)
            baseline_path = estimate_baseline(start, end)
            sections = [baseline_path]
        section_index = offset = serial = 0
        for fragment in fragments:
            points = fragment['points']
            for idx in range(section_index, len(sections)):
                section = sections[idx]
                if (section[0], section[-1]) in fixed_sections:
                    continue
                begin = offset if idx == section_index else 0
                match = fit_fragment([nodes[n] for n in section[begin:]], points, step,
                    lambda p,q: land.blocks_cargo_edge(p,q) or crosses_lane(p,q))
                if match is None:
                    continue
                i, j = (k+begin for k in match)
                replacement = [section[i]]
                observed = []
                for point in points:
                    if nodes[replacement[-1]] != point:
                        serial += 1
                        node = section[j] if point == nodes[section[j]] else (-5, serial)
                        nodes[node] = point
                        replacement.append(node)
                    observed.append(replacement[-1])
                if replacement[-1] != section[j]:
                    replacement.append(section[j])
                for p,q in zip(replacement, replacement[1:]):
                    geometry_cache[p,q] = edge_data(nodes[p], nodes[q])
                observed_edges.update(zip(observed, observed[1:]))
                sections[idx] = section[:i] + replacement + section[j+1:]
                retained_fragments.append({**{k:v for k,v in fragment.items() if k != 'points'},
                                           'coordinates':[p[::-1] for p in points]})
                section_index, offset = idx, i+len(replacement)-1
                break
        if retained_fragments:
            baseline_path = [sections[0][0], *(n for part in sections for n in part[1:])]
        elif traffic is not None:
            # Keep the traffic-weighted reference and its forecast corridor
            # unchanged. Shortened connectors belong only to the optimizer.
            refined_sections = sections.copy()
            for index, section in enumerate(sections):
                if (section[0], section[-1]) in fixed_sections:
                    continue
                original = [nodes[n] for n in section]
                refined = traffic_density.refine_connector(original, traffic,
                    lambda a,b: land.blocks_cargo_edge(a,b) or crosses_lane(a,b))
                if refined == original:
                    continue
                replacement = [section[0]]
                for point in refined[1:-1]:
                    node = (-7, len(nodes))
                    nodes[node] = point
                    replacement.append(node)
                replacement.append(section[-1])
                for x,y in zip(replacement, replacement[1:]):
                    geometry_cache[x,y] = edge_data(nodes[x], nodes[y])
                connector_reduction_km += (sum(haversine(a,b) for a,b in zip(original,original[1:]))
                                         - sum(haversine(a,b) for a,b in zip(refined,refined[1:])))
                refined_sections[index] = replacement
        source_type, label = 'estimated', 'Baseline route'
    port_access_warnings = []
    endpoints = {}
    for role, port, pin, node in (('origin', origin, a, start), ('destination', destination, b, end)):
        point = nodes[node]
        gap = haversine(pin, point)
        reference = PLANNING_APPROACHES.get(port.get('id')) if not voyage else None
        endpoint_label = reference[1] if reference else 'Recorded ship position' if voyage else 'Modelled harbour-side water point'
        if reference and haversine(reference[0], point) > .001:
            endpoint_label = f'Modelled offshore connection near {reference[1]}'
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
    if voyage:
        source['selection'] = selection
    else:
        source['routing_guidance'] = guidance
        source['recorded_fragments'] = retained_fragments
        source['guidance_warnings'] = guidance_warnings
        connector_nm = supported_nm = 0.
        if traffic is not None:
            for left, right in zip(baseline_path, baseline_path[1:]):
                if (left, right) in fixed_sections or (left,right) in observed_edges:
                    continue
                distance = geometry_cache[left, right]['distance_nm']
                connector_nm += distance
                supported_nm += distance * edge_traffic(left, right)[1]
        source['traffic_density'] = {
            'used': supported_nm > 0, 'source_url':traffic_density.CATALOG,
            'period':'January 2015 to February 2021', 'grid_degrees':traffic.step if traffic else None,
            'connector_distance_nm':round(connector_nm, 2) if traffic else None,
            'connector_with_reports_pct':round(100*supported_nm/connector_nm, 1) if connector_nm else None,
        }
    timings['baseline_geometry_seconds'] = round(time.perf_counter() - started, 3)
    phase = time.perf_counter()
    if forecast_loader is not None and not voyage:
        snapshot = forecast_loader([[nodes[n][1], nodes[n][0]] for n in baseline_path], land)
        marine, weather = snapshot['marine'], snapshot['weather']
        forecast_metadata = snapshot.get('metadata', {})
        # Dense corridor requests support a smaller spatial interpolation radius.
        # Fallback regional-only missions retain and disclose the original limit.
        radius = 100 if forecast_metadata.get('corridor_status') == 'AVAILABLE' else 300
        field = RouteEnvironment(marine, weather, max_distance_km=radius,
                                 require_wave_parameters=fuel.profile is not None)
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
        if fuel.profile:
            raise RouteUnavailable('The model cannot maintain 12 knots along the baseline within the current or engine power limits. Try another departure.')
        raise RouteUnavailable('The baseline route cannot be traversed at the requested speed under the available current forecast.')
    runs = [baseline_run]
    signatures = {tuple(baseline_path)}
    search_path, search_run = baseline_path, baseline_run
    if (marine or weather) and refined_sections and connector_reduction_km > 0:
        candidate = [refined_sections[0][0], *(n for part in refined_sections for n in part[1:])]
        refined_run = evaluate(candidate)
        if refined_run is not None:
            search_path, search_run = candidate, refined_run
            sections = refined_sections
            runs.append(refined_run)
            signatures.add(tuple(candidate))
    # Independent time-aware and departure-snapshot searches provide alternatives.
    # Every candidate, including the conventional baseline, is then evaluated with
    # actual cumulative voyage times and exactly the same physical model.
    phase = time.perf_counter()
    def through_stops(fixed_time, model=fuel):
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
                part = section if (start, end) in fixed_sections else search_fuel(fixed_time, elapsed, deadline, model)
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
    # Preserve a different starting path for local refinement when the
    # period-dependent response pulls the graph search out of the corridor.
    proposal_run = None
    if fuel.profile and (marine or weather):
        proposal = through_stops(False, fuel.proposal_model())
        if proposal and tuple(proposal) not in signatures:
            proposal_run = evaluate(proposal)
            if proposal_run is not None:
                signatures.add(tuple(proposal))
                runs.append(proposal_run)
    start, end = passage_start, passage_end
    remaining_distance.clear()
    timings['single_arrival_search_seconds'] = round(time.perf_counter() - phase, 3)
    phase = time.perf_counter()
    if (marine or weather) and len(sections) == 1:
        additional, search_stats = arrival_candidates(start, end, neighbors, estimate,
            max_hours=max(search_run['duration_hours'] * 1.5, search_run['duration_hours'] + 8), heuristic=heuristic)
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
    def blocked(a, b):
        return land.blocks_cargo_edge(a, b) or shipping_lanes.crosses_lane_interior(a, b, lane_interiors)

    open_water_count = 0
    if marine or weather:
        serial = 0
        for first, last, points in flank_candidates(search_path, sections, fixed_sections, nodes,
                                                   search_run['segments'], blocked):
            part = [search_path[first]]
            for point in points[1:-1]:
                serial += 1
                node = (-4, serial)
                nodes[node] = point
                part.append(node)
            part.append(search_path[last])
            for left, right in zip(part, part[1:]):
                geometry_cache[left, right] = edge_data(nodes[left], nodes[right])
            path = search_path[:first] + part + search_path[last+1:]
            run = evaluate(path)
            if run is not None:
                runs.append(run)
                open_water_count += 1
    # Remove avoidable grid turns without bypassing a stop or a published lane.
    # Use the same final voyage integration and coverage rules as every other path.
    straightened = refined_count = 0
    if marine or weather:
        required = {n for section in sections for n in (section[0], section[-1])}
        known = {tuple(nodes[n] for n in run['path']) for run in runs}
        def add_alternative(points):
            if not points or tuple(points) in known:
                return 0
            known.add(tuple(points))
            path = [passage_start]
            for point in points[1:-1]:
                node = (-6, len(nodes))
                nodes[node] = point
                path.append(node)
            path.append(passage_end)
            for left, right in zip(path, path[1:]):
                geometry_cache[left, right] = edge_data(nodes[left], nodes[right])
            run = evaluate(path)
            if run is not None:
                runs.append(run)
                return 1
            return 0
        alternatives = (r for r in runs[1:] if r is not search_run)
        seeds = [search_run, *sorted(alternatives, key=lambda r: r['ranking_cost_t'])[:2]]
        if proposal_run and all(seed is not proposal_run for seed in seeds):
            seeds.append(proposal_run)
        if search_run is not baseline_run:
            seeds.append(baseline_run)
        for seed in seeds:
            straightened += add_alternative(straighten(seed['path'], required, nodes, blocked))
        # Also retain the initial distance-only geometry when applicable.
        for original_connector_path in earlier_connectors:
            if original_connector_path == baseline_path or retained_fragments:
                continue
            add_alternative([nodes[n] for n in original_connector_path])
            straightened += add_alternative(straighten(original_connector_path, required, nodes, blocked))
        phase = time.perf_counter()
        # All seed paths share the same total detour budget.
        deadline = time.monotonic() + OFFSET_SEARCH_BUDGET_SECONDS
        anchors = {nodes[n] for n in required}
        for seed in sorted(runs, key=lambda r: (not complete_forecasts(r),r['fuel_t']))[:3 if fuel.profile else 2]:
            if time.monotonic() >= deadline:
                break
            if complete_forecasts(seed):
                refined_count += add_alternative(optimize_offsets(
                    [nodes[n] for n in seed['path']], anchors, blocked, fuel, field, complete_forecasts, deadline))
        timings['offset_search_seconds'] = round(time.perf_counter()-phase,3)
        if time.monotonic() >= deadline:
            search_limits.append(f'The detour search reached its {OFFSET_SEARCH_BUDGET_SECONDS}-second limit.')
    # A candidate can leave the initially sampled baseline corridor. Obtain
    # forecasts at its actual uncovered positions before accepting its savings.
    # Accumulate the data and re-evaluate ALL paths with one shared field; never
    # compare a newly covered candidate with an older baseline estimate.
    phase = time.perf_counter()
    attempted_positions = set()
    repair_deadline = time.monotonic() + repair['budget_seconds'] - repair.get('seconds_used', 0)
    if forecast_enricher is not None:
        for _ in range(repair['attempts'], repair['maximum_attempts']):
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
            field = RouteEnvironment(marine, weather, max_distance_km=field.max_distance_km,
                                     require_wave_parameters=fuel.profile is not None)
            if voyage:
                winner, selection = highest_fuel_voyage(options, fuel, field)
                if winner is not voyage:
                    repair['seconds_used'] = repair['budget_seconds'] - max(0, repair_deadline - time.monotonic())
                    return None, {**expanded, 'metadata':forecast_metadata}
                source['selection'] = selection
            reevaluated = [evaluate(run['path']) for run in runs]
            if reevaluated[0] is None:
                if fuel.profile:
                    raise RouteUnavailable('The updated forecasts put the baseline outside current or engine power limits at 12 knots. Try another departure.')
                raise RouteUnavailable('The baseline route cannot be traversed at the requested speed under the additional current forecasts.')
            runs = [run for run in reevaluated if run is not None]
            baseline_run = runs[0]
    repair['remaining_incomplete_candidates'] = sum(not complete_forecasts(run) for run in runs[1:])
    timings['forecast_gap_repair_seconds'] = round(time.perf_counter() - phase, 3)
    # Drop the large graph caches when returning a deferred search. Only
    # actual path coordinates, the forecast field and run summaries are needed.
    graph = {'water_nodes': len(nodes), 'evaluated_nodes': len(visited | distance_component),
                      'evaluated_edges': len(geometry_cache), 'land_rejected_edges': len(rejected), 'grid_degrees': step}
    search_seconds = time.perf_counter() - started

    def finish(other_paths=()):
        scoring_started = time.perf_counter()
        replayed = 0
        if other_paths:
            own = {tuple(nodes[n] for n in r['path']) for r in runs}
            for points in other_paths:
                if points in own:
                    continue
                # Every path here has already passed the same coastline, lane
                # and stop checks in this request. Replay its voyage from zero.
                replayed += 1
                trial = fuel.evaluate((edge_data(u,v) for u,v in zip(points,points[1:])), field)
                if trial is None or not complete_forecasts(trial):
                    continue
                path = [start]
                for point in points[1:-1]:
                    node = (-7, len(nodes))
                    nodes[node] = point
                    path.append(node)
                trial['path'] = [*path, end]
                runs.append(trial)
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
                    'voyage_conditions': [{k: s.get(k) for k in ('forecast_at', 'distance_nm', 'duration_hours', 'current_knots', 'current_speed_ms', 'wave_height', 'wave_period', 'wind_speed_ms', 'fuel_t', 'forecast_status', 'wind_forecast_status', 'position', 'end_position', *ENVIRONMENT_FLAGS,
                        *(('relative_wave_deg','wave_added_force_n','wave_added_power_kw','wave_fuel_t','engine_power_kw') if fuel.profile else ()))} for s in segments]}

        baseline, optimized = summarize(baseline_run), summarize(optimized_run)
        profile = fuel.profile
        wind = WIND_MODEL_ASSUMPTIONS
        if profile:
            wind = {**wind, 'frontal_area_m2': profile.frontal_area_m2,
                    'specific_fuel_consumption_g_kwh': profile.specific_fuel_g_kwh}
            for summary, run in ((baseline, baseline_run), (optimized, optimized_run)):
                days = run['duration_hours'] / 24
                fixed = profile.fixed_tpd * days
                variable = run['fuel_t'] - fixed
                summary['fixed_fuel_t'] = round(fixed, 4)
                summary['variable_fuel_t'] = round(variable, 4)
                summary['wave_fuel_t'] = summary['environment_effects']['wave_effect_t']
                summary['peak_engine_kw'] = round(max(s['engine_power_kw'] for s in run['segments']), 1)
                summary['peak_engine_pct'] = round(100*summary['peak_engine_kw']/profile.engine_mcr_kw, 2)
                if profile.fixed_range_tpd:
                    # Sensitivity for this same track, varying auxiliary fuel only.
                    summary['aux_sensitivity_t'] = [round(variable + rate * days, 4)
                                                    for rate in profile.fixed_range_tpd]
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
        if profile:
            evidence_notes[0] = (f'The {profile.ship_type.lower()} profile uses a published reference of about {profile.reference_tpd:g} t/day '
                                 f'at {speed_knots:g} kn. Fuel savings are modelled. No onboard measurements validate this passage.')
            evidence_notes.extend([profile.rate_note, profile.scope_note,
                                   'Wave resistance uses a fixed-speed adaptation of Lang & Mao (2021). Nonzero waves require height, period and direction. The 12 kn power check uses estimated engine demand and published rated power.',
                                   profile.geometry_note,
                                   'Full-load wind area is estimated by ship class. The reference rate approximates calm water. '
                                   'Good-weather rates may already include some sea resistance. Draft clearance is unverified.'])
        if voyage:
            baseline_note = (f"{label}. The baseline has the highest estimated fuel use among {selection['scored_paths']} feasible recorded paths "
                             f"in the selected tier. Both passages visit the same stops in order. "
                             "The saving is relative to this high-fuel baseline. Fuel and time at berth are excluded.")
            if selection['fully_covered_paths'] < selection['scored_paths']:
                baseline_note += (f" Complete forecasts were available for {selection['fully_covered_paths']} of "
                                  f"{selection['scored_paths']} scored AIS paths.")
        elif guidance:
            names = ', '.join(g['name'] + ' (' + g['direction'] + ')' for g in guidance)
            baseline_note = f'No qualifying AIS itinerary was found. Both passages follow the published lane segments at {names}. The baseline connects them with estimated open-water paths.'
        else:
            baseline_note = 'No qualifying AIS itinerary was found. The baseline connects the two approaches by estimated sea distance.'
        if not voyage and source['traffic_density']['used']:
            baseline_note = ('No complete AIS itinerary was available. The estimated baseline favours waters frequented by '
                             'commercial ships in the World Bank / IMF historical traffic map (2015–2021). '
                             'The map counts position reports and cannot identify an individual port-to-port voyage.')
            if guidance:
                baseline_note += ' Both routes follow the published lane segments at ' + names + '.'
        if modelled_joins:
            baseline_note += ' Short connections between recorded endpoints at intermediate ports are estimated on both passages.'
        if retained_fragments:
            baseline_note += f' The baseline retains {len(retained_fragments)} observed track sections from a ship with recorded calls at both ports. The intervening gaps are estimated.'
        evidence_notes.append(baseline_note)
        if forecast_metadata.get('model_summary'):
            evidence_notes.append('The corridor combines valid model forecasts, with regional Best Match data where available. Model disagreement does not measure forecast error.')
        evidence_notes.extend(guidance_warnings)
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
        # Save the comparison before checking optional schedule changes. Timing
        # gains are kept out of the same-departure result and mission totals.
        window = None
        if departure_window_hours:
            phase = time.perf_counter()
            shortlist = sorted(range(1, len(runs)), key=lambda i: (
                not complete_forecasts(runs[i]), runs[i]['ranking_cost_t']))[:3]
            indices = [0, *shortlist]
            paths = [[nodes[n][::-1] for n in runs[i]['path']] for i in indices]
            window = departure_options(paths, fuel, field, complete_forecasts, departure_window_hours, waiting_fuel_tpd)
            window['candidate_indices'] = indices
            for option in window['options']:
                option['candidate_index'] = indices[option['candidate_index']]
            timings['departure_window_seconds'] = round(time.perf_counter()-phase, 3)
        return {'baseline': baseline, 'optimized': optimized, 'savings': savings,
                'fuel_goal': port_blair_goal(origin, destination), 'departure_window': window,
                'passage_restrictions': {'palk_through_passage_excluded': True,
                                         'palk_region_in_graph': near_crossing,
                                         'sources': [palk_passage.PORT_SOURCE, palk_passage.SHIPPING_SOURCE]},
                'fuel_model': {'reference_burn_tpd': reference_fuel_tpd, 'reference_speed_knots': speed_knots,
                               'vessel_calibrated': False, 'wind': wind,
                               'vessel_profile': profile.describe() if profile else None},
                'forecast_reference_time': iso(forecast_reference), 'origin': origin, 'destination': destination,
                'candidates': [{'coordinates': [[nodes[n][1], nodes[n][0]] for n in r['path']],
                                'objective': label if r is baseline_run else 'time-aware estimated fuel',
                                'has_complete_forecasts': complete_forecasts(r),
                                'fuel_t': round(r['fuel_t'], 3)} for r in runs],
                'optimization': {'method': 'Bounded multi-arrival search plus single-arrival and departure-snapshot alternatives; all candidates evaluated along actual voyage times.',
                                 'candidates_evaluated': len(runs), 'same_speed': True,
                                 'open_water_variants_evaluated':open_water_count,
                                 'straightened_variants_evaluated': straightened,
                                 'connector_shortcut_km': round(connector_reduction_km,3) if search_run is not baseline_run else 0.,
                                 'offset_search_budget_seconds': OFFSET_SEARCH_BUDGET_SECONDS,
                                 'offset_variants_evaluated': refined_count,
                                 'additional_wave_geometry_evaluated': proposal_run is not None,
                                 'other_vessel_paths_replayed': replayed,
                                 'search': search_stats,
                                 'single_arrival_limits': search_limits,
                                 'forecast_gap_repair': repair,
                                 'positive_savings_require_complete_forecasts': True,
                                 'timings': {**timings, 'total_seconds': round(search_seconds + time.perf_counter() - scoring_started, 3)},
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
                'graph': graph,
                'port_access': {'origin_offshore_distance_km': round(haversine(a, nodes[start]), 2),
                                'destination_offshore_distance_km': round(haversine(b, nodes[end]), 2),
                                'version': 1, 'method': port_access_method, **endpoints,
                                'harbour_approaches_included': False, 'warnings': port_access_warnings},
                'explanation': f"At the same {speed_knots:g} kt cruise speed and departure time, the optimal route estimates {savings['fuel_pct']:.2f}% ({savings['fuel_t']:.3f} t) less fuel than the baseline route. Both passages use current, wave and wind forecasts at expected segment entry times. Arrival changes by {savings['eta_minutes']:+.1f} minutes. {evidence_notes[0]}",
                'assumptions': ['Fuel-efficiency decision support; not a certified navigational route.',
                    baseline_note,
                    f'Both routes use the same reference burn of {reference_fuel_tpd:g} t/day at {speed_knots:g} kt through water.',
                    f'Comparison endpoints use the {port_access_method} method; unresolved harbour approaches are excluded. Generalized land buffer is approximately {safety_buffer_km:g} km. Bathymetry, charted hazards, traffic rules and legal restrictions are not validated.',
                    f'Current vectors, waves and wind are spatially interpolated from nearby valid model forecasts within {field.max_distance_km:g} km, at cumulative voyage times. Final evaluation splits segments at hourly selection and expiry boundaries; conditions are constant within each evaluated subsegment.',
                    'Expired forecasts and missing fields are never substituted with stale conditions. Missing effects are not applied to reported fuel. A disclosed uncertainty allowance discourages poorly covered candidates during search; it is not consumed fuel.',
                    ('Wave and wind resistance are estimates. CO2 uses the fuel-specific mass factors in the selected profile.'
                     if profile else 'Wave resistance and generic windage are illustrative physical approximations, not a vessel-calibrated performance model. CO2 uses the default HFO conversion factor 3.114 t/t.'),
                    'Search uses bounded arrival labels and a finite regional grid. The selected route is the best assessed eligible candidate under the disclosed ranking, not a proven global optimum. Zero saving is valid.',
                    *evidence_notes]}

    if defer_comparison:
        # Never borrow across different AIS itineraries, protected segments,
        # departures, endpoints or forecast snapshots.
        constraints = (forecast_reference, speed_knots, safety_buffer_km,
                       forecast_metadata.get('snapshot_id'),
                       tuple(nodes[n] for n in baseline_run['path']),
                       tuple((nodes[part[0]], nodes[part[-1]],
                              (part[0],part[-1]) in fixed_sections) for part in sections))
        paths = [tuple(nodes[n] for n in run['path']) for run in runs if complete_forecasts(run)]
        return VesselSearch(constraints, paths, finish), None
    return finish(), None
