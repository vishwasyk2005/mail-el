"""Regression tests for the optional second search on port-call simulations."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from backend.services import fleet_paths as paths
from backend.services.forecast_environment import utc_time


class Conditions:
    def at(self,lat,lon,planned_at):
        return dict(current_speed_ms=0.,current_direction=0.,wave_height=0.,wave_period=6.,
                    wave_direction=0.,wind_speed_ms=0.,wind_direction=0.,
                    complete_environment=True,current_available=True,wind_available=True,waves_available=True)


LAND=SimpleNamespace(blocks_cargo_edge=lambda a,b:False)
DIRECT=[[68.,12.],[68.1,12.],[68.9,12.],[69.,12.]]


def voyage():
    path=DIRECT[:2]+[[68.5,12.3]]+DIRECT[2:]
    ship=paths.PROFILE
    departure='2026-12-01T06:00:00Z'
    fuel=paths.PassageFuel(12,ship.reference_tpd,utc_time(departure),ship)
    points=paths.points(path)
    cost=fuel.evaluate([paths.edge_data(a,b) for a,b in zip(points,points[1:])],Conditions())['fuel_t']
    return dict(id='voyage',status='included',profile=ship.ship_type,origin_id='a',destination_id='b',
                departure=departure,arrival='2026-12-01T13:00:00Z',snapshot='original',
                baseline_path=path,optimal_path=path,baseline_t=cost,optimal_t=cost,saved_t=0.,co2_t=0.)


def test_pool_filters_direction_reference_and_repeats():
    r=voyage()
    other=dict(r,id='other',optimal_path=DIRECT)
    wrong=[dict(other,origin_id='b',destination_id='a'),dict(other,status='partial'),
           dict(other,baseline_path=DIRECT),r]
    assert paths.peers(r,wrong)==()
    assert paths.peers(r,wrong+[other,other])==(paths.points(DIRECT),)


def test_cost_replayed_with_original_weather_and_updated_only_once():
    r=voyage()
    old=deepcopy(r)
    other=dict(r,id='other',optimal_path=DIRECT,optimal_t=0.0001)
    result=paths.expand(r,[other],Conditions(),LAND,'original')
    assert result['shared']==1
    assert result['extra_t']>0 and result['optimal_t']>1
    assert r==old
    paths.update(r,result)
    for key in ('baseline_t','baseline_path','departure','snapshot'):
        assert r[key]==old[key]
    assert r['optimal_path'][:2]==DIRECT[:2] and r['optimal_path'][-2:]==DIRECT[-2:]
    assert r['saved_t']==pytest.approx(r['baseline_t']-r['optimal_t'])
    assert r['co2_t']==pytest.approx(r['saved_t']*3.114)
    once=deepcopy(r)
    paths.update(r,result)
    assert r==once
    changed=dict(old,snapshot='replacement')
    paths.update(changed,result)
    assert changed['saved_t']==0 and 'path_search' not in changed


def test_unmatched_weather_missing_inputs_and_blocked_routes_never_get_credit():
    r=voyage()
    other=dict(r,id='other',optimal_path=DIRECT)
    restored=paths.expand(r,[other],Conditions(),LAND,'replacement')
    assert restored['extra_t']==0
    closed=SimpleNamespace(blocks_cargo_edge=lambda a,b:True)
    blocked=paths.expand(r,[other],Conditions(),closed,'original')
    assert blocked['paths']==1 and blocked['extra_t']==0
    class Gaps(Conditions):
        def at(self,*args,**kwargs):
            return {**super().at(*args,**kwargs),'wind_available':False}
    assert paths.expand(r,[other],Gaps(),LAND,'original') is None
    assert paths.expand(dict(r,baseline_t=40),[other],Conditions(),LAND,'original') is None


def test_corridor_must_keep_a_protected_lane_unchanged():
    a,b=paths.shipping_lanes.COASTAL.lane(True)
    line=((10.,74.),(9.8,75.),a,b,(8.,76.3),(7.9,76.4))
    assert 2 in paths.protected(line)
    _,parts,fixed=paths.sections(line)
    assert (2,3) in fixed and [2,3] in parts
    assert (0,1) in fixed and (4,5) in fixed
