"""Connect passage endpoints on the harbour side of the modelled coastline."""
import heapq
import math
from functools import lru_cache

from shapely.geometry import Point, box
from shapely.ops import nearest_points

from backend.services.geospatial import bearing, haversine, project
from backend.services.palk_passage import crosses_shoals


# Published offshore references where a coarse shoreline cannot resolve the inner port.
APPROACHES = {
    'port-blair-1730088743': ((11.676, 92.7765), 'N8 outer anchorage, east of Ross Island',
        'https://indiacode.ecourtsindia.com/doc/e2567666-2785-44d2-90d3-45eea2a0317c.pdf'),
    'kolkata': ((21 + 4/60, 88 + 11/60 + 12.5/3600), 'Sandheads, Eastern Channel Light Vessel',
        'https://smportkolkata.shipping.gov.in/smpk/wp-content/uploads/2026/04/KOLKATA-June-2026-2.pdf'),
    'nga-742': ((13 + 12.2/60, 80 + 23.1/60), 'Kamarajar major port waiting area',
        'https://msi.nga.mil/api/publications/download?key=16694491%2FSFH00000%2FPub173bk.pdf#page=182'),
    'nga-3291': ((22 + 36.82/60, 70 + 4.23/60), 'Bedi outer anchorage, position 1',
        'https://myseatime.app/ports/inbed'),
    'nga-3585': ((22 + 48.2/60, 70 + 10.6/60), 'Navlakhi outer anchorage near Tuna buoy',
        'https://gmbports.org/navlakhi-port'),
}

PLANNING_APPROACHES = {**APPROACHES,
    'mangaluru': ((12 + 55/60 + 6.2/3600, 74 + 46/60 + 17.6/3600), 'Fairway reference in the New Mangalore port rules',
        'https://newmangaloreport.gov.in/sites/default/files/2022-08/6_0.pdf#page=3')}

# Kerala Maritime Board lists the Valiyathura pier as inactive, with no cargo anchorage.
# https://kmb.kerala.gov.in/en/ports/valiyathura-port
INACTIVE_PORTS = {'nga-306': 'The Trivandrum catalogue entry is the inactive Valiyathura pier. The Kerala Maritime Board lists no cargo anchorage here.'}

class PortAccessError(ValueError):
    pass


def port_position(port):
    return float(port['latitude']), float(port['longitude'])


@lru_cache(maxsize=1024)
def shoreline_anchor(point, land):
    """A water pin is authoritative. Allow only a small unambiguous onshore offset."""
    lat, lon = point
    pin = Point(lon, lat)
    if not land.raw_land.intersects(pin):
        return point
    # Clip before finding the nearest point, keeping artificial box edges far away.
    local = land.coastline.intersection(box(lon-.08, lat-.08, lon+.08, lat+.08))
    if local.is_empty:
        return None
    shore = nearest_points(pin, local.boundary)[1]
    shore_point = shore.y, shore.x
    offset = haversine(point, shore_point)
    if offset > 3:
        return None
    heading = bearing(point, shore_point)
    if offset > .01:
        # Two similarly near shores on opposite sides make an inland pin ambiguous.
        for angle in range(105, 256, 15):
            test = project(lat, lon, offset * 1.3 + .15, heading + angle)
            if not land.raw_land.intersects(Point(test[1], test[0])):
                return None
    directions = (heading,) if offset > .001 else range(0, 360, 15)
    for direction in directions:
        water = project(*shore_point, .005, direction)
        if not land.raw_land.intersects(Point(water[1], water[0])):
            return water
    return None


def harbour_water(start, land, max_km):
    """Visit nearby water in walking-distance order, never stepping through raw land."""
    spacing = .35  # km; finer than the regional routing grid around narrow harbour mouths
    lat_step = spacing / 111.2
    lon_step = lat_step / math.cos(math.radians(start[0]))
    frontier, best = [(0., 0, 0)], {(0, 0): 0.}
    while frontier:
        walked, y, x = heapq.heappop(frontier)
        if walked != best[(y, x)]:
            continue
        point = start[0] + y * lat_step, start[1] + x * lon_step
        yield point, walked
        for dy, dx in ((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(-1,1),(1,-1),(1,1)):
            cell = y + dy, x + dx
            distance = walked + spacing * math.hypot(dy, dx)
            if distance > max_km or distance >= best.get(cell, math.inf):
                continue
            nxt = start[0] + cell[0]*lat_step, start[1] + cell[1]*lon_step
            if not land.crosses_shore(point, nxt) and not crosses_shoals(point, nxt):
                best[cell] = distance
                heapq.heappush(frontier, (distance, *cell))


def connect_water_point(point, land, nearby, nodes, step, terminal_links, key, edge_blocked=None):
    if land.is_land(*point):
        return None
    close = sorted((haversine(point, p), node) for node, p in nearby
                   if abs(point[0]-p[0]) <= 2.5*step and abs(point[1]-p[1]) <= 2.5*step)
    if close and close[0][0] < 1e-6:
        return close[0][1]
    links = [node for _, node in close if not land.blocks_cargo_edge(point, nodes[node]) and
             not (edge_blocked and edge_blocked(point, nodes[node]))]
    if links:
        nodes[key] = point
        for node in links[:12]:
            terminal_links[key].append(node)
            terminal_links[node].append(key)
        return key
    return None


def grid_endpoint(port, land, nodes, step, terminal_links, key):
    if port.get('id') in INACTIVE_PORTS:
        raise PortAccessError(INACTIVE_PORTS[port['id']])
    pin = port_position(port)
    reference = PLANNING_APPROACHES.get(port.get('id'))
    start = reference[0] if reference else shoreline_anchor(pin, land)
    name = port.get('name') or port.get('id') or 'Port'
    if start is None:
        raise PortAccessError(f'The coastline cannot identify which waterway serves {name}. A documented harbour approach is needed.')
    nearby = [(node, p) for node, p in nodes.items() if node[0] >= 0 and
              abs(start[0]-p[0]) <= 3*step + .1 and abs(start[1]-p[1]) <= 3*step + .1]
    # Keep established outer anchorages exact. From a coastal fairway or
    # ordinary port pin, a larger buffer can require a nearby offshore endpoint.
    # Only follow connected water, and keep the excluded approach bounded.
    if reference and port.get('id') in APPROACHES:
        candidates = [(start, 0)]
    elif land.raw_land.intersects(Point(start[1], start[0])):
        raise PortAccessError(f'The regional coastline cannot resolve the water approach for {name}.')
    else:
        candidates = harbour_water(start, land, 8)
    for point, _ in candidates:
        node = connect_water_point(point, land, nearby, nodes, step, terminal_links, key)
        if node is not None:
            return node
    raise PortAccessError(f'The coastline grid cannot connect {name} to open water on its harbour side.')


def recorded_endpoint(port, point, land):
    """A close AIS fix across an island or peninsula does not establish a port call."""
    pin = port_position(port)
    if port.get('id') in INACTIVE_PORTS or haversine(pin, point) > 12.01:
        return False
    ref = APPROACHES.get(port.get('id'))
    start = shoreline_anchor(pin, land)
    anchors = [anchor for anchor in (start, ref[0] if ref else None) if anchor is not None]
    for anchor in anchors:
        gap = haversine(anchor, point)
        if gap > 12.01:
            continue
        if gap < 1e-6 or (not land.crosses_shore(anchor, point) and not crosses_shoals(anchor, point)):
            return True
        # Keep port association local: a long detour around a peninsula is
        # insufficient evidence that a nearby stopped ship called at this port.
        limit = min(12., gap + 2.)
        for water, walked in harbour_water(anchor, land, limit):
            remaining = haversine(water, point)
            if walked + remaining <= limit and not land.crosses_shore(water, point) and not crosses_shoals(water, point):
                return True
    return False
