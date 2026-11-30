"""The slow way, provided: try routes one by one. Compare it with Dijkstra (s7_lab.ipynb, section 3).

slow_route(graph, start, goal)   tries routes depth first: ride one street, then the next, until the
                                 customer or a dead end, then back up one crossroad and try another
                                 street. It keeps the fastest route it found. It is EXACT (same
                                 minutes as Dijkstra) but it handles the same crossroads again and
                                 again, every time a new route reaches them a bit faster.

every_route(graph, start, goal)  the first idea of the slides, word for word: list EVERY route that
                                 never visits a crossroad twice, keep the fastest. It never finishes
                                 on a real city, so it gives up after `seconds` and says how far it got.

Why slow_route can finish at all: one common-sense rule, "drop a route as soon as it reaches a
crossroad later than another route already did" (that route can only be slower from there on).
Without that rule you are back to every_route. Dijkstra adds one more idea: always continue from the
CLOSEST crossroad, so each one is handled once.

Both return a dict: {"minutes", "path", "visits" (crossroads handled), ...}. Provided: don't change it.
"""
import math
import time


def slow_route(graph, start, goal):
    best = {start: 0.0}          # the fastest time any route reached each crossroad with, so far
    came_from = {}
    stack = [(start, 0.0)]       # routes still to continue: (where it is, minutes so far). Last in, first out
    visits = 0
    while stack:
        node, minutes = stack.pop()
        if minutes > best.get(node, math.inf):    # another route got here faster since: drop this one
            continue
        visits += 1
        for neighbour, street_minutes in graph.neighbours(node):
            new = minutes + street_minutes
            # the rule: only go on if this is the fastest way to `neighbour` so far, and if it is
            # not already slower than the best way to the customer
            if new < best.get(neighbour, math.inf) and new < best.get(goal, math.inf):
                best[neighbour] = new
                came_from[neighbour] = node
                stack.append((neighbour, new))
    if goal not in best:
        return {"minutes": None, "path": [], "visits": visits}
    path = [goal]
    while path[-1] != start:
        path.append(came_from[path[-1]])
    return {"minutes": best[goal], "path": path[::-1], "visits": visits}


def every_route(graph, start, goal, seconds=10.0):
    """List every route without loops (depth first), keep the fastest. Gives up after `seconds`."""
    t0 = time.perf_counter()
    best = {"minutes": math.inf, "path": []}
    routes = 0                   # complete routes found, from the store to the customer
    visits = 0
    path, on_path = [start], {start}
    # each level of the stack: the streets still to try from that crossroad
    stack = [iter(graph.neighbours(start))]
    minutes_at = [0.0]
    while stack:
        if visits % 4096 == 0 and time.perf_counter() - t0 > seconds:
            return {**best, "routes": routes, "visits": visits, "finished": False,
                    "seconds": round(time.perf_counter() - t0, 1)}
        step = next(stack[-1], None)
        if step is None:                         # no street left from here: back up one crossroad
            stack.pop()
            on_path.discard(path.pop())
            minutes_at.pop()
            continue
        neighbour, street_minutes = step
        if neighbour in on_path:                 # never visit a crossroad twice on one route
            continue
        visits += 1
        minutes = minutes_at[-1] + street_minutes
        if neighbour == goal:
            routes += 1
            if minutes < best["minutes"]:
                best = {"minutes": minutes, "path": path + [goal]}
            continue
        path.append(neighbour)
        on_path.add(neighbour)
        minutes_at.append(minutes)
        stack.append(iter(graph.neighbours(neighbour)))
    return {**best, "routes": routes, "visits": visits, "finished": True,
            "seconds": round(time.perf_counter() - t0, 1)}
