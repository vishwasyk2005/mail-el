"""Optional 12 kn equipment scenarios for the port-call study only.

Traut et al., Applied Energy 113 (2014), sec. 2.1.1.1 and fig. 6.
The extra equipment is hypothetical. No change to route ranking or AIS.
"""
import hashlib
import json
import math
from functools import lru_cache

from backend.models.fuel_model import MS_TO_KNOTS, WIND_MODEL_ASSUMPTIONS
from backend.services.forecast_environment import utc_time
from backend.services.passage_fuel import PassageFuel, edge_data
from backend.services.route_environment import RouteEnvironment
from backend.services.route_optimizer import complete_forecasts
from backend.services.vessel_profiles import PROFILES

VERSION = 'rotor-1'
SPEED = 12.
SHIP = PROFILES['chattanooga']
AREA = 35 * 5
RHO = 1.2
CD, CM, SPIN = .2, .2, 3.5
FORCE_LIMIT_N = 220_000.
EFFICIENCY = WIND_MODEL_ASSUMPTIONS['propulsive_efficiency']
# Fourth IMO GHG Study (2020), p. 71, post-2000 HFO auxiliary engine.
AUX_G_KWH = 195.
DRIVE_EFFICIENCY = .90  # Scenario assumption, generator to rotor.
# Do not extrapolate constant specific fuel consumption into low engine loads.
# EPA Port Emissions Inventory Guidance (2020), section 3.7.
MIN_LOAD = .20
CASES = {'single': (1, 12.5), 'twin': (2, 12.5),
         'single_low': (1, 8.75), 'twin_low': (2, 8.75)}


def fingerprint(row):
    """Bind cached results to both paths, reference burns and weather."""
    keys = ('id','origin_id','destination_id','departure','arrival','snapshot',
            'baseline_path','optimal_path','baseline_t','optimal_t')
    inputs = [VERSION, *(row.get(k) for k in keys)]
    return hashlib.sha256(json.dumps(inputs, separators=(',', ':')).encode()).hexdigest()


def net_kg_hour(ground_kn, wind_ms, relative_deg, engine_kw, count, lift):
    """Compare off/on combinations, retaining drag and motor fuel even at fixed speed.

    Wind is FROM, relative to the course. Choose rotation for forward lift.
    Convert useful thrust to displaced shaft power using the same propulsive
    efficiency as the project's wind resistance calculation. Installed rotors
    are assumed independent. Return None if no setting can hold 12 kn.
    """
    angle = math.radians(relative_deg)
    head = ground_kn / MS_TO_KNOTS + wind_ms * math.cos(angle)
    cross = abs(wind_ms * math.sin(angle))
    apparent = math.hypot(head, cross)
    if apparent < 1e-9:
        return 0.
    q = .5 * RHO * AREA
    capped = min(apparent, math.sqrt(FORCE_LIMIT_N / (q * math.hypot(lift, CD))))
    drive_kw = q * capped**3 * CM * SPIN / 1000
    active_n = q * capped**2 * (lift * cross - CD * head) / apparent
    idle_n = -q * apparent * CD * head
    best = None
    for active in range(count + 1):
        thrust = active * active_n + (count - active) * idle_n
        shaft = thrust * (SPEED / MS_TO_KNOTS) / EFFICIENCY / 1000
        displaced = min(shaft, max(0., engine_kw - MIN_LOAD * SHIP.engine_mcr_kw))
        if engine_kw - displaced > SHIP.engine_mcr_kw:
            continue
        motor_g = active * drive_kw * AUX_G_KWH / DRIVE_EFFICIENCY
        net = (displaced * SHIP.specific_fuel_g_kwh - motor_g) / 1000
        if best is None or net > best:
            best = net
    return best


class _ReplayFuel(PassageFuel):
    def estimate(self, distance_nm, heading, env, when):
        segment = super().estimate(distance_nm, heading, env, when)
        # Retain the actual edge heading and interpolated wind at this step.
        segment['relative_wind'] = (env.get('wind_direction') or 0.) - heading
        return segment


def replay(row, weather):
    """Re-evaluate unmodified paths. Reject missing weather or a changed cost.

    A re-download can have a different time stamp. Require both original
    unassisted burns to agree within 100 g, and flag replacement snapshots.
    """
    if row.get('status') != 'included' or row.get('profile') != SHIP.ship_type:
        return None
    base, green = row['baseline_path'], row['optimal_path']
    if min(len(base), len(green)) < 2 or any(base[i] != green[i] for i in (0, -1)):
        return None
    field = RouteEnvironment(weather['marine'], weather['weather'], max_distance_km=100,
                             require_wave_parameters=True)
    fuel = _ReplayFuel(SPEED, SHIP.reference_tpd, utc_time(row['departure']), SHIP)
    snapshot = weather['metadata']['snapshot_id']
    result = dict(version=VERSION, fingerprint=fingerprint(row), snapshot=snapshot,
                  restored=snapshot != row['snapshot'], download=weather['metadata']['last_download'])
    for side, path in [('baseline',base), ('optimal',green)]:
        run = fuel.evaluate([edge_data(a[::-1],b[::-1]) for a,b in zip(path,path[1:])], field)
        if not run or not complete_forecasts(run):
            return None
        total = math.fsum(s['fuel_t'] for s in run['segments'])
        if not math.isclose(total, row[side+'_t'], rel_tol=0., abs_tol=.0001):
            return None
        burns = {'unassisted': total}
        for case, (count, lift) in CASES.items():
            saving = []
            for s in run['segments']:
                rate = net_kg_hour(s['speed_over_ground'], s['wind_speed_ms'], s['relative_wind'],
                                   s['engine_power_kw'], count, lift)
                if rate is None:
                    return None
                saving.append(rate * s['duration_hours'] / 1000)
            burns[case] = total - math.fsum(saving)
            if not math.isfinite(burns[case]) or burns[case] <= 0:
                return None
        result[side] = burns
    return result


@lru_cache(maxsize=2)
def _index(path, modified):
    data = json.loads(path.read_bytes())
    return data['results'] if data.get('version') == VERSION else {}


def attach(rows, path):
    """Local reads only. Stale or absent replays cannot change normal results."""
    try:
        index = _index(path, path.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError, AttributeError):
        index = {}
    for row in rows:
        record = row.pop('wind_assist', None)
        if row.get('status') != 'included':
            continue
        for candidate in (record, index.get(row['id'])):
            if (candidate and candidate.get('version') == VERSION
                    and candidate.get('fingerprint') == fingerprint(row)):
                row['wind_assist'] = candidate
                break
