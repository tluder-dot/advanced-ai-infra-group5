"""How many promises do we break? The rule of promise.py on deliveries it has never seen.

    python measure_eta.py                       a normal week: the map alone vs the rule (p90)
    python measure_eta.py --pct 50              the knob: promise the average ride instead (or 80, 95...)
    python measure_eta.py --rush                THE BREAK: from 18:00 the bridges take twice as long

Your options for the defend question (the curveball), each one measured:
    python measure_eta.py --rush --graph-bridges 2   1. the graph: bridge minutes x2 at rush hour
    python measure_eta.py --rush --rush-rule         2. the rule: a second ratio for river crossings at
                                                        rush hour, learned from last week's rush evenings
    python measure_eta.py --rush --pad 6             3. the promise: +6 min on river crossings at rush hour

A promise is BROKEN when the groceries arrive after the minutes we showed. The rule is learned on
days 1 to 7 of a normal week (data/history.csv); we check it on days 8 to 10 (held out, like next
week). The route minutes come from shortest_path (dijkstra.py), on graph.json.
"""
import argparse
import time

from dijkstra import shortest_path
from graph import load_graph
from promise import learn_ratio, past_rides

TEST_DAYS = range(8, 11)
RUSH_HOURS = range(18, 22)


def summary(label, rides, promised):
    actual = [r["actual_min"] for r in rides]
    n = len(rides) or 1
    broken = sum(a > p for a, p in zip(actual, promised))
    late5 = sum(a - p > 5 for a, p in zip(actual, promised))
    early = sum(max(0.0, p - a) for a, p in zip(actual, promised)) / n
    print(f"  {label:34} {100 * broken / n:7.1f}%  {100 * late5 / n:9.1f}%  {sum(promised) / n:9.1f}  {early:9.1f}")


def main():
    ap = argparse.ArgumentParser(description="broken promises on held-out deliveries")
    ap.add_argument("--pct", type=int, default=90, help="the knob: which percentile of past rides we promise")
    ap.add_argument("--rush", action="store_true", help="test on rush-hour evenings (bridges x2 from 18:00)")
    ap.add_argument("--graph-bridges", type=float, default=1.0, help="option 1: bridge minutes x N at rush hour")
    ap.add_argument("--rush-rule", action="store_true", help="option 2: a second ratio for rush river crossings")
    ap.add_argument("--pad", type=float, default=0.0, help="option 3: minutes added to rush river crossings")
    args = ap.parse_args()

    ratio = learn_ratio(past_rides("history.csv"), args.pct)          # learned on a NORMAL week
    rush_ratio = None
    if args.rush_rule:   # option 2: last week was a rush week: learn its river crossings at rush hour
        last_week = [r for r in past_rides("history_rush.csv") if r["bridges"] and r["hour"] in RUSH_HOURS]
        rush_ratio = learn_ratio(last_week, args.pct)
    rides = past_rides("history_rush.csv" if args.rush else "history.csv", TEST_DAYS)
    graph = load_graph()
    jammed = graph.with_bridges_times(args.graph_bridges)

    t0 = time.perf_counter()
    promised = []
    for r in rides:
        rush = r["bridges"] > 0 and r["hour"] in RUSH_HOURS
        g = jammed if rush and args.graph_bridges != 1 else graph
        minutes, _path = shortest_path(g, int(r["from_node"]), int(r["to_node"]))
        r["map"] = minutes
        r["rush"] = rush
        k = rush_ratio if (rush and rush_ratio) else ratio
        promised.append(minutes * k + (args.pad if rush else 0.0))
    ms = (time.perf_counter() - t0) * 1000

    what = "RUSH HOUR: bridges x2 from 18:00 to 21:59" if args.rush else "a normal week"
    print(f"held-out deliveries: days 8-10 ({len(rides)} deliveries, {what})")
    print(f"the rule: map x {ratio:.2f} (p{args.pct} of days 1-7)"
          + (f"  |  graph: bridges x{args.graph_bridges:g} at rush hour" if args.graph_bridges != 1 else "")
          + (f"  |  rush river crossings: map x {rush_ratio:.2f}" if rush_ratio else "")
          + (f"  |  +{args.pad:g} min on rush river crossings" if args.pad else ""))
    print(f"  {'':34} {'broken':>8}  {'5+ min late':>10}  {'promise':>9}  {'early by':>9}")
    rush = [i for i, r in enumerate(rides) if r["rush"]]
    summary("the map alone, all deliveries", rides, [r["map"] for r in rides])
    summary(f"the rule, all deliveries", rides, promised)
    summary(f"the rule, rush river crossings ({len(rush)})", [rides[i] for i in rush], [promised[i] for i in rush])
    if rush:
        w = max(rush, key=lambda i: rides[i]["actual_min"] - promised[i])
        print(f"the worst rush river crossing: map {rides[w]['map']:.1f} min, promised {promised[w]:.1f}, "
              f"real ride {rides[w]['actual_min']:.1f} ({rides[w]['actual_min'] - promised[w]:+.1f} min)")
    print("(broken = arrived after the promise; promise and early by = average minutes)")
    print(f"time: {ms / len(rides):.2f} ms of shortest path per delivery, the rule itself is one multiplication")


if __name__ == "__main__":
    main()
