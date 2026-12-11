"""Fetch a vessel's observed positions for the Green Route baseline archive."""
import argparse
import csv
import os
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

from backend.config import DATA
from backend.services.forecast_environment import iso, utc_time

TRACK_URL = 'https://api.myshiptracking.com/api/v2/vessel/track'


def fetch(mmsi, start, end, key, directory, *, client, vessel_type='', name=''):
    if not (mmsi.isdigit() and len(mmsi) == 9 and start < end <= utc_time()):
        raise ValueError('Provide a nine-digit MMSI and a completed UTC time range.')
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f'{mmsi}-{start:%Y%m%dT%H%M%S}-{end:%Y%m%dT%H%M%S}.csv'
    # Five-minute samples in a six-hour window also fit the provider trial's 100-row limit.
    rows = {}
    begin = start
    while begin < end:
        until = min(begin + timedelta(hours=6), end)
        response = client.get(TRACK_URL, headers={'x-api-key': key, 'Accept': 'application/json'},
                              params={'mmsi':mmsi, 'fromdate':iso(begin), 'todate':iso(until), 'timegroup':5})
        response.raise_for_status()
        body = response.json()
        if body.get('status') != 'success' or not isinstance(body.get('data'), list):
            raise ValueError('Provider returned an unsuccessful or unrecognized track response.')
        for item in body['data']:
            when = utc_time(item['time']) if item.get('time') else None
            try:
                lat, lon = float(item['lat']), float(item['lng'])
            except (TypeError, ValueError, KeyError):
                raise ValueError('A provider position was masked or missing.') from None
            if when and begin <= when <= until and -90 <= lat <= 90 and -180 <= lon <= 180:
                rows[when] = (mmsi, iso(when), lat, lon, item.get('speed'), vessel_type, name)
        begin = until
    if not rows:
        raise ValueError('The provider returned no positions for this vessel and interval.')
    with NamedTemporaryFile('w', dir=directory, newline='', encoding='utf-8', delete=False) as out:
        temp = Path(out.name)
        try:
            writer = csv.writer(out)
            writer.writerow(('mmsi','timestamp','latitude','longitude','speed','type','name'))
            writer.writerows(rows[k] for k in sorted(rows))
            out.close()
            temp.replace(destination)
        finally:
            out.close()
            temp.unlink(missing_ok=True)
    return destination, len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mmsi')
    parser.add_argument('start', type=utc_time, help='Start in UTC, including time in the departure port')
    parser.add_argument('end', type=utc_time, help='End in UTC, including time in the arrival port')
    parser.add_argument('--name', default='')
    parser.add_argument('--vessel-type', default='', help='Documented AIS vessel class')
    args = parser.parse_args()
    key = os.getenv('MYSHIPTRACKING_API_KEY')
    if not key:
        parser.exit(2, 'MYSHIPTRACKING_API_KEY is required for this provider.\n')
    try:
        with httpx.Client(timeout=30) as client:
            path, count = fetch(args.mmsi, args.start, args.end, key, DATA/'raw'/'myshiptracking',
                                client=client, vessel_type=args.vessel_type, name=args.name)
    except (ValueError, OSError, httpx.HTTPError) as exc:
        parser.exit(1, f'Track download failed: {exc}\n')
    print(f'Saved {count} reported positions to {path}. The route planner checks voyage coverage.')


if __name__ == '__main__':
    main()
