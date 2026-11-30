"""Make route/graph.json from the world's map (world/data/city.json). Provided: you don't need to run it.

graph.json is the city as route sees it: a list of crossroads and a list of streets.

    {"nodes":   [[x, y], ...],                      crossroad number i = position i in the list
     "streets": [[from, to, minutes, bridge], ...]}  bridge = 1 if the street crosses the river

Streets go both ways (a courier can ride them in both directions). Minutes are for a scooter in
normal traffic: the map, not the terrain. The real ride is slower (lights, traffic, the courier):
that gap is what the promise rule covers (promise.py: the map x what 9 rides in 10 took).

Run (inside the route box):   python make_graph.py
"""
import json
import os
from pathlib import Path

WORLD = Path(os.environ.get("WORLD_DIR", "/world"))
HERE = Path(__file__).parent


def main():
    city = json.loads((WORLD / "data" / "city.json").read_text())
    graph = {
        "about": "Popote city as a graph. nodes: [x, y] (1 unit = 10 m). streets: [from, to, minutes, bridge 0/1], "
                 "both ways. Made by make_graph.py from world/data/city.json.",
        "stores": {s["id"]: s["node"] for s in city["stores"]},
        "nodes": [[x, y] for x, y, _district in city["nodes"]],
        "streets": [[a, b, minutes, over] for a, b, minutes, _kind, over in city["edges"]],
    }
    # one street per line: easy to read, easy to diff
    lines = ",\n  ".join(json.dumps(s) for s in graph["streets"])
    text = json.dumps({k: v for k, v in graph.items() if k != "streets"}, separators=(",", ":"))
    (HERE / "graph.json").write_text(text[:-1] + ',\n "streets": [\n  ' + lines + "\n ]}\n")
    print(f"graph.json: {len(graph['nodes'])} crossroads, {len(graph['streets'])} streets, "
          f"{sum(s[3] for s in graph['streets'])} cross the river")


if __name__ == "__main__":
    main()
