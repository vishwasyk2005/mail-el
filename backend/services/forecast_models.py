"""Combine simultaneous model forecasts before scoring any vessel or path."""
from collections import Counter
import math

from backend.services.forecast_environment import numeric

WAVES = ('meteofrance_wave', 'ecmwf_wam025', 'ncep_gfswave025')
WINDS = ('ecmwf_ifs', 'gfs_global')
CURRENT = 'meteofrance_currents'
MODEL_NAMES = {WAVES[0]: 'Météo-France Wave', WAVES[1]: 'ECMWF WAM',
               WAVES[2]: 'NOAA GFS Wave', WINDS[0]: 'ECMWF IFS',
               WINDS[1]: 'NOAA GFS', CURRENT: 'Météo-France currents'}
FIELDS = {'marine': ('wave_height','wave_direction','wave_period','ocean_current_velocity',
                     'ocean_current_direction'),
          'weather': ('wind_speed_10m','wind_direction_10m')}
MODELS = {'marine': (*WAVES, CURRENT), 'weather': WINDS}


def _bearing(values):
    # Meteorological directions wrap at north. Equal, opposing predictions
    # leave direction ambiguous, never silently turn into a calm sea.
    east = sum(w*math.sin(math.radians(d)) for w,d in values)
    north = sum(w*math.cos(math.radians(d)) for w,d in values)
    if math.hypot(east, north) < 1e-9:
        return values[0][1] if values else None
    return math.degrees(math.atan2(east, north)) % 360


def combine(row, kind):
    """Use only complete pairs from the same provider, location and UTC hour."""
    hourly, units = row['hourly'], row['hourly_units']
    times = hourly['time']
    result = {'time': times, **{name: [] for name in FIELDS[kind]}}
    wave = kind == 'marine'
    speed, direction = FIELDS[kind][:2]
    models = WAVES if wave else WINDS
    expected = {'wave_height':'m','wave_direction':'°','wave_period':'s',
                'wind_speed_10m':'m/s','wind_direction_10m':'°',
                'ocean_current_velocity':'km/h','ocean_current_direction':'°'}
    counts = Counter()
    spread = 0.
    compared = 0

    def value(name, model, index):
        key = name+'_'+model
        values = hourly.get(key) or []
        if units.get(key) != expected[name] or index >= len(values):
            return None
        v = numeric(values[index])
        if v is None or v < 0 or ('direction' in name and v > 360):
            return None
        return v

    for i in range(len(times)):
        pairs = []
        for model in models:
            amount, angle = value(speed, model, i), value(direction, model, i)
            if amount is None or (amount and angle is None):
                continue
            pairs.append((amount, angle or 0, model))
            counts[model] += 1
        if len(pairs) > 1:
            amounts = [p[0] for p in pairs]
            spread += max(amounts)-min(amounts)
            compared += 1
        # Equal weight for each valid forecast. Keep magnitude separate from
        # direction so disagreement cannot cancel waves or wind to zero.
        result[speed].append(sum(p[0] for p in pairs)/len(pairs) if pairs else None)
        result[direction].append(_bearing([(a,d) for a,d,_ in pairs]))
        if wave:
            periods = [value('wave_period', m, i) for _,_,m in pairs]
            periods = [v for v in periods if v is not None]
            result['wave_period'].append(sum(periods)/len(periods) if periods else None)
            velocity = value('ocean_current_velocity', CURRENT, i)
            angle = value('ocean_current_direction', CURRENT, i)
            if velocity is not None and (velocity == 0 or angle is not None):
                counts[CURRENT] += 1
            else:
                velocity = angle = None
            result['ocean_current_velocity'].append(velocity)
            result['ocean_current_direction'].append(angle)
    normalized = {'time': 'iso8601', **{name: expected[name] for name in FIELDS[kind]}}
    return {**row, 'hourly': result, 'hourly_units': normalized,
            'model_selection': 'Explicit multi-model hourly consensus',
            'model_counts': dict(counts), 'compared_hours': compared, 'spread_sum': spread}


def model_summary(bundle):
    """Summarize available inputs, without claiming accuracy against observations."""
    summary = {}
    for kind in ('marine','weather'):
        counts = Counter()
        compared, spread = 0, 0.
        for row in bundle.get(kind, []):
            counts.update(row.get('model_counts', {}))
            compared += row.get('compared_hours', 0)
            spread += row.get('spread_sum', 0.)
        if counts:
            summary[kind] = {'model_sample_hours': {MODEL_NAMES[k]:n for k,n in counts.items() if k in MODEL_NAMES},
                             'overlap_sample_hours': compared,
                             'mean_range': round(spread/compared, 3) if compared else None,
                             'unit': 'm' if kind == 'marine' else 'm/s'}
    return summary
