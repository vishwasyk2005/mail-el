"""Through-passage exclusion for the planner's ocean-going cargo vessel."""
from shapely.geometry import LineString
from shapely.prepared import prep


# Approximate cross-section from inside mainland India, over Pamban Pass and
# Adam's Bridge, through Mannar Island to mainland Sri Lanka. This is a model
# barrier, not a depth contour or a prohibition on small craft or local calls.
SHOALS = LineString([(78.85, 9.35), (79.15, 9.28), (79.31, 9.28),
                     (79.43, 9.15), (79.72, 9.09), (79.85, 9.03), (80.14, 8.93)])
_prepared = prep(SHOALS)
WEST, SOUTH, EAST, NORTH = SHOALS.bounds
PASSAGE_NOTE = ("Ocean-going cargo routes exclude the shallow crossing between the Gulf of Mannar "
                "and Palk Bay at Pamban and Adam's Bridge. The Pamban channel serves small craft.")
PORT_SOURCE = 'https://tnmaritime.tn.gov.in/en/ports/government-port/pamban-port/details/'
SHIPPING_SOURCE = 'https://shipmin.gov.in/sites/default/files/Annual%20Report%20SCL%20english.pdf#page=4'


def crosses_shoals(a, b):
    """Route engine points are (lat, lon). Check the whole edge, including touches."""
    if (max(a[0], b[0]) < SOUTH or min(a[0], b[0]) > NORTH or
            max(a[1], b[1]) < WEST or min(a[1], b[1]) > EAST):
        return False
    return _prepared.intersects(LineString([(a[1], a[0]), (b[1], b[0])]))


def saved_crossing(mission):
    """Check the actual published paths, including missions saved before this rule."""
    for name in ('baseline', 'optimized'):
        points = (mission.get(name) or {}).get('coordinates') or []
        if len(points) >= 2 and _prepared.intersects(LineString(points)):
            return True
    return False
