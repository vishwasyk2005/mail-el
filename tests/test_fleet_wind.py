"""Equipment scenarios must never alter the unassisted or AIS results."""
import json
import pytest

from backend.services import fleet_wind as wind


def test_drag_motor_and_port_starboard_symmetry():
    calc = wind.net_kg_hour
    # Even if a rotor stops, drag from the ship's motion remains.
    assert calc(12,0,0,2300,1,12.5) < 0
    assert calc(12,7,0,2300,2,12.5) < 0
    assert calc(12,7,90,2300,1,12.5) == pytest.approx(calc(12,7,270,2300,1,12.5))
    assert calc(12,7,90,4000,1,12.5) > calc(12,7,90,4000,1,8.75) > 0
    # At the lower engine load both lift cases already reach the credit cap.
    assert calc(12,7,90,2300,1,12.5) == pytest.approx(calc(12,7,90,2300,1,8.75))
    assert calc(12,7,90,2300,0,12.5) == 0
    assert calc(12,7,0,wind.SHIP.engine_mcr_kw,1,12.5) is None


def test_force_and_low_load_limits():
    for v in [10,25,50]:
        kg = wind.net_kg_hour(12,v,90,2400,2,12.5)
        floor = wind.SHIP.engine_mcr_kw*wind.MIN_LOAD
        assert kg < (2400-floor)*wind.SHIP.specific_fuel_g_kwh/1000
    assert wind.net_kg_hour(12,8,90,1500,2,12.5) <= 0
    # With no ship motion over the seabed, beam wind has no axial drag.
    # Beyond the force cap the thrust and motor load are unchanged.
    assert wind.net_kg_hour(0,20,90,7000,1,12.5) == pytest.approx(
        wind.net_kg_hour(0,40,90,7000,1,12.5))


def test_cache_requires_matching_costs_geometry_and_snapshot(tmp_path):
    row=dict(status='included',id='a',baseline_t=10,optimal_t=9,snapshot='A',
             baseline_path=[[1,1],[2,2]],optimal_path=[[1,1],[2,2]])
    def record(v):
        return dict(version=wind.VERSION,fingerprint=wind.fingerprint(v))
    path=tmp_path/'wind.json'
    path.write_text(json.dumps(dict(version=wind.VERSION,results={'a':record(row)})))
    matched=dict(row)
    wind.attach([matched],path)
    assert matched.pop('wind_assist')==record(row)
    assert matched==row
    for change in [dict(status='partial'),dict(baseline_t=11),dict(optimal_path=[[1,1],[1,2],[2,2]]),
                   dict(snapshot='B'),dict(departure='changed')]:
        changed={**row,**change,'wind_assist':record(row)}
        wind.attach([changed],path)
        assert 'wind_assist' not in changed


def test_replays_both_paths_at_twelve_knots_and_rejects_mismatch(monkeypatch):
    row=dict(status='included',profile='Container ship',snapshot='a',departure='2026-12-01T01:00Z',
             baseline_t=1.,optimal_t=1.,baseline_path=[[76,10],[76,11]],optimal_path=[[76,10],[76,11]])
    weather=dict(marine=[], weather=[],metadata=dict(snapshot_id='a',last_download='time'))
    assert wind.replay(row,weather) is None
    def run(self,edges,field):
        assert self.speed_knots==12 and self.departure==wind.utc_time(row['departure'])
        return {'segments':[dict(current_available=True,waves_available=True,wind_available=True,
           fuel_t=1.,duration_hours=2.,speed_over_ground=12.,wind_speed_ms=6.,relative_wind=90.,
           engine_power_kw=2300.,distance_nm=24.)]}
    monkeypatch.setattr(wind._ReplayFuel,'evaluate',run)
    result=wind.replay(row,weather)
    assert result['baseline']==result['optimal']
    assert not result['restored']
    assert wind.replay(dict(row,baseline_t=1.0005),weather) is None
    assert wind.replay(dict(row,optimal_t=.999),weather) is None
    assert wind.replay(dict(row,optimal_path=[[76,10],[77,11]]),weather) is None
