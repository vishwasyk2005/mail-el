"""Old incomplete savings cannot survive in aggregate impact or report claims."""
from copy import deepcopy

import pytest

from backend.agents.reporter import render_report
from backend.services import storage
from backend.services.route_evidence import route_comparison_complete


def legacy_route(identifier='legacy', *, complete=True, fuel=8.766, reverse=False):
    covered = {'distance_nm': 10, 'forecast_status': 'AVAILABLE', 'wind_forecast_status': 'AVAILABLE'}
    path = {'coordinates': [[74, 12], [92, 11]], 'distance_nm': 10, 'duration_hours': 1,
            'fuel_t': 20, 'co2_t': 62.28, 'speed_knots': 12,
            'current_coverage_pct': 100, 'wave_coverage_pct': 100, 'wind_coverage_pct': 100,
            'voyage_conditions': [covered]}
    mission = {'id': identifier, 'type': 'route', 'origin': {'id': 'b' if reverse else 'a', 'name': 'Origin'},
               'destination': {'id': 'a' if reverse else 'b', 'name': 'Destination'},
               'port_access': {'version': 1}, 'baseline': deepcopy(path), 'optimized': deepcopy(path),
               'savings': {'fuel_t': fuel, 'co2_t': fuel * 3.114},
               'evidence': {'status': 'SUPPORTED', 'label': 'Forecast-supported estimate'},
               'explanation': 'The optimal route saves 8.28% fuel in this saved calculation.'}
    if not complete:
        # Rounded coverage and the legacy label can still say100%, despite a
        # very short segment lacking all effects. Exact segment proof must win.
        mission['optimized']['voyage_conditions'].append({
            'distance_nm': .00000001, 'forecast_status': 'UNAVAILABLE', 'wind_forecast_status': 'UNAVAILABLE'})
    return mission


@pytest.fixture
def isolated_store(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, 'SQLITE_PATH', tmp_path / 'history.sqlite3')
    monkeypatch.setattr(storage, 'now', lambda: '2026-01-01T00:00:00Z')
    storage.initialize()


def test_legacy_partial_savings_are_excluded_without_modifying_history(isolated_store):
    mission = legacy_route(complete=False)
    storage.save_mission(mission)
    summary = storage.impact_summary()
    assert summary['fuel_saved_t'] == summary['co2_avoided_t'] == 0
    assert summary['unique_route_scenarios'] == summary['unsupported_route_scenarios'] == 1
    assert storage.mission_by_id(mission['id']) == mission
    assert storage.recent_missions() == [mission]


def test_cost_mix_follows_same_latest_supported_routes(isolated_store):
    tanker = legacy_route('tanker',fuel=2)
    tanker['fuel_model']={'vessel_profile':{'variable_fuel':'MDO','fixed_fuel':'MDO'}}
    storage.save_mission(tanker)
    bulk = legacy_route('bulk',fuel=1,reverse=True)
    bulk['fuel_model']={'vessel_profile':{'variable_fuel':'HFO','fixed_fuel':'MGO'}}
    bulk['baseline']['fixed_fuel_t']=.56
    bulk['optimized']['fixed_fuel_t']=.58
    storage.save_mission(bulk)
    summary=storage.impact_summary()
    assert summary['fuel_saved_t']==3 and summary['mdo_saved_t']==2 and summary['mgo_saved_t']==-.02
    storage.save_mission(legacy_route('partial', complete=False))
    summary=storage.impact_summary()
    assert summary['fuel_saved_t']==1 and summary['mdo_saved_t']==0 and summary['mgo_saved_t']==-.02


def test_segment_proven_legacy_savings_remain_included(isolated_store):
    storage.save_mission(legacy_route(fuel=2))
    summary = storage.impact_summary()
    assert summary['fuel_saved_t'] == 2
    assert summary['co2_avoided_t'] == 6.228
    assert summary['unsupported_route_scenarios'] == 0


def test_newer_partial_run_does_not_revive_older_supported_savings(isolated_store):
    storage.save_mission(legacy_route('older-full', fuel=3))
    storage.save_mission(legacy_route('newer-partial', complete=False, fuel=8))
    storage.save_mission(legacy_route('reverse-pair', reverse=True, fuel=2))
    summary = storage.impact_summary()
    assert summary['unique_route_scenarios'] == 2
    assert summary['fuel_saved_t'] == 2
    assert summary['reports_generated'] == 3
    assert summary['unsupported_route_scenarios'] == 1
    storage.save_mission(legacy_route('latest-full', fuel=4))
    assert storage.impact_summary()['fuel_saved_t'] == 6


@pytest.mark.parametrize('supported', [True, False])
def test_new_engine_flag_controls_aggregation_without_legacy_inference(isolated_store, supported):
    mission = legacy_route()
    mission['evidence']['complete_comparison'] = supported
    if supported:
        # New engine output carries an explicit comparison proof. Synthetic
        # aggregation fixtures may declare this intentional support directly.
        mission['baseline'].pop('voyage_conditions')
        mission['optimized'].pop('voyage_conditions')
    storage.save_mission(mission)
    assert storage.impact_summary()['fuel_saved_t'] == (8.766 if supported else 0)


def test_incomplete_report_displays_notice_and_replaces_the_savings_claim():
    mission = legacy_route(complete=False)
    original = deepcopy(mission)
    report = render_report(mission)
    assert 'Saved route needs recalculation' in report
    assert 'excluded from impact totals' in report
    assert 'Original saved calculation (unverified comparison)' in report
    assert 'Incomplete or unverified saved forecast comparison' in report
    decision = report.split('<h2>Decision</h2>', 1)[1].split('<h2>Agent findings</h2>', 1)[0]
    assert 'cannot support a fuel-saving claim' in decision
    assert '8.28%' not in decision
    # The archived source remains available, accurately labelled as unverified.
    assert '8.28%' in report
    assert mission == original


def test_complete_legacy_report_keeps_supported_decision_without_notice():
    report = render_report(legacy_route())
    assert 'Saved route needs recalculation' not in report
    assert 'The optimal route saves 8.28% fuel' in report


def test_legacy_proof_requires_both_nonempty_passages_and_ignores_zero_distance():
    mission = legacy_route()
    mission['optimized']['voyage_conditions'].append({
        'distance_nm': 0, 'forecast_status': 'UNAVAILABLE', 'wind_forecast_status': 'UNAVAILABLE'})
    assert route_comparison_complete(mission)
    mission['baseline']['voyage_conditions'] = []
    assert not route_comparison_complete(mission)


@pytest.mark.parametrize('flag', [False, None, 'true', 1])
def test_explicit_false_or_invalid_new_flags_cannot_be_overridden_by_legacy_labels(flag):
    mission = legacy_route()
    mission['evidence']['complete_comparison'] = flag
    assert not route_comparison_complete(mission)

def test_earlier_geometry_is_excluded_even_with_complete_forecasts(isolated_store):
    mission = legacy_route()
    del mission['port_access']
    storage.save_mission(mission)
    assert storage.impact_summary()['fuel_saved_t'] == 0
    report = render_report(mission)
    assert 'harbour-side coastline check' in report
    assert 'aria-label="Computed mission geometry"' not in report


@pytest.mark.parametrize('path', ['baseline', 'optimized'])
def test_old_palk_shortcut_excluded_even_with_checked_ports_and_forecasts(isolated_store, path):
    mission = legacy_route()
    mission[path]['coordinates'] = [[79.4, 9.07], [79.60, 9.26]]
    storage.save_mission(mission)
    assert storage.impact_summary()['fuel_saved_t'] == 0
    assert 'crossed the shallow passage' in render_report(mission)
