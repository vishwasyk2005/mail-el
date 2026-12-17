"""Use one voyage-time fuel model for recorded paths and planned alternatives."""
import math
from datetime import timedelta

from backend.models.fuel_model import segment_estimate
from backend.services.forecast_environment import iso, numeric, utc_time
from backend.services.geospatial import bearing, haversine
from backend.services.vessel_profiles import CARBON


def edge_data(p, q):
    return {'distance_nm': haversine(p, q) / 1.852, 'heading': bearing(p, q),
            'start': p, 'end': q, 'midpoint': ((p[0]+q[0])/2, (p[1]+q[1])/2)}


class PassageFuel:
    def __init__(self, speed_knots, reference_fuel_tpd, departure, profile=None):
        self.profile = profile
        self.speed_knots = speed_knots
        self.reference_fuel_tpd = profile.reference_tpd if profile else reference_fuel_tpd
        self.settings = {} if profile is None else dict(
            wave_hull=profile.wave_hull(), engine_mcr_kw=profile.engine_mcr_kw,
            frontal_area_m2=profile.frontal_area_m2,
            specific_fuel_consumption_g_kwh=profile.specific_fuel_g_kwh,
            fixed_fuel_tpd=profile.fixed_tpd,
            variable_co2_factor=CARBON[profile.variable_fuel],
            fixed_co2_factor=CARBON[profile.fixed_fuel])
        self.departure = departure

    def proposal_model(self):
        """Height-only wave approximation for proposing alternative geometry.

        The planner discards these costs and replays the points with the
        original vessel model, including the power check and spectral waves.
        """
        proposal = PassageFuel(self.speed_knots, self.reference_fuel_tpd, self.departure)
        proposal.settings = {k:v for k,v in self.settings.items() if k != 'wave_hull'}
        return proposal

    def estimate(self, distance_nm, heading, env, when):
        result = segment_estimate(distance_nm, heading, self.speed_knots,
                                  self.reference_fuel_tpd, env, reference_speed=self.speed_knots, **self.settings)
        current_speed = numeric(env.get('current_speed_ms')) if env.get('current_available') else None
        waves_ok = env.get('waves_available', False)
        if self.profile and result['wave_added_force_n'] is None:
            waves_ok = False
        wave_period = numeric(env.get('wave_period')) if waves_ok else None
        result.update(environment_available=env.get('complete_environment', False) and waves_ok,
                      current_speed_ms=current_speed if current_speed is not None and current_speed >= 0 else None,
                      wave_period=wave_period if wave_period is not None and wave_period >= 0 else None,
                      current_available=env.get('current_available', False),
                      waves_available=waves_ok,
                      wind_available=env.get('wind_available', False),
                      forecast_status=env.get('forecast_status', 'UNAVAILABLE'),
                      wind_forecast_status=env.get('wind_forecast_status', 'UNAVAILABLE'),
                      observation_time=env.get('observation_time'),
                      observation_age_hours=env.get('observation_age_hours'),
                      forecast_at=iso(when), coverage_end=env.get('coverage_end'),
                      sample_distance_km=env.get('sample_distance_km'),
                      nearest_sample_distance_km=env.get('nearest_sample_distance_km'),
                      oldest_download_at=env.get('oldest_download_at'))
        # This disclosed allowance ranks uncertain routes; it is never reported as
        # consumed fuel or used to increase displayed fuel/carbon savings.
        missing = sum(not result[key] for key in ('current_available', 'waves_available', 'wind_available')) / 3
        result['uncertainty_allowance_t'] = result['fuel_t'] * .25 * missing
        return result

    def evaluate(self, edges, field, departure_offset=0):
        elapsed, segments = 0.0, []
        for edge in edges:
            remaining, traveled = edge['distance_nm'], 0.0
            while remaining > 1e-9:
                when = self.departure + timedelta(hours=departure_offset + elapsed)
                fraction = traveled / edge['distance_nm']
                p, q = edge['start'], edge['end']
                position = (p[0] + fraction * (q[0] - p[0]), p[1] + fraction * (q[1] - p[1]))
                # A tie at :30 selects the earlier forecast instant, but the
                # positive-duration interval after the tie uses the next hour.
                conditions_when = when + timedelta(microseconds=1) if when.minute == 30 and when.second == 0 and when.microsecond == 0 else when
                env = field.at(*position, planned_at=conditions_when)
                horizon = utc_time(env['coverage_end']) if env.get('coverage_end') else None
                # The final forecast slot is valid at its instant, not for an
                # additional hour. Probe just beyond it before moving forward.
                if horizon is not None and horizon <= when:
                    conditions_when = when + timedelta(microseconds=1)
                    env = field.at(*position, planned_at=conditions_when)
                    horizon = utc_time(env['coverage_end']) if env.get('coverage_end') else None
                whole = self.estimate(remaining, edge['heading'], env, conditions_when)
                if not math.isfinite(whole['fuel_t']) or not whole.get('navigable', True):
                    return None
                # Nearest-hour forecasts change at half-hours. Final evaluation
                # splits there and at expiry rather than extending stale effects.
                boundary = when.replace(minute=30, second=0, microsecond=0)
                if boundary <= when:
                    boundary += timedelta(hours=1)
                duration_limit = (boundary - when).total_seconds() / 3600
                if horizon is not None and horizon > when:
                    duration_limit = min(duration_limit, (horizon - when).total_seconds() / 3600)
                duration = min(whole['duration_hours'], duration_limit)
                distance = min(remaining, whole['speed_over_ground'] * duration)
                segment = self.estimate(distance, edge['heading'], env, conditions_when)
                end_fraction = (traveled + distance) / edge['distance_nm']
                segment.update(position=[position[1], position[0]],
                    end_position=[p[1] + end_fraction * (q[1] - p[1]), p[0] + end_fraction * (q[0] - p[0])])
                segments.append(segment)
                elapsed += segment['duration_hours']
                traveled += distance
                remaining -= distance
        return {'segments': segments,
                'duration_hours': elapsed,
                'fuel_t': sum(s['fuel_t'] for s in segments),
                'ranking_cost_t': sum(s['fuel_t'] + s['uncertainty_allowance_t'] for s in segments)}
