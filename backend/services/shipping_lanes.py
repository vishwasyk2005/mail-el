"""Published regional routing references for passages without a recorded itinerary."""
from dataclasses import dataclass
from math import hypot

from shapely.geometry import LineString, Polygon


INDIA_NOTICE = 'https://dgma.gov.in/download/1758280298_68cd3a6a5388c_1754195380-688ee5b4e8cea-202007020458448547341ms-notice-11of2020final.pdf'
DONDRA_STUDY = 'https://www.academia.edu/104226403/Preliminary_Results_of_Surveys_to_Investigate_Overlap_Between_Shipping_and_Blue_Whale_Distribution_Off_Southern_Sri_Lanka'


def dm(lat, minutes_n, lon, minutes_e):
    return lat + minutes_n / 60, lon + minutes_e / 60


def middle(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


@dataclass(frozen=True)
class Scheme:
    name: str
    source: str
    # Gates run NW to SE (west to east at Dondra). Each gate is ordered
    # from the outside of the forward lane to the outside of the return lane.
    first: tuple
    last: tuple
    directions: tuple

    def lane(self, forward):
        if forward:
            return middle(*self.first[:2]), middle(*self.last[:2])
        return middle(*self.last[2:]), middle(*self.first[2:])

    def interior(self):
        corners = (*self.first, *reversed(self.last))
        # An edge may touch a gate, but cannot cut across a lane to reach it.
        return Polygon([p[::-1] for p in corners]).buffer(-0.00001)


# Indian DG Shipping, MS Notice 11/2020, Appendix I. The two legs are distinct
# corridors. The centre of each directional lane is a model choice.
COASTAL = Scheme('Southwest India · Leg 1', INDIA_NOTICE,
    (dm(9,16.32,75,34.22), dm(9,18.44,75,37.72), dm(9,19.09,75,38.68), dm(9,21.28,75,42.13)),
    (dm(8,36.37,75,57.50), dm(8,38.57,76,0.96), dm(8,39.20,76,1.93), dm(8,41.40,76,5.38)),
    ('southeastbound', 'northwestbound'))
OFFSHORE = Scheme('Southwest India · Leg 2', INDIA_NOTICE,
    (dm(9,21.45,72,20.53), dm(9,26.00,72,22.80), dm(9,26.86,72,23.21), dm(9,31.37,72,25.54)),
    (dm(8,44.40,73,13.41), dm(8,48.70,73,16.02), dm(8,49.51,73,16.53), dm(8,53.77,73,19.25)),
    ('southeastbound', 'northwestbound'))
# Only the study slice (Figure 7, Table 2) inside the Dondra Head scheme.
# These longitudinal cutoffs are not the limits of the full traffic scheme.
DONDRA = Scheme('Dondra Head · published lane segment', DONDRA_STUDY,
    tuple(dm(5, lat, 80, 25) for lat in (41.2, 44.2, 47.2, 50.2)),
    tuple(dm(5, lat, 80, 45) for lat in (41.2, 44.2, 47.2, 50.2)),
    ('eastbound', 'westbound'))


def crossing_offsets(path, gate, axis):
    """Distances along a regional path where it passes a gate in the forward direction."""
    walked = 0.
    for a, b in zip(path, path[1:]):
        before = (a[0]-gate[0])*axis[0] + (a[1]-gate[1])*axis[1]
        after = (b[0]-gate[0])*axis[0] + (b[1]-gate[1])*axis[1]
        length = hypot(b[0]-a[0], b[1]-a[1])
        if before <= 0 <= after and after > before:
            t = -before / (after-before)
            lateral = hypot(a[0]+t*(b[0]-a[0])-gate[0], a[1]+t*(b[1]-a[1])-gate[1])
            # Regional matching tolerance, in degrees at 6–10 N. Only full
            # through passages qualify. Ports on the same side stay local.
            if lateral <= .85:
                yield walked + t*length
        walked += length


def matching_lanes(path):
    matches = []
    for scheme in (COASTAL, OFFSHORE, DONDRA):
        for forward in (True, False):
            entry, exit_point = scheme.lane(forward)
            axis = exit_point[0]-entry[0], exit_point[1]-entry[1]
            departures = list(crossing_offsets(path, exit_point, axis))
            for pos in crossing_offsets(path, entry, axis):
                if any(0 < end-pos <= 2*hypot(*axis) for end in departures):
                    matches.append((pos, scheme, forward))
                    break
            else:
                continue
            break
    return [(scheme, forward) for _, scheme, forward in sorted(matches, key=lambda m: m[0])]


def crosses_lane_interior(p, q, interiors):
    for (west, south, east, north), polygon in interiors:
        if (max(p[0], q[0]) >= south and min(p[0], q[0]) <= north and
                max(p[1], q[1]) >= west and min(p[1], q[1]) <= east and
                polygon.intersects(LineString([p[::-1], q[::-1]]))):
            return True
    return False
