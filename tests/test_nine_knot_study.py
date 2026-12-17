"""Verify the published nine-knot study without a local weather download."""
import csv
from pathlib import Path

import pytest


def read(name):
    with (Path(__file__).resolve().parents[1]/'docs'/name).open(encoding='utf8') as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize('model',['custom','vessel','vessel_cubic'])
def test_same_trips_weighted_totals_and_timing(model):
    original=read('fleet_path_comparison.csv')
    trips=read('fleet_9kn_voyages.csv')
    routes=[r for r in read('fleet_9kn_routes.csv') if r['model']==model]
    assert len(trips)==len({r['trip'] for r in trips})==51
    assert {r['trip'] for r in trips}=={r['trip'] for r in original}
    assert all(r['speed_kn']=='9' for r in trips)
    assert sum(int(r['trips']) for r in routes if r['origin']!='All')==len(trips)
    for route in routes:
        group=[r for r in trips if route['origin']=='All' or
               (r['origin'],r['destination'])==(route['origin'],route['destination'])]
        assert len(group)==int(route['trips'])
        def total(key):
            return sum(float(r[model+'_'+key]) for r in group)
        b,g=total('baseline_t'),total('green_t')
        assert float(route['saving_pct'])==pytest.approx(100*(b-g)/b)
        assert float(route['saved_t'])==pytest.approx(b-g)
        assert 0<g<=min(b,total('initial_path_t'))
        assert int(route['green_on_time'])==sum(
            float(r[model+'_green_hours'])<=float(r['available_hours']) for r in group)
        assert int(route['both_on_time'])==sum(
            max(float(r[model+'_green_hours']),float(r[model+'_baseline_hours']))<=float(r['available_hours'])
            for r in group)
