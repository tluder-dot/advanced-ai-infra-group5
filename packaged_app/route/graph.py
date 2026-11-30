"""The city as a graph: crossroads (nodes) and streets (edges) with minutes (weights).

    from graph import load_graph, big_city
    g = load_graph()                # graph.json: Popote's city, 490 crossroads
    g.neighbours(121)               # [(122, 1.41), (140, 2.04), ...]  the crossroads one street away, and the minutes
    g.n                             # how many crossroads
    big = big_city()                # a 10 times bigger city, made up, for step 3

Provided: you don't need to change this file.
"""
import json
import random
from pathlib import Path

HERE = Path(__file__).parent


class Graph:
    def __init__(self, nodes, streets, stores=None, name="city"):
        self.name = name
        self.nodes = nodes                       # [[x, y], ...]
        self.streets = streets                   # [[from, to, minutes, bridge], ...]
        self.stores = stores or {}
        self.n = len(nodes)
        self.adj = [[] for _ in nodes]           # adj[a] = [(b, minutes), ...]
        for a, b, minutes, _bridge in streets:
            self.adj[a].append((b, minutes))
            self.adj[b].append((a, minutes))
        self.bridges = {(a, b) for a, b, _m, bridge in streets if bridge} | \
                       {(b, a) for a, b, _m, bridge in streets if bridge}

    def neighbours(self, node):
        """The crossroads one street away from `node`, with the minutes of that street."""
        return self.adj[node]

    def minutes_of(self, path):
        """Add up the minutes of a path [a, b, c...] (the fastest street when two link a and b)."""
        return sum(min(m for v, m in self.adj[a] if v == b) for a, b in zip(path, path[1:]))

    def bridges_on(self, path):
        """How many times this path crosses the river."""
        return sum((a, b) in self.bridges for a, b in zip(path, path[1:]))

    def with_bridges_times(self, factor):
        """The same city with every river crossing `factor` times slower (rush hour on the bridges)."""
        streets = [[a, b, round(m * factor, 2) if bridge else m, bridge] for a, b, m, bridge in self.streets]
        return Graph(self.nodes, streets, self.stores, f"{self.name}, bridges x{factor:g}")

    def with_slow_streets(self, slow):
        """The same city with some streets slower: slow = [[from, to, factor], ...]
        (road works, a jam: factor 3 = three times as long). Both directions of the street."""
        factor = {}
        for a, b, f in slow:
            factor[(a, b)] = factor[(b, a)] = float(f)
        streets = [[a, b, round(m * factor.get((a, b), 1.0), 2), bridge] for a, b, m, bridge in self.streets]
        return Graph(self.nodes, streets, self.stores, f"{self.name}, {len(slow)} slow streets")


def load_graph(path=HERE / "graph.json"):
    g = json.loads(Path(path).read_text())
    return Graph(g["nodes"], g["streets"], g.get("stores"), f"Popote city ({Path(path).name})")


def big_city(size=70, seed=3):
    """A made-up city of size x size crossroads (70 x 70 = 4,900, 10 times Popote's), streets of 0.6 to
    2 minutes between neighbours. Same seed, same city. Used by measure_route.py to see what happens
    when the city grows."""
    rng = random.Random(seed)
    nodes = [[j * 10.0, i * 10.0] for i in range(size) for j in range(size)]
    streets = []
    for i in range(size):
        for j in range(size):
            a = i * size + j
            if j + 1 < size:
                streets.append([a, a + 1, round(rng.uniform(0.6, 2.0), 2), 0])
            if i + 1 < size:
                streets.append([a, a + size, round(rng.uniform(0.6, 2.0), 2), 0])
    return Graph(nodes, streets, name=f"big city {size}x{size}")
