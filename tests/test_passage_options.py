"""Synthetic route and departure comparisons. No live services are needed."""
import pytest
from pydantic import ValidationError

from backend.schemas import RouteRequest
from backend.services.forecast_environment import utc_time
from backend.services.passage_fuel import PassageFuel
from backend.services.passage_options import departure_options, port_blair_goal, straighten, optimize_offsets
from backend.services.route_optimizer import complete_forecasts


DEPARTURE = utc_time('2026-01-01T00:00:00Z')
FUEL = PassageFuel(12, 20, DEPARTURE)
PATHS = [[[0,0],[.2,.05],[.4,0]], [[0,0],[.2,0],[.4,0]]]


class Conditions:
    def __init__(self, expires=24, initial_waves=2):
        self.expires = expires
        self.initial_waves = initial_waves

    def at(self, lat, lon, planned_at):
        elapsed = (planned_at-DEPARTURE).total_seconds()/3600
        return dict(current_available=True, waves_available=True, wind_available=elapsed < self.expires,
                    wave_height=self.initial_waves if elapsed < 6 else 0, wave_direction=90,
                    current_speed_ms=0, current_direction=90, wind_speed_ms=0, wind_direction=0)


def test_fixed_speed_replays_each_departure_and_attributes_the_difference():
    result = departure_options(PATHS, FUEL, Conditions(), complete_forecasts, 12)
    base, later, last = result['options']
    assert result['speed_knots'] == 12
    assert base['route_pct'] == base['combined_pct']
    assert result['best'] == later and later['delay_hours'] == 6
    assert later['candidate_index'] == 1
    assert later['underway_t'] == last['underway_t']
    assert later['combined_pct'] > later['route_pct'] > 0
    assert later['saved_t'] == pytest.approx(later['route_saved_t'] + later['timing_saved_t'], abs=.0002)
    assert later['combined_pct'] == pytest.approx(100*(base['baseline_t']-later['underway_t'])/base['baseline_t'],abs=.02)
    assert later['waiting_t'] is None and later['arrival_change_hours'] > 5
    assert later['arrival'].startswith('2026-01-01T08:')


def test_waiting_can_make_leaving_now_better_and_never_changes_route_percent():
    free = departure_options(PATHS, FUEL, Conditions(), complete_forecasts, 12)
    paid = departure_options(PATHS, FUEL, Conditions(), complete_forecasts, 12, waiting_tpd=12)
    assert paid['best']['delay_hours'] == 0
    assert paid['options'][1]['waiting_t'] == 3
    assert paid['options'][1]['combined_pct'] < 0
    assert [s['route_pct'] for s in free['options']] == [s['route_pct'] for s in paid['options']]


def test_no_saving_or_later_departure_is_fabricated_for_a_calm_direct_route():
    result = departure_options(PATHS[1:], FUEL, Conditions(initial_waves=0), complete_forecasts, 12)
    assert result['best']['delay_hours'] == 0
    assert all(slot['combined_pct'] == 0 for slot in result['options'])


def test_one_missing_field_excludes_delayed_passage_and_incomplete_original():
    report = departure_options(PATHS, FUEL, Conditions(expires=7), complete_forecasts, 12)
    assert report['skipped_hours'] == [6,12] and len(report['options']) == 1
    assert report['best']['delay_hours'] == 0
    missing = departure_options(PATHS, FUEL, Conditions(expires=0), complete_forecasts, 12)
    assert missing['best'] is None and missing['options'] == []


def test_straightening_retains_approach_points_and_fixed_lane():
    pts = [(0,0),(0,.1),(.1,.2),(0,.3),(0,.45),(.1,.6),(0,.7),(0,.8)]
    result = straighten(list(range(8)), {3,4}, pts, lambda a,b: False)
    assert result[:2] == pts[:2] and result[-2:] == pts[-2:]
    gate = result.index(pts[3])
    assert result[gate:gate+2] == pts[3:5]
    assert pts[2] not in result and pts[5] not in result
    assert straighten(list(range(8)), {3,4}, pts, lambda a,b: True) is None
    assert straighten(list(range(8)), set(), [(0,x/10) for x in range(8)], lambda a,b: False) is None


def test_goals_are_metadata_for_mainland_departures_to_port_blair_only():
    destination = {'id':'port-blair-1730088743'}
    west = {'country_code':'IND', 'longitude':74.81,'latitude':12.93}
    east = dict(west, longitude=78.19, latitude=8.76)
    assert port_blair_goal(west,destination) == {'coast':'West','low_pct':6,'high_pct':7.5}
    assert port_blair_goal(east,destination) == {'coast':'East','low_pct':5,'high_pct':5.75}
    assert port_blair_goal(west,east) is None
    assert port_blair_goal(dict(east,country_code='LKA'),destination) is None


def test_window_is_optional_and_input_is_bounded():
    ports = dict(origin_id='a',destination_id='b')
    assert RouteRequest(**ports).departure_window_hours == 0
    for value in ({'departure_window_hours': 120},{'waiting_fuel_tpd': -2}):
        with pytest.raises(ValidationError):
            RouteRequest(**ports,**value)


def test_offset_search_respects_protected_points_and_rechecks_timed_currents():
    class Offshore(Conditions):
        def at(self,lat,lon,planned_at):
            value=super().at(lat,lon,planned_at)
            if lat>.025:
                value.update(current_speed_ms=2,current_direction=90)
            return value
    points=[(0,i/5) for i in range(10)]
    anchors={points[4],points[5]}
    def refine(block):
        return optimize_offsets(points,anchors,block,FUEL,Offshore(initial_waves=0),
                                complete_forecasts,float('inf'))
    optimized=refine(lambda a,b:False)
    assert optimized and optimized[4:6]==points[4:6]
    assert optimized[:2]==points[:2] and optimized[-2:]==points[-2:]
    assert any(lat>.025 for lat,lon in optimized)
    assert refine(lambda a,b:True) is None
