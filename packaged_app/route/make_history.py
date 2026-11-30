"""Make the delivery history the promise rule learns from (provided; the CSV files are already there).

It runs the same simulation as the Control Room (world/sim.py), without the screen, for 10 Popote days
(11:00 to midnight), and writes one line per delivery when the courier leaves the dark store:

    day, at, hour, store, from_node, to_node, courier_id, vehicle, speed, route_min, bridges, actual_min

  route_min   what the map says: the minutes of the streets on the courier's way (graph.json)
  actual_min  how long the ride really took (traffic, red lights, the courier's vehicle...)
  bridges     how many times the way crosses the river
  speed       the courier's vehicle speed factor (1.1 = 10% faster than the map's scooter)

The rule (promise.py) learns from days 1 to 7 how much longer than the map 9 rides in 10 took; days
8 to 10 are kept apart to measure broken promises on deliveries it has never seen (held-out).

    python make_history.py            -> data/history.csv       (a normal week and a half)
    python make_history.py --rush     -> data/history_rush.csv  (same, but from 18:00 to 21:59 every
                                         river crossing takes twice as long: rush hour on the bridges)

Same seed, same file, on every laptop.
"""
import argparse
import csv
import os
import sys
from pathlib import Path

WORLD = Path(os.environ.get("WORLD_DIR", "/world"))
sys.path.insert(0, str(WORLD))
from sim import Sim  # noqa: E402  (lives in /world)

from graph import load_graph  # noqa: E402

HERE = Path(__file__).parent
DAYS = 10
RUSH_HOURS = range(18, 22)      # 18:00 to 21:59, the sim's dinner peak
COLUMNS = ["day", "at", "hour", "store", "from_node", "to_node", "courier_id", "vehicle", "speed",
           "route_min", "bridges", "actual_min"]


class RecordingSim(Sim):
    """The world's simulation, plus a notebook: every ride to a customer is written down."""

    def __init__(self, world, graph, bridges_factor=1.0, **kw):
        self.graph, self.bridges_factor, self.rows = graph, bridges_factor, []
        super().__init__(world, **kw)

    def _start_ride(self, k, path):
        super()._start_ride(k, path)
        hour = int(self.clock // 60) % 24
        if self.bridges_factor != 1 and hour in RUSH_HOURS:      # the break: the bridges are jammed
            k["times"] = [t * self.bridges_factor if (a, b) in self.graph.bridges else t
                          for (a, b), t in zip(zip(path, path[1:]), k["times"])]

    def _dispatch(self, k, o):
        super()._dispatch(k, o)
        path = k["path"]
        self.rows.append({"day": self.day_index + 1, "at": self.clock_text(), "hour": int(self.clock // 60) % 24,
                          "store": o["store"], "from_node": path[0], "to_node": path[-1],
                          "courier_id": k["id"], "vehicle": k["vehicle"], "speed": k["speed"],
                          "route_min": round(self.graph.minutes_of(path), 2),
                          "bridges": self.graph.bridges_on(path), "actual_min": round(sum(k["times"]), 2)})


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rush", action="store_true", help="bridges twice as slow from 18:00 to 21:59")
    ap.add_argument("--factor", type=float, default=2.0, help="how much slower the bridges are (default 2)")
    args = ap.parse_args()
    sim = RecordingSim(WORLD, load_graph(), bridges_factor=args.factor if args.rush else 1.0,
                       seed=11, speed=15, start="11:00", warmup_min=0)
    while sim.day_index < DAYS:
        sim._advance(0.25)                  # a quarter of a Popote minute at a time, as fast as the CPU goes
    out = HERE / "data" / ("history_rush.csv" if args.rush else "history.csv")
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(sim.rows)
    crossing = sum(r["bridges"] > 0 for r in sim.rows)
    print(f"{out.name}: {len(sim.rows)} deliveries over {DAYS} days, {crossing} cross the river"
          + (f", bridges x{args.factor:g} from 18:00 to 21:59" if args.rush else ""))


if __name__ == "__main__":
    main()
