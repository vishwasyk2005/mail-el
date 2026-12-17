"""Reproduce equipment scenarios for the existing port-call reports.

Run as python -m scripts.replay_fleet_wind [--fetch-missing]. Does not write
the operational weather, AIS, port-call reports or original voyage totals.
"""
import argparse
import json
import math

import httpx

from backend.services import fleet_calls as calls, fleet_wind as wind
from backend.services.geospatial import get_land_mask
from scripts.refresh_route_forecasts import write_atomic


class Offline:
    def get(self, *args, **kwargs):
        raise FileNotFoundError('Weather not in local cache')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch-missing', action='store_true')
    args = parser.parse_args()
    now, land = calls.utc_time(), get_land_mask(1)
    service = calls.PortPairs()
    saved = calls.read_report(service.seed).get('voyages', [])
    current = service.report()['voyages']
    target = service.seed.with_name('wind_replay.json')
    local = calls.PastWeather(Offline(), service.folder/'weather', now)
    results = {}
    with httpx.Client(timeout=30) as client:
        restore = calls.PastWeather(client if args.fetch_missing else Offline(),
                                    service.folder/'wind_archive', now)
        for row in saved + current:
            if row['status'] != 'included':
                continue
            old = results.get(row['id'])
            if old and old['fingerprint'] == wind.fingerprint(row):
                continue
            departure = calls.utc_time(row['departure'])
            try:
                try:
                    data = local.load(row['baseline_path'], land, departure)
                except FileNotFoundError:
                    path = restore.folder / (wind.fingerprint(row)+'.json')
                    if path.is_file():
                        data = json.loads(path.read_bytes())
                    else:
                        data = restore.load(row['baseline_path'], land, departure)
                        # Same-day responses normally remain memory-only.
                        # Keep the time-truncated replay for repeatable audits.
                        write_atomic(path, data)
            except (FileNotFoundError, httpx.HTTPError):
                print('No local weather for', row['id'])
                continue
            scenario = wind.replay(row, data)
            if scenario:
                results[row['id']] = scenario
            else:
                print('Replay did not match', row['id'])
    eligible = [r for r in current if r['status']=='included']
    if not results:
        raise SystemExit('No verified replays. Previous results retained.')
    if target.exists():
        prior = json.loads(target.read_bytes())
        if prior.get('version') == wind.VERSION:
            for row in saved+current:
                old = prior['results'].get(row['id'])
                if old and old['fingerprint']==wind.fingerprint(row):
                    results.setdefault(row['id'],old)
    write_atomic(target, dict(version=wind.VERSION,results=results))
    for name, trips in [('Current',eligible), ('Seed', [r for r in saved if r['status']=='included'])]:
        good = [results[r['id']] for r in trips if r['id'] in results and
                results[r['id']]['fingerprint']==wind.fingerprint(r)]
        print(name, 'matched',len(good),'of',len(trips),'restored',sum(r['restored'] for r in good))
        if not good:
            continue
        base = math.fsum(r['baseline']['unassisted'] for r in good)
        for case in ['unassisted',*wind.CASES]:
            fitted = math.fsum(r['baseline'][case] for r in good)
            green = math.fsum(r['optimal'][case] for r in good)
            print(case, 'baseline/green',round(fitted,4),round(green,4),
                  'combined %',round(100*(base-green)/base,4),'same hardware %',round(100*(fitted-green)/fitted,4))


if __name__ == '__main__':
    main()
