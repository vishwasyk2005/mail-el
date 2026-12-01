"""Refresh marine forecast data from Open-Meteo (free, no API key needed)."""
import json, time, sys
from datetime import datetime, timezone
from pathlib import Path
import urllib.request, urllib.parse

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / 'data' / 'processed'

# Grid points covering Indian Ocean / Indian coast region
# Lat: 7-24, Lon: 64-91 (covers Arabian Sea + Bay of Bengal)
LATS = [7.0, 9.0, 11.0, 13.0, 15.0, 17.0, 19.0, 21.0, 23.0]
LONS = [64.0, 66.0, 68.0, 70.0, 72.0, 74.0, 76.0, 78.0, 80.0, 82.0, 84.0, 86.0, 88.0, 90.0]

VARIABLES = "wave_height,wave_direction,wave_period,ocean_current_velocity,ocean_current_direction,sea_surface_temperature,swell_wave_height,wind_wave_height"

def fetch(lat, lon):
    params = {
        "latitude": lat, "longitude": lon,
        "hourly": VARIABLES,
        "forecast_days": 3,
        "cell_selection": "sea",
        "timezone": "UTC"
    }
    url = "https://marine-api.open-meteo.com/v1/marine?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            data = json.loads(r.read())
        data["downloaded_at"] = datetime.now(timezone.utc).isoformat()
        data["source"] = "Open-Meteo Marine API"
        data["provenance"] = "MODEL FORECAST"
        return data
    except Exception as e:
        print(f"  SKIP ({lat},{lon}): {e}")
        return None

def main():
    samples = []
    total = len(LATS) * len(LONS)
    done = 0
    print(f"Fetching {total} marine grid points...")
    for lat in LATS:
        for lon in LONS:
            done += 1
            print(f"  [{done}/{total}] lat={lat} lon={lon}", end=" ", flush=True)
            result = fetch(lat, lon)
            if result:
                samples.append(result)
                print("OK")
            time.sleep(0.15)  # be polite to the free API

    if not samples:
        print("ERROR: No data fetched!")
        sys.exit(1)

    out = PROCESSED / "marine.json"
    out.write_text(json.dumps(samples, ensure_ascii=False, separators=(',', ':')))
    print(f"\nSaved {len(samples)} marine samples to {out}")

    # Verify a sample
    s = samples[0]
    times = s.get("hourly", {}).get("time", [])
    print(f"Time coverage: {times[0] if times else 'N/A'} to {times[-1] if times else 'N/A'}")
    print("Done!")

if __name__ == "__main__":
    main()
