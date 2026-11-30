"""Before a new churn model answers: how many VOUCHERS would it change? (the "new model doubles vouchers" drill)

    docker compose exec churn python retrain.py                         # the challenger (lab 7)
    docker compose exec churn python voucher_shadow.py /app/models/challenger.json

It puts the challenger in the shadow (POST /admin/shadow), looks up every customer once (the champion
answers, the challenger scores the same profile in silence, churn logs both), then compares, on all 2,000
customers:
  - PSI on the risk scores (10 bins = the champion's deciles): under 0.1 stable, 0.1-0.25 moving, above
    0.25 a big shift (the course's rule of thumb, S6 slide 22);
  - how many customers pass the apology's voucher line (risk >= VOUCHER_MIN_RISK and 90-day spend >=
    VOUCHER_MIN_SPEND_90D): the champion vs the challenger. That is the voucher bill moving.
Then it takes the challenger out of the shadow again. It changes nothing for customers.
THE BAR, written before the result (docs/OPERATIONS.md): eligible customers may not move by more than 20%,
and the PSI must stay under 0.25; otherwise the challenger does not go live without a person signing.
"""
import json
import math
import sys
import time
import urllib.request

import os

URL = "http://localhost:8001"
LOG = os.environ.get("LOG_FILE", "/logs/churn.jsonl")
MIN_RISK = float(os.environ.get("VOUCHER_MIN_RISK", 0.30))
MIN_SPEND = float(os.environ.get("VOUCHER_MIN_SPEND_90D", 60))
MAX_MOVE, MAX_PSI = 0.20, 0.25


def call(path, body=None):
    req = urllib.request.Request(URL + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def psi(old, new, bins=10):
    old_sorted = sorted(old)
    edges = [old_sorted[int(len(old_sorted) * i / bins)] for i in range(1, bins)]

    def shares(values):
        counts = [0] * bins
        for v in values:
            counts[sum(v >= e for e in edges)] += 1
        return [max(c / len(values), 1e-4) for c in counts]
    a, b = shares(old), shares(new)
    return sum((y - x) * math.log(y / x) for x, y in zip(a, b))


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else "/app/models/challenger.json"
    start = time.strftime("%Y-%m-%dT%H:%M:%S")
    call("/admin/shadow", {"model": model})
    spend = {}
    for i in range(1, 2001):
        cid = f"C-{i:04d}"
        try:
            r = call(f"/customers/{cid}/risk")
        except Exception:
            continue
        p = r["profile"]
        spend[cid] = p.get("orders_90d", 0) * p.get("avg_basket_eur", 0.0)
    call("/admin/shadow", {"model": None})
    pairs = {}
    with open(LOG) as f:
        for line in f:
            if '"shadow"' in line:
                e = json.loads(line)
                if e.get("event") == "shadow" and e.get("ts", "") >= start:
                    pairs[e["customer_id"]] = (e["champion_risk"], e["challenger_risk"], e["champion"], e["challenger"])
    champ = [v[0] for v in pairs.values()]
    chall = [v[1] for v in pairs.values()]
    elig = lambda k, idx: pairs[k][idx] >= MIN_RISK and spend.get(k, 0) >= MIN_SPEND   # noqa: E731
    e0 = sum(elig(k, 0) for k in pairs)
    e1 = sum(elig(k, 1) for k in pairs)
    flips_in = sum(elig(k, 1) and not elig(k, 0) for k in pairs)
    flips_out = sum(elig(k, 0) and not elig(k, 1) for k in pairs)
    value = psi(champ, chall)
    move = (e1 - e0) / e0 if e0 else float("inf")
    some = next(iter(pairs.values()), (0, 0, "?", "?"))
    print(f"{len(pairs)} customers scored by both: champion {some[2]}, challenger {some[3]}")
    print(f"mean risk {sum(champ) / len(champ):.3f} -> {sum(chall) / len(chall):.3f};"
          f" risk >= {MIN_RISK}: {sum(x >= MIN_RISK for x in champ)} -> {sum(x >= MIN_RISK for x in chall)}")
    print(f"PSI on the scores: {value:.3f} ({'stable' if value < 0.1 else 'moving' if value < 0.25 else 'BIG SHIFT'})")
    print(f"voucher-eligible customers (risk >= {MIN_RISK}, 90-day spend >= {MIN_SPEND:.0f} EUR): {e0} -> {e1}"
          f" ({move:+.0%}; {flips_in} in, {flips_out} out)")
    ok = abs(move) <= MAX_MOVE and value < MAX_PSI
    print(f"THE BAR (set before): move <= {MAX_MOVE:.0%} and PSI < {MAX_PSI}: "
          f"{'PASS: it may go to a canary' if ok else 'FAIL: it does not go live without a person signing'}")
    print(json.dumps({"customers": len(pairs), "psi": round(value, 3), "eligible_champion": e0,
                      "eligible_challenger": e1, "move": round(move, 3), "pass": ok}))


if __name__ == "__main__":
    main()
