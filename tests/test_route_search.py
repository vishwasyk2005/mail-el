"""A later arrival at a junction can lead to a lower-fuel full voyage."""
from backend.services.route_search import arrival_candidates


def test_keeps_later_arrival_that_single_label_search_would_discard():
    graph = {'start': [('fast', (1, 1)), ('slow', (2, 2))],
             'fast': [('merge', (1, 1))], 'slow': [('merge', (2, 2))],
             'merge': [('end', None)], 'end': []}
    def estimate(edge, elapsed):
        cost, duration = edge if edge else (1 if elapsed >= 4 else 100, 1)
        return {'fuel_t': cost, 'duration_hours': duration}
    paths, stats = arrival_candidates('start', 'end', lambda n: graph[n], estimate, max_hours=10)
    assert paths[0] == ['start', 'slow', 'merge', 'end']
    assert ['start', 'fast', 'merge', 'end'] in paths
    assert not stats['limit_reached']


def test_search_has_finite_work_and_does_not_create_waiting_loops():
    graph = {'a': [('b', None)], 'b': [('a', None), ('c', None)], 'c': [('b', None), ('d', None)], 'd': []}
    estimate = lambda edge, elapsed: {'fuel_t': 1, 'duration_hours': 1}
    paths, stats = arrival_candidates('a', 'd', lambda n: graph[n], estimate, max_hours=10)
    assert paths == [['a', 'b', 'c', 'd']]
    paths, stats = arrival_candidates('a', 'd', lambda n: graph[n], estimate, max_hours=10, max_expansions=1)
    assert paths == [] and stats['limit_reached']
    paths, _ = arrival_candidates('a', 'd', lambda n: graph[n], estimate, max_hours=2)
    assert not paths
    paths, stats = arrival_candidates('a', 'd', lambda n: graph[n], estimate, max_hours=10, max_seconds=0)
    assert not paths and stats['limit_reached']
