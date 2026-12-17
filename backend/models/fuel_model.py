"""Transparent voyage fuel approximation with explicitly illustrative ship assumptions.

Ocean currents point towards their destination; waves and wind are directions FROM.
Wind follows the added-resistance structure of IMO MEPC.1/Circ.796 and ITTC
speed/power trial guidance. The default windage profile is not vessel calibrated.
"""
import math
from backend.models.wave_resistance import added_resistance_n

MS_TO_KNOTS = 1.94384449
CO2_T_PER_FUEL_T = 3.114  # Default HFO mass conversion; actual fuel may differ.
AIR_DENSITY_KG_M3 = 1.225
WIND_MODEL_ASSUMPTIONS = {
    'model': 'Illustrative apparent-wind added resistance; vessel calibration required',
    'frontal_area_m2': 800.0,
    'drag_coefficient': 0.8,
    'propulsive_efficiency': 0.65,
    'specific_fuel_consumption_g_kwh': 185.0,
    'air_density_kg_m3': AIR_DENSITY_KG_M3,
    'tailwind_credit': 'No wind-assisted propulsion credit below the reference burn',
    'source_urls': [
        'https://wwwcdn.imo.org/localresources/en/OurWork/Environment/Documents/Circ-796.pdf',
        'https://ittc.info/media/9787/75-04-01-011.pdf',
    ],
}


def current_projection(speed_ms, direction, heading):
    if speed_ms is None or direction is None:
        return 0.0
    return float(speed_ms) * MS_TO_KNOTS * math.cos(math.radians(float(direction) - heading))


def wind_resistance(speed_over_ground_knots, speed_through_water_knots, wind_speed_ms,
                    wind_direction, heading, *, frontal_area_m2=800.0,
                    wind_drag_coefficient=0.8, propulsive_efficiency=0.65,
                    specific_fuel_consumption_g_kwh=185.0):
    """Return additional fuel rate from apparent-wind drag above still-air drag.

    The projected-area drag coefficient is illustrative, isotropic and uncalibrated.
    It does not resolve vessel superstructure, height profiles or wind-induced yaw.
    Following wind never supplies an invented propulsion credit: negative added
    resistance is conservatively zero, so the reference burn remains the floor.
    """
    if frontal_area_m2 < 0 or wind_drag_coefficient < 0:
        raise ValueError('Windage area and drag coefficient must be non-negative.')
    if not 0 < propulsive_efficiency <= 1 or specific_fuel_consumption_g_kwh <= 0:
        raise ValueError('Propulsive efficiency and specific fuel consumption must be positive.')
    if wind_speed_ms is None or (wind_direction is None and wind_speed_ms != 0):
        return {'wind_added_force_n': 0.0, 'wind_added_power_kw': 0.0,
                'wind_fuel_rate_tph': 0.0, 'wind_apparent_speed_ms': None}
    wind_speed_ms = max(0.0, float(wind_speed_ms))
    relative_angle = math.radians(float(wind_direction or 0) - heading)
    ground_ms = max(0.0, speed_over_ground_knots) / MS_TO_KNOTS
    apparent_head_ms = ground_ms + wind_speed_ms * math.cos(relative_angle)
    apparent_cross_ms = wind_speed_ms * math.sin(relative_angle)
    apparent_speed_ms = math.hypot(apparent_head_ms, apparent_cross_ms)
    # Force along the course: a simple projected-area drag vector, less the
    # still-air resistance already included in the operator's reference burn.
    force_n = max(0.0, .5 * AIR_DENSITY_KG_M3 * frontal_area_m2 * wind_drag_coefficient
                  * (apparent_speed_ms * apparent_head_ms - ground_ms ** 2))
    shaft_kw = force_n * speed_through_water_knots / MS_TO_KNOTS / propulsive_efficiency / 1000
    return {'wind_added_force_n': force_n, 'wind_added_power_kw': shaft_kw,
            'wind_fuel_rate_tph': shaft_kw * specific_fuel_consumption_g_kwh / 1_000_000,
            'wind_apparent_speed_ms': apparent_speed_ms}


def segment_estimate(distance_nm, heading, speed_knots=12, reference_fuel_tpd=24,
                     environment=None, reference_speed=None, *, frontal_area_m2=800.0,
                     wind_drag_coefficient=0.8, propulsive_efficiency=0.65,
                     specific_fuel_consumption_g_kwh=185.0, fixed_fuel_tpd=0.0,
                     variable_co2_factor=CO2_T_PER_FUEL_T, fixed_co2_factor=CO2_T_PER_FUEL_T,
                     wave_hull=None, engine_mcr_kw=None):
    """Estimate a segment at fixed speed through water, including course keeping.

    Reference fuel is the calm-water/still-air burn at reference_speed (12 kt when
    omitted). Route comparisons pass the requested cruise speed explicitly, so
    both routes use exactly the same vessel and reference burn.
    """
    if speed_knots <= 0 or reference_fuel_tpd <= 0 or distance_nm < 0:
        raise ValueError('Speed and reference fuel must be positive; distance cannot be negative.')
    reference_speed = 12.0 if reference_speed is None else reference_speed
    if reference_speed <= 0:
        raise ValueError('Reference speed must be positive.')
    environment = environment or {}
    current_speed_ms = environment.get('current_speed_ms')
    current_direction = environment.get('current_direction')
    assistance = current_projection(current_speed_ms, current_direction, heading)
    cross_current = 0.0
    if current_speed_ms is not None and current_direction is not None:
        cross_current = float(current_speed_ms) * MS_TO_KNOTS * math.sin(
            math.radians(float(current_direction) - heading))
    # Maintaining course requires using part of through-water velocity to cancel
    # the transverse current. A current stronger than the ship is not navigable.
    feasible = abs(cross_current) < speed_knots
    through_track_speed = math.sqrt(max(0.0, speed_knots ** 2 - cross_current ** 2))
    ground_speed = through_track_speed + assistance
    feasible = feasible and ground_speed > 0
    hours = distance_nm / ground_speed if feasible else float('inf')
    wave_height = max(0.0, float(environment.get('wave_height') or 0))
    wave_direction = environment.get('wave_direction')
    if not 0 <= fixed_fuel_tpd < reference_fuel_tpd:
        raise ValueError('Fixed daily fuel must be nonnegative and below total daily fuel.')
    fixed_tph = fixed_fuel_tpd / 24
    propulsion_tph = (reference_fuel_tpd - fixed_fuel_tpd) / 24 * (speed_knots / reference_speed) ** 3
    burn_tph = propulsion_tph + fixed_tph
    wave_force = wave_power = relative_wave = None
    if wave_hull is None:
        # The custom-rate option has no hull dimensions.
        opposing = ((1 + math.cos(math.radians(float(wave_direction) - heading))) / 2
                    if wave_direction is not None else .5)
        wave_tph = propulsion_tph * .035 * wave_height**2 * (.4+.6*opposing)
    else:
        # Heading supplied by the graph is course over ground. Resolve the
        # bow heading needed to counter the transverse current.
        bow = heading - math.degrees(math.atan2(cross_current, through_track_speed))
        if wave_direction is not None:
            relative_wave = abs((float(wave_direction)-bow+180) % 360-180)
        wave_force = added_resistance_n(wave_hull, speed_knots/MS_TO_KNOTS,
                                        environment.get('wave_height'),
                                        environment.get('wave_period'), relative_wave)
        if wave_force is not None:
            wave_power = wave_force * (speed_knots/MS_TO_KNOTS) / propulsive_efficiency / 1000
        wave_tph = (wave_power or 0.) * specific_fuel_consumption_g_kwh / 1e6
    wave_factor = 1 + wave_tph / propulsion_tph
    wind = wind_resistance(max(0.0, ground_speed), speed_knots,
                           environment.get('wind_speed_ms'), environment.get('wind_direction'),
                           heading, frontal_area_m2=frontal_area_m2,
                           wind_drag_coefficient=wind_drag_coefficient,
                           propulsive_efficiency=propulsive_efficiency,
                           specific_fuel_consumption_g_kwh=specific_fuel_consumption_g_kwh)
    # Auxiliary loads run for the actual time at sea. Waves affect propulsion only.
    variable_tph = propulsion_tph + wave_tph + wind['wind_fuel_rate_tph']
    engine_kw = variable_tph * 1e6 / specific_fuel_consumption_g_kwh
    power_limited = engine_mcr_kw is not None and engine_kw > engine_mcr_kw
    fuel = (variable_tph + fixed_tph) * hours
    co2 = (variable_tph * variable_co2_factor + fixed_tph * fixed_co2_factor) * hours
    still_water_fuel = burn_tph * distance_nm / speed_knots
    wave_fuel = wave_tph * hours if feasible else float('inf')
    wind_fuel = wind['wind_fuel_rate_tph'] * hours if feasible else float('inf')
    return {'distance_nm': distance_nm, 'duration_hours': hours, 'fuel_t': fuel,
            'co2_t': co2, 'current_knots': assistance,
            'cross_current_knots': cross_current, 'wave_height': wave_height,
            'speed_over_ground': max(0.0, ground_speed) if feasible else 0.0,
            'wave_factor': wave_factor, 'navigable': feasible and not power_limited,
            'wave_added_force_n': wave_force, 'wave_added_power_kw': wave_power,
            'relative_wave_deg': relative_wave, 'engine_power_kw': engine_kw,
            'power_limited': power_limited,
            'reference_speed_knots': reference_speed, 'reference_fuel_tpd': reference_fuel_tpd,
            'wind_speed_ms': environment.get('wind_speed_ms'),
            'wind_factor': 1 + wind['wind_fuel_rate_tph'] / (propulsion_tph * wave_factor + fixed_tph),
            'calm_fuel_t': still_water_fuel,
            'current_fuel_delta_t': burn_tph * hours - still_water_fuel,
            'wave_fuel_t': wave_fuel, 'wind_fuel_t': wind_fuel, **wind}
