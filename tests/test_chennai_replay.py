"""The published movement and a planning comparison must remain independent."""
import json
from datetime import timedelta

import pytest

from backend.services.fleet_impact import summarise
from backend.services.forecast_environment import utc_time
from scripts.replay_chennai_case import OUTPUT, read_archive, snapshot


def test_case_uses_only_predeparture_forecasts_and_local_fixes_are_partial():
    record, field = read_archive()
    assert record['mmsi']=='419002142' and not record['track_complete']
    departure = utc_time(record['departure'])
    moored = utc_time(record['moored'])
    fixes = [utc_time(row['utc']) for row in record['local_reports']]
    assert min(fixes) < departure < max(fixes) < moored-timedelta(hours=24)
    normal = snapshot(field,departure,24)
    extended = snapshot(field,departure,48)
    assert extended['metadata']['snapshot_id']==record['forecast_sha256'][:20]
    assert utc_time(normal['metadata']['first_download']) >= departure-timedelta(hours=24)
    assert utc_time(extended['metadata']['first_download']) < departure-timedelta(hours=24)
    assert utc_time(extended['metadata']['last_download']) < departure
    assert all(len(extended[k])>len(normal[k]) for k in ('marine','weather'))
    with pytest.raises(ValueError):
        snapshot(field,departure-timedelta(days=3),48)


def test_study_is_not_a_recorded_track_or_an_input_to_daily_savings():
    case = json.loads(OUTPUT.read_bytes())
    record, _ = read_archive()
    assert record == case['voyage']
    assert case['in_fleet_totals'] is False and case['baseline_kind']=='estimated'
    assert case['speed_kn']==12 and case['profile']=='Chattanooga'
    a,b = case['baseline'],case['optimal']
    assert a['points'][0]==b['points'][0] and a['points'][-1]==b['points'][-1]
    assert a['coverage']==b['coverage']==100 and case['standard_coverage']<100
    assert a['nm']!=record['reported_nm']
    assert round(100*(a['fuel_t']-b['fuel_t'])/a['fuel_t'],2)==2.51
    assert round((a['fuel_t']-b['fuel_t'])*1000)==427
    assert case['coast']
    day = summarise({'date':'2026-12-12','reports':0,'vessels':set(),'voyages':[]})
    assert day['saved_t'] is None and day['included']==0
