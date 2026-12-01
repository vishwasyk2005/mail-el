"""Determine whether a saved fuel comparison has complete forecast support."""
import math


def route_comparison_complete(mission):
    """Trust the new engine flag, or prove legacy coverage from actual segments.

    Rounded percentages and old SUPPORTED labels are not sufficient evidence.
    Zero-distance segments do not contribute to a passage; both paths must
    contain positive-distance segments with every required input available.
    """
    if not isinstance(mission, dict):
        return False
    evidence = mission.get('evidence')
    if isinstance(evidence, dict) and 'complete_comparison' in evidence:
        return evidence['complete_comparison'] is True
    for name in ('baseline', 'optimized'):
        path = mission.get(name)
        conditions = path.get('voyage_conditions') if isinstance(path, dict) else None
        if not isinstance(conditions, list) or not conditions:
            return False
        positive = False
        for segment in conditions:
            if not isinstance(segment, dict) or isinstance(segment.get('distance_nm'), bool):
                return False
            try:
                distance = float(segment['distance_nm'])
            except (KeyError, ValueError, TypeError):
                return False
            if not math.isfinite(distance) or distance < 0:
                return False
            if distance == 0:
                continue
            positive = True
            if segment.get('forecast_status') != 'AVAILABLE' or segment.get('wind_forecast_status') != 'AVAILABLE':
                return False
        if not positive:
            return False
    return True
