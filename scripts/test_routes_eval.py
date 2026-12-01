import sys
sys.path.insert(0, '.')
from backend.services.data_catalog import records
from backend.services.route_optimizer import optimize_route

ports = records('ports')
kochi = next(p for p in ports if p['id'] == 'kochi')
mangaluru = next(p for p in ports if p['id'] == 'mangaluru')
chennai = next(p for p in ports if p['id'] == 'chennai')
mumbai = next(p for p in ports if p['id'] == 'mumbai')
marine = records('marine')

for orig, dest in [(kochi, mangaluru), (mangaluru, chennai), (mumbai, kochi)]:
    try:
        res = optimize_route(orig, dest, marine)
        b_dist = res['baseline']['distance_nm']
        wave = res['optimized']['mean_wave_height']
        fuel = res['savings']['fuel_t']
        print(f"{orig['name']} -> {dest['name']}: SUCCESS | {b_dist} nm | wave {wave} m | fuel {fuel} t")
    except Exception as e:
        print(f"{orig['name']} -> {dest['name']}: FAILED - {e}")

test_pairs = [
    ('kolkata', 'chennai'),
    ('kandla', 'mumbai'),
    ('visakhapatnam', 'chennai'),
    ('mormugao', 'kochi')
]

for p1_id, p2_id in test_pairs:
    p1 = next((p for p in ports if p['id'] == p1_id), None)
    p2 = next((p for p in ports if p['id'] == p2_id), None)
    if p1 and p2:
        try:
            res = optimize_route(p1, p2, marine)
            print(f"{p1['name']} -> {p2['name']}: SUCCESS | {res['baseline']['distance_nm']} nm")
        except Exception as e:
            print(f"{p1['name']} -> {p2['name']}: FAILED - {e}")
