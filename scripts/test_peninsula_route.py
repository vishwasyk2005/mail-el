import sys
sys.path.insert(0, '.')
from backend.services.data_catalog import records
from backend.services.geospatial import get_land_mask, haversine, bearing
from backend.models.fuel_model import segment_estimate
from backend.services.forecast_environment import select_forecast, utc_time, iso
import math, heapq
from collections import defaultdict

land = get_land_mask(0.5)
ports = records('ports')
marine = records('marine')
mangaluru = next(p for p in ports if p['id'] == 'mangaluru')
chennai = next(p for p in ports if p['id'] == 'chennai')

a = (float(mangaluru['latitude']), float(mangaluru['longitude']))
b = (float(chennai['latitude']), float(chennai['longitude']))

# Check if route crosses the peninsula (one on west, one on east)
is_cross_peninsula = (a[1] < 78.5 and b[1] > 78.5 and (a[0] > 8.5 or b[0] > 8.5)) or (b[1] < 78.5 and a[1] > 78.5 and (a[0] > 8.5 or b[0] > 8.5))
print("Is cross peninsula:", is_cross_peninsula)

pad = 1.7
minlat = min(a[0], b[0]) - pad
maxlat = max(a[0], b[0]) + pad
minlon = min(a[1], b[1]) - pad
maxlon = max(a[1], b[1]) + pad

if is_cross_peninsula:
    minlat = min(minlat, 5.0) # reach south of Sri Lanka
    minlon = min(minlon, 74.0)
    maxlon = max(maxlon, 82.5)

step = max(.10, (maxlat - minlat) / 120, (maxlon - minlon) / 120)
rows, cols = math.ceil((maxlat - minlat) / step), math.ceil((maxlon - minlon) / step)
print(f"Grid: rows={rows}, cols={cols}, step={step:.3f}")

nodes = {}
for y in range(rows + 1):
    for x in range(cols + 1):
        p = (minlat + y * step, minlon + x * step)
        if not land.is_land(*p):
            nodes[(y, x)] = p
print(f"Water nodes: {len(nodes)}")

start = min(nodes, key=lambda n: haversine(a, nodes[n]))
end = min(nodes, key=lambda n: haversine(b, nodes[n]))
print(f"Start dist to a: {haversine(a, nodes[start]):.1f} km")
print(f"End dist to b: {haversine(b, nodes[end]):.1f} km")

offsets = [(dy, dx) for dy in range(-2, 3) for dx in range(-2, 3) if (dy or dx) and math.gcd(abs(dy), abs(dx)) == 1]
edge_cache = {}; rejected = set()

def neighbors(node):
    for dy, dx in offsets:
        other = (node[0] + dy, node[1] + dx)
        if other not in nodes or (node, other) in rejected:
            continue
        key = (node, other)
        if key not in edge_cache:
            p, q = nodes[node], nodes[other]
            if land.intersects(p, q):
                rejected.add(key); rejected.add((other, node)); continue
            dist = haversine(p, q) / 1.852
            edge_cache[key] = {'distance_nm': dist, 'fuel_t': dist * 0.1}
        yield other, edge_cache[key]

# Dijkstra
costs = {start: 0}; previous = {}; queue = [(0, start)]; closed = set()
found = False
while queue:
    val, node = heapq.heappop(queue)
    if node in closed: continue
    closed.add(node)
    if node == end:
        found = True; break
    for nxt, est in neighbors(node):
        prop = val + est['distance_nm']
        if prop < costs.get(nxt, float('inf')):
            costs[nxt] = prop; previous[nxt] = node; heapq.heappush(queue, (prop, nxt))

if found:
    path = [end]
    while path[-1] != start:
        path.append(previous[path[-1]])
    path = path[::-1]
    print(f"Path found! Length: {len(path)} nodes, total distance: {costs[end]:.1f} nm")
    coords = [[nodes[n][1], nodes[n][0]] for n in path]
    print("Min lat in path:", min(p[1] for p in coords))
    print("Max lat in path:", max(p[1] for p in coords))
else:
    print("No path found!")
