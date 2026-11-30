"""Load test: ask `churn` about 100 customers and measure how long each lookup takes.

Run it inside the hub box (nothing to install):   docker compose exec hub python load_test.py
or on your laptop with any Python 3:              python hub/load_test.py --url http://localhost:8001 --hub http://localhost:8000

The 100 lookups are always the same (seeded): 90 different customers, 10 of them asked twice (like
in real life, some come back). 4 are sent at a time, like 4 parts of the app asking at once. The time
of each lookup is measured here, from "send" to "answer received".
"""
import argparse
import json
import os
import random
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SEED = 7


def get_json(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read())


def percentile(values, pct):
    """The value below which pct% of the values are (nearest rank: no interpolation)."""
    ordered = sorted(values)
    return ordered[max(0, -(-len(ordered) * pct // 100) - 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("CHURN_URL", "http://churn:8001"), help="the churn service")
    ap.add_argument("--hub", default=os.environ.get("HUB_URL", "http://localhost:8000"), help="the hub (the customer list)")
    ap.add_argument("-n", type=int, default=100, help="how many lookups")
    ap.add_argument("--workers", type=int, default=4, help="how many at the same time")
    a = ap.parse_args()

    try:   # the customer list, from the world API of the hub
        ids = sorted(c[0] for c in get_json(f"{a.hub}/api/world/customer_index"))
    except OSError as e:
        raise SystemExit(f"the hub at {a.hub} did not answer ({e})")
    rng = random.Random(SEED)
    first = rng.sample(ids, a.n - a.n // 10)
    again = rng.sample(first[: len(first) // 2], a.n // 10)   # asked earlier, asked again later
    lookups = first + again

    def one(cid):
        start = time.perf_counter()
        try:
            answer = get_json(f"{a.url}/customers/{cid}/risk")
        except OSError as e:
            answer = {"error": str(e)}
        return (time.perf_counter() - start) * 1000, answer

    print(f"Asking {a.url} about {len(lookups)} customers, {a.workers} at a time ...")
    start = time.perf_counter()
    with ThreadPoolExecutor(a.workers) as pool:
        results = list(pool.map(one, lookups))
    wall = time.perf_counter() - start

    ok = [(ms, ans) for ms, ans in results if "error" not in ans]
    times = [ms for ms, _ in ok]
    from_cache = sum(ans["profile_source"] == "cache" for _, ans in ok)
    segments = {s: sum(ans["segment"] == s for _, ans in ok) for s in ("new", "loyal", "regular", "at_risk", "lost")}
    print(f"\n  lookups        {len(results)} ({len(results) - len(ok)} errors), in {wall:.1f} s")
    if times:
        print(f"  median         {statistics.median(times):8.1f} ms")
        print(f"  p95            {percentile(times, 95):8.1f} ms   (95 in 100 were faster than this)")
        print(f"  max            {max(times):8.1f} ms")
        print(f"  from cache     {100 * from_cache / len(ok):8.0f} %    ({from_cache} of {len(ok)})")
        print(f"  segments       {segments}")
    for ms, ans in results:
        if "error" in ans:
            print("  error:", ans["error"])
            break


if __name__ == "__main__":
    main()
