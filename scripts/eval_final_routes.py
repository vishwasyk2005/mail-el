import sys
sys.path.insert(0, '.')
from backend.services.data_catalog import records
from backend.services.route_optimizer import optimize_route

ports = records('ports')
marine = records('marine')
kochi = next(p for p in ports if p['id'] == 'kochi')
mangaluru = next(p for p in ports if p['id'] == 'mangaluru')
chennai = next(p for p in ports if p['id'] == 'chennai')

for p1, p2 in [(mangaluru, kochi), (kochi, mangaluru), (mangaluru, chennai)]:
    res = optimize_route(p1, p2, marine)
    sav = res['savings']
    print(f"{p1['name']} -> {p2['name']}:")
    print(f"  Distance:   {res['baseline']['distance_nm']} nm (points: {len(res['optimized']['coordinates'])})")
    print(f"  Fuel saved: {sav['fuel_t']} t ({sav['fuel_pct']}%)")
    print(f"  Current:    {res['optimized']['mean_current_knots']} kn")
    print(f"  Wave:       {res['optimized']['mean_wave_height']} m")
