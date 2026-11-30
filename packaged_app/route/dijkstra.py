"""The shortest path, with Dijkstra's algorithm (provided: read it, you don't have to change it).

    minutes, path = shortest_path(graph, 121, 238)
    # 10.19, [121, 140, 157, 158, 178, 197, 217, 238]     (121 is the Batignolles dark store)

The idea (the slides: pour water at the dark store):
  1. Start at the dark store: 0 minutes.
  2. Among the crossroads not settled yet, take the CLOSEST one and settle it: its time is now final.
  3. Look at its neighbours: is it faster to reach them through here? If yes, write down the new
     best time (and where we came from).
  Repeat 2 and 3 until the customer's crossroad is settled.

The tools it uses:
  - graph.neighbours(node)  -> [(neighbour, minutes), ...]   the crossroads one street away
  - heapq (Python's "priority queue"): a list that always gives back its SMALLEST item first.
        heapq.heappush(queue, (minutes, node))     put a crossroad in, with its minutes
        minutes, node = heapq.heappop(queue)       take out the closest one

Curious? Comment out the `continue` line (an old, slower entry is handled again), run
`docker compose restart route`, and compare the timings in s7_lab.ipynb: still right, more work.
`python check_route.py` (inside the route box) checks 10 trips against slow_route.
"""
import heapq
import math


class NoPath(Exception):
    """The two crossroads are not connected."""


def path_to(came_from, start, goal):
    """Walk back from the goal to the start with came_from."""
    path = [goal]
    while path[-1] != start:
        path.append(came_from[path[-1]])
    return path[::-1]


def shortest_path(graph, start, goal):
    """Return (minutes, path): the fastest way from `start` to `goal`, path = list of crossroads."""
    best = {start: 0.0}     # best minutes found so far to each crossroad (a guess until it is settled)
    came_from = {}          # crossroad -> the crossroad before it on that best way
    settled = set()         # crossroads whose time is final
    queue = [(0.0, start)]  # crossroads to look at, the closest comes out first

    while queue:
        minutes, node = heapq.heappop(queue)    # the closest crossroad not looked at yet
        if node in settled:                     # an older, slower entry for a crossroad already done
            continue
        settled.add(node)                       # nothing can reach it faster now: its time is final
        if node == goal:                        # minutes are never negative: nothing arrives earlier
            return minutes, path_to(came_from, start, goal)
        for neighbour, street_minutes in graph.neighbours(node):
            new = minutes + street_minutes
            if new < best.get(neighbour, math.inf):
                best[neighbour] = new
                came_from[neighbour] = node
                heapq.heappush(queue, (new, neighbour))

    raise NoPath(f"no way from {start} to {goal}")
