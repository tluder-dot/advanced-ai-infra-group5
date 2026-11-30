"""Is Dijkstra right? 10 trips, shortest_path (dijkstra.py) against the provided slow_route.

    docker compose exec route python check_route.py

Same 10 trips every time (seeded): from a dark store to a customer's crossroad. For each trip it
prints both answers. Same minutes = OK. (The paths may differ when two ways take exactly the same time.)
"""
import random
import sys

from dijkstra import shortest_path
from graph import load_graph
from slow_route import slow_route


def trips(graph, n=10, seed=3):
    rng = random.Random(seed)
    stores = list(graph.stores.values())
    return [(rng.choice(stores), rng.randrange(graph.n)) for _ in range(n)]


def main():
    graph = load_graph()
    ok = 0
    print(f"{'trip':>12}  {'dijkstra':>8}  {'slow_route':>10}  crossroads on the way")
    for a, b in trips(graph):
        slow = slow_route(graph, a, b)
        try:
            minutes, path = shortest_path(graph, a, b)
        except NotImplementedError as e:
            print(f"not yet: {e}")
            sys.exit(1)
        same = abs(minutes - slow["minutes"]) < 1e-6
        ok += same
        print(f"{a:>5} -> {b:<4}  {minutes:8.2f}  {slow['minutes']:10.2f}  {len(path):3}   {'OK' if same else 'DIFFERENT'}")
        if path[0] != a or path[-1] != b or abs(graph.minutes_of(path) - minutes) > 1e-6:
            print("        careful: the path does not add up to the minutes (check came_from)")
    print(f"{ok} of 10 trips: same minutes as slow_route")
    sys.exit(0 if ok == 10 else 1)


if __name__ == "__main__":
    main()
