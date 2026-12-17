"""Replay frozen 30-day port-call comparisons locally. Never edit the source report."""
import csv
from copy import deepcopy
import math
from pathlib import Path

from backend.services import fleet_calls, fleet_paths
from backend.services.forecast_environment import utc_time
from backend.services.geospatial import get_land_mask
from scripts.compare_fleet_speeds import Offline, weather_for
from scripts.refresh_route_forecasts import write_atomic


def main():
    service=fleet_calls.PortPairs()
    report=service.cached()
    now=utc_time()
    voyages,_=fleet_calls.select_calls(report['voyages'],{},now)
    rows=[r for r in voyages if r['status']=='included']
    if not rows:
        raise ValueError('No eligible trips')
    archive=fleet_calls.PastWeather(Offline(),service.folder/'weather',now)
    land=get_land_mask(1)
    records,changes={},[]
    for index,r in enumerate(rows,1):
        field,snapshot=weather_for(r,archive,land)
        result=fleet_paths.expand(r,rows,field,land,snapshot)
        if not result:
            raise ValueError('Unmatched fuel or weather for '+r['id'])
        improved=deepcopy(r)
        fleet_paths.update(improved,result)
        assert improved['optimal_t']<=r['optimal_t']
        assert improved['baseline_t']==r['baseline_t']
        records[r['id']]=result
        changes.append(dict(trip=r['id'],origin=r['origin'],destination=r['destination'],
            departure_utc_offset=r['departure'],speed_kn=12,weather_match=result['weather_id']==r['snapshot'],
            tested=result['tested'],eligible=result['paths'],other_trips=result['shared'],
            baseline_t=r['baseline_t'],previous_t=r['optimal_t'],new_t=improved['optimal_t'],
            extra_saved_kg=result['extra_t']*1000,
            previous_nm=r['optimal_nm'],new_nm=improved['optimal_nm'],
            savings_pct=improved['saved_t']/r['baseline_t']*100))
        print(index,r['origin'],r['destination'],result['paths'],'paths, extra kg',round(result['extra_t']*1000,3),flush=True)
    with Path('docs/fleet_path_comparison.csv').open('w',encoding='utf8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(changes[0]))
        writer.writeheader()
        writer.writerows(changes)
    totals={k:math.fsum(c[k] for c in changes) for k in
            ['baseline_t','previous_t','new_t','extra_saved_kg','tested','eligible','other_trips']}
    print(totals,'improved',sum(c['extra_saved_kg']>0 for c in changes))
    print('percent',100*(1-totals['new_t']/totals['baseline_t']))
    write_atomic(service.seed.with_name('fleet_path_search.json'),
                 {'checked':report['checked'],'version':fleet_paths.VERSION,'trips':records})


if __name__=='__main__':
    main()
