"""How much faster is Dijkstra than slow_route? Both algorithms, on Popote's city and on a 10 times bigger one.

    docker compose exec route python measure_route.py
    docker compose exec route python measure_route.py --every 10    also run the slides' first idea
                                                                     (list every route) for 10 seconds

It prints, for each city, the median time per trip and how many crossroads each algorithm handled
("visits"). Close other programs before you measure: a busy laptop changes the times, not the visits.
"""
import argparse
import random
import statistics
import time

from dijkstra import shortest_path
from graph import big_city, load_graph
from slow_route import every_route, slow_route


def visits_of_dijkstra(graph, a, b):
    """How many crossroads Dijkstra settles: the path length is not enough, so we count them here."""
    count = {"n": 0}
    real = graph.neighbours

    def counting(node):
        count["n"] += 1
        return real(node)
    graph.neighbours = counting
    try:
        shortest_path(graph, a, b)
    finally:
        graph.neighbours = real
    return count["n"]


def timed(fn, *args):
    t0 = time.perf_counter()
    out = fn(*args)
    return (time.perf_counter() - t0) * 1000, out


def measure(graph, pairs, slow_trips):
    fast_ms, slow_ms, fast_v, slow_v = [], [], [], []
    for i, (a, b) in enumerate(pairs):
        ms, (minutes, _path) = timed(shortest_path, graph, a, b)
        fast_ms.append(ms)
        fast_v.append(visits_of_dijkstra(graph, a, b))
        if i < slow_trips:
            ms, slow = timed(slow_route, graph, a, b)
            slow_ms.append(ms)
            slow_v.append(slow["visits"])
            if abs(slow["minutes"] - minutes) > 1e-6:
                print(f"  ! trip {a} -> {b}: dijkstra {minutes:.2f} min, slow_route {slow['minutes']:.2f}: run check_route.py")
    f, s = statistics.median(fast_ms), statistics.median(slow_ms)
    print(f"{graph.name}: {graph.n} crossroads, {len(graph.streets)} streets")
    print(f"  Dijkstra      : median {f:9.2f} ms per trip ({len(pairs)} trips), "
          f"{statistics.median(fast_v):>9,.0f} crossroads visited")
    print(f"  slow_route    : median {s:9.2f} ms per trip ({len(slow_ms)} trips), "
          f"{statistics.median(slow_v):>9,.0f} crossroads visited")
    print(f"  -> Dijkstra is {s / f:,.0f} times faster here")


def main():
    ap = argparse.ArgumentParser(description="time Dijkstra vs slow_route")
    ap.add_argument("--every", type=float, default=0, help="also list every route for N seconds (the slides' first idea)")
    ap.add_argument("--big", type=int, default=50, help="size of the big city (50 = 50 x 50 = 2,500 crossroads, 5 times Popote)")
    args = ap.parse_args()
    rng = random.Random(5)

    small = load_graph()
    stores = list(small.stores.values())
    measure(small, [(rng.choice(stores), rng.randrange(small.n)) for _ in range(10)], slow_trips=10)

    big = big_city(args.big)
    print("  (making the big city...)")
    measure(big, [(rng.randrange(big.n), rng.randrange(big.n)) for _ in range(10)], slow_trips=3)

    if args.every:
        a, b = stores[0], 238
        minutes, _ = shortest_path(small, a, b)
        print(f"every route from {a} to {b}, for {args.every:g} seconds (Dijkstra: {minutes:.2f} min):")
        r = every_route(small, a, b, args.every)
        state = "finished" if r["finished"] else "gave up"
        print(f"  {state} after {r['seconds']} s: {r['visits']:,} streets tried, {r['routes']:,} complete routes "
              f"found, the best one takes {r['minutes']:.2f} min")


if __name__ == "__main__":
    main()
