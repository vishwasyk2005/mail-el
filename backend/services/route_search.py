"""Bounded, loop-free routing with several arrival-time labels per node."""
import heapq
import math
import time


def arrival_candidates(start, end, neighbors, estimate, *, max_hours, max_labels=4,
                       bucket_hours=2, max_expansions=18000, max_candidates=4, heuristic=lambda node: 0,
                       max_seconds=20):
    # Each label keeps its own parent. Replacing a node label must not alter the
    # ancestry of routes already queued or returned.
    labels = [(start, 0.0, 0.0, None)]  # node, cost, elapsed, parent label id
    active = {start: {0: 0}}
    queue = [(heuristic(start), 0)]
    paths, signatures, expansions = [], set(), 0
    deadline = time.monotonic() + max_seconds
    while queue and expansions < max_expansions and len(paths) < max_candidates and time.monotonic() < deadline:
        _, index = heapq.heappop(queue)
        node, cost, elapsed, parent = labels[index]
        bucket = int(elapsed / bucket_hours)
        if active.get(node, {}).get(bucket) != index:
            continue
        expansions += 1
        if node == end:
            path, cursor = [], index
            while cursor is not None:
                path.append(labels[cursor][0])
                cursor = labels[cursor][3]
            path.reverse()
            signature = tuple(path)
            if signature not in signatures:
                signatures.add(signature)
                paths.append(path)
            continue
        for nxt, edge in neighbors(node):
            if parent is not None and labels[parent][0] == nxt:
                continue
            segment = estimate(edge, elapsed)
            if not segment.get('navigable', True) or not math.isfinite(segment['fuel_t']):
                continue
            duration = segment['duration_hours']
            arrival = elapsed + duration
            if not math.isfinite(arrival) or duration <= 0 or arrival > max_hours:
                continue
            proposed = cost + segment['fuel_t'] + segment.get('uncertainty_allowance_t', 0)
            slot = int(arrival / bucket_hours)
            retained = active.setdefault(nxt, {})
            old = retained.get(slot)
            if old is not None and labels[old][1] <= proposed:
                continue
            worst = None
            if old is None and len(retained) >= max_labels:
                worst = max(retained, key=lambda k: labels[retained[k]][1])
                if labels[retained[worst]][1] <= proposed:
                    continue
            # No waiting loops or repeated nodes are introduced to manufacture
            # later arrival times. Alternatives must be actual simple passages.
            cursor = index
            while cursor is not None and labels[cursor][0] != nxt:
                cursor = labels[cursor][3]
            if cursor is not None:
                continue
            if worst is not None:
                del retained[worst]
            new_index = len(labels)
            labels.append((nxt, proposed, arrival, index))
            retained[slot] = new_index
            heapq.heappush(queue, (proposed + 1.35 * heuristic(nxt), new_index))
    return paths, {'arrival_labels_per_node': max_labels, 'arrival_bucket_hours': bucket_hours,
                   'expanded_labels': expansions, 'expansion_limit': max_expansions,
                   'time_limit_seconds': max_seconds, 'heuristic_weight': 1.35,
                   'limit_reached': bool(queue) and (expansions >= max_expansions or time.monotonic() >= deadline)}
