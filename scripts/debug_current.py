import sys; sys.path.insert(0, '.')
from backend.models.fuel_model import current_projection

# Kochi->Mangaluru heading ~330deg NNW
# November: NE monsoon drives currents SE (dir=135)
heading = 330
cs = 0.083  # m/s
cd = 135    # degrees (SE)
assist = current_projection(cs, cd, heading)
print(f"Current assistance (kn): {assist:.4f}")
print(f"Direction: {'tailwind' if assist > 0 else 'headwind'} current")

# Verify: the mean_current_knots in route_optimizer uses weighted average
# mean_current_knots = sum(current_knots * distance_nm) / total_distance
# current_knots CAN be negative (head current) - let's check if anything clamps it
import inspect
from backend.services.route_optimizer import optimize_route
src = inspect.getsource(optimize_route)
for i, line in enumerate(src.split('\n')):
    if 'current' in line.lower() and ('max' in line or 'min' in line or 'clamp' in line):
        print(f"Line {i}: {line.strip()}")
