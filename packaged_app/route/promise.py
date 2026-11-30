"""The promise: how many minutes we tell the customer. No model, one rule you can explain.

    ETA we promise = route minutes (Dijkstra, on graph.json)  x  a ratio learned from past rides

The map says how long the streets take for a scooter in normal traffic. Real rides are slower:
red lights, dinner traffic, a slow bike. So we look at past deliveries (data/history.csv, days 1
to 7) and ask: "for 9 rides in 10, how much longer than the map did the ride take?" That ratio is
the rule. We promise the 90th percentile (p90), not the average: with the average, half of the
customers get their groceries late.

    from promise import Promise
    p = Promise()                       # learns the ratio from days 1 to 7 (PERCENTILE below)
    p.ratio                             # 1.74: 9 rides in 10 took at most 1.74 times the map
    p.minutes(12.33)                    # 21.4: what we promise for a 12.33 minute route (Ines)
    p.buffer(12.33)                     # 9.1: the minutes the rule adds on top of the map

THE KNOB: PERCENTILE. 50 = the average ride (half the promises broken), 90 = 9 rides in 10 on
time, 95 = even safer, but Popote looks slower. s7_lab.ipynb, section 4, measures it. To change the
live promise: edit the number below, save, then: docker compose restart route.
"""
import csv
import math
from pathlib import Path

HERE = Path(__file__).parent
PERCENTILE = 90                     # <- the knob: we promise what PERCENTILE rides in 100 took
TRAIN_DAYS = range(1, 8)            # days 1 to 7 to learn; days 8 to 10 to check (measure_eta.py)


def percentile(values, p):
    """The value under which p% of the values fall (with a straight line between two values)."""
    values = sorted(values)
    k = (len(values) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def past_rides(name="history.csv", days=TRAIN_DAYS):
    """The past deliveries: [{"route_min": 12.33, "actual_min": 17.36, "hour": 11, ...}, ...]."""
    with (HERE / "data" / name).open() as f:
        rows = [r for r in csv.DictReader(f) if int(r["day"]) in days]
    return [{**r, "route_min": float(r["route_min"]), "actual_min": float(r["actual_min"]),
             "hour": int(r["hour"]), "bridges": int(r["bridges"])} for r in rows]


def learn_ratio(rides, p=PERCENTILE):
    """For p rides in 100, the real ride took at most `ratio` times the map's minutes."""
    ratios = [r["actual_min"] / r["route_min"] for r in rides if r["route_min"] >= 0.5]
    return percentile(ratios, p)            # (very short trips, under 30 s, are left out)


class Promise:
    def __init__(self, p=PERCENTILE, history="history.csv"):
        self.p = p
        self.ratio = learn_ratio(past_rides(history), p)
        self.name = f"map x {self.ratio:.2f} (p{p} of past rides)"

    def minutes(self, route_min):
        return route_min * self.ratio

    def buffer(self, route_min):
        return self.minutes(route_min) - route_min
