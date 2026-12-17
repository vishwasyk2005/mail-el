"""Controlled multi-model examples and provider failure checks."""
import httpx
import pytest

from backend.services.forecast_models import WAVES, WINDS, CURRENT, combine, model_summary
from backend.services.forecast_environment import select_forecast
from backend.services.forecast_environment import utc_time
from backend.services.route_environment import select_wind_forecast, RouteEnvironment
from backend.services.route_forecasts import RouteForecasts
from scripts.refresh_route_forecasts import fetch_batch

TIMES = ['2026-01-10T00:00','2026-01-10T01:00']


def row(fields):
    hourly = {'time': TIMES}
    units = {}
    for model, name, unit, values in fields:
        hourly[f'{name}_{model}'] = values
        units[f'{name}_{model}'] = unit
    return {'latitude': 10, 'longitude': 85, 'hourly': hourly, 'hourly_units': units}


def test_hourly_marine_members_are_paired_no_extrapolation_or_fake_currents():
    sample = row([(WAVES[0],'wave_height','m',[2,5]),
                  (WAVES[0],'wave_direction','°',[350,None]),
                  (WAVES[0],'wave_period','s',[8,10]),
                  (WAVES[1],'wave_height','m',[4,1]),
                  (WAVES[1],'wave_direction','°',[10,90]),
                  (WAVES[2],'wave_height','m',[None,None]),
                  (CURRENT,'ocean_current_velocity','km/h',[3.6,None]),
                  (CURRENT,'ocean_current_direction','°',[100,50])])
    merged = combine(sample, 'marine')
    a, b = [select_forecast(merged,t) for t in TIMES]
    assert a['current_speed_ms'] == 1 and a['current_direction'] == 100
    assert a['wave_height'] == 3 and a['wave_period'] == 8
    assert 0 < a['wave_direction'] < 10
    assert b['wave_height'] == 1 and b['wave_period'] is None and not b['current_available']
    assert select_forecast(merged, '2026-01-10T01:01')['forecast_status'] == 'EXPIRED'
    summary = model_summary({'marine': [merged]})['marine']
    assert summary['mean_range'] == 2 and summary['overlap_sample_hours'] == 1
    assert 'NOAA GFS Wave' not in summary['model_sample_hours']


def test_wind_models_request_mps_and_do_not_cancel_opposite_predictions():
    sample = row([(WINDS[0],'wind_speed_10m','m/s',[5,7]),
                  (WINDS[0],'wind_direction_10m','°',[90,None]),
                  (WINDS[1],'wind_speed_10m','m/s',[5,None]),
                  (WINDS[1],'wind_direction_10m','°',[270,60])])

    def transport(request):
        assert request.url.params['models'] == ','.join(WINDS)
        assert request.url.params['wind_speed_unit'] == 'ms'
        return httpx.Response(200, json=sample)
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        wind, = fetch_batch(client, [(10,85)], 'weather',10,multi_model=True)
    assert select_wind_forecast(wind,TIMES[0])['wind_speed_ms'] == 5
    assert not select_wind_forecast(wind,TIMES[1])['wind_available']


def test_unknown_units_and_negative_data_are_excluded():
    bad = row([(WINDS[0],'wind_speed_10m','mph',[4,4]),
               (WINDS[0],'wind_direction_10m','°',[100,110]),
               (WINDS[1],'wind_speed_10m','m/s',[-3,None])])
    assert combine(bad,'weather')['hourly']['wind_speed_10m'] == [None,None]


def test_indexed_samples_match_full_lookup_at_ties_nulls_and_expiry():
    times = ['2026-01-10T02:00',*TIMES,'2026-01-10T03:00']
    marine = dict(latitude=0, longitude=0, hourly={'time': times, 'wave_height':[3,1,None,4]})
    wind = dict(latitude=0,longitude=0, hourly={'time': times, 'wind_speed_10m':[3,1,None,4],
                'wind_direction_10m':[10,30,40,50]},hourly_units={'wind_speed_10m':'m/s'})
    field = RouteEnvironment([marine],[wind])
    for time in ('00:00','00:30','01:05','01:30','02:35','03:00','03:01'):
        t = utc_time('2026-01-10T'+time)
        a, b = field.marine.selected(0,t), field.weather.selected(0,t)
        for sample, expected, key in ((a,select_forecast(marine,t),'wave_height'),
                                      (b,select_wind_forecast(wind,t),'wind_speed_ms')):
            for name in (key,'forecast_status','coverage_end','observation_time'):
                assert sample[name] == expected[name]


@pytest.mark.parametrize('status',[400,429])
def test_unavailable_model_can_fall_back_but_never_retries_a_rate_limit(tmp_path,monkeypatch,status):
    calls = []
    def fake(points,**kwargs):
        calls.append(kwargs.get('multi_model',False))
        if calls[-1]:
            response = httpx.Response(status,request=httpx.Request('GET','https://example.org'))
            response.raise_for_status()
        return {'marine':[row([])],'weather':[row([])]}, {}
    monkeypatch.setattr('backend.services.route_forecasts.download_points',fake)
    forecasts = RouteForecasts(tmp_path,tmp_path/'cache',downloader=fake)
    result = forecasts._point_overlay([(10,85)],budget_seconds=35)
    assert calls == ([True,False] if status == 400 else [True])
    assert result['available'] == (status == 400)
    if status == 400:
        assert 'Best Match' in result['note']
    else:
        next_route = forecasts._point_overlay([(15,86)],budget_seconds=35)
        assert 'rate limit' in next_route['note'] and calls == [True]
