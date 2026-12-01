import sys
sys.path.insert(0, '.')
from backend.services.data_catalog import records
from backend.services.route_optimizer import optimize_route

ports = records('ports')
marine = records('marine')

for orig_id, dest_id in [('mumbai', 'kochi'), ('kochi', 'mangaluru'), ('mangaluru', 'chennai')]:
    p1 = next(p for p in ports if p['id'] == orig_id)
    p2 = next(p for p in ports if p['id'] == dest_id)
    res = optimize_route(p1, p2, marine)
    sav = res['savings']
    print(f"=== {p1['name']} -> {p2['name']} ===")
    print(f"Baseline distance:  {res['baseline']['distance_nm']} nm")
    print(f"Optimized distance: {res['optimized']['distance_nm']} nm")
    print(f"Fuel saved:         {sav['fuel_t']} t ({sav['fuel_pct']}%)")
    print(f"CO2 saved:          {sav['co2_t']} t")
