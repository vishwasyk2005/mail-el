import sys; sys.path.insert(0, '.')
from backend.services.data_catalog import records
from backend.services.forecast_environment import select_forecast
from backend.services.geospatial import haversine

marine = records('marine')
print(f'Marine samples: {len(marine)}')

# Midpoint of Kochi->Mangaluru route approx lat=11.4, lon=75.5
lat, lon = 11.4, 75.5
item = min(marine, key=lambda m: haversine((lat, lon), (m['latitude'], m['longitude'])))
print(f"Nearest sample: lat={item['latitude']} lon={item['longitude']}")

result = select_forecast(item)
print(f"current_speed_ms  : {result['current_speed_ms']}")
print(f"current_direction : {result['current_direction']}")
print(f"wave_height       : {result['wave_height']}")
print(f"current_available : {result['current_available']}")
print(f"forecast_status   : {result['forecast_status']}")

hourly = item.get('hourly', {})
units  = item.get('hourly_units', {})
times  = hourly.get('time', [])
print(f"Time[0]={times[0] if times else None}")
print(f"Time[-1]={times[-1] if times else None}")
print(f"Velocity unit: {repr(units.get('ocean_current_velocity'))}")
print(f"Direction unit: {repr(units.get('ocean_current_direction'))}")
vels = hourly.get('ocean_current_velocity', [])
dirs = hourly.get('ocean_current_direction', [])
print(f"Velocity[10]: {vels[10] if len(vels) > 10 else None}")
print(f"Direction[10]: {dirs[10] if len(dirs) > 10 else None}")
print(f"All None in direction? {all(d is None for d in dirs[:20])}")
print(f"First 5 directions: {dirs[:5]}")
print(f"First 5 velocities: {vels[:5]}")
