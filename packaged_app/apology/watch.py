"""The late watcher: it says "this order turned late" while the order is still on its way.

Every WATCH_S (2 real seconds = 30 Popote seconds), for every live order:
    predicted lateness = minutes since it was placed + route's ETA (GET /eta, what the customer is shown)
                         - the 30-minute promise
At LATE_TRIGGER_MIN (5) or more, it emits ONE job "in_flight" for that order (emit_once: mark and push in
one atomic step). When an order it called late is delivered, it emits ONE job "delivered" with how late
it really was: the voucher waits for that number, never for a prediction.

It also writes every delivery into apology.deliveries with the lateness it had predicted, so the false
"late" calls can be counted (docs/DECISIONS.md). Two predictors are logged side by side:
    p90  route's own ETA: map x 1.74 (9 rides in 10 are faster): the careful one, shown to customers
    p50  map x 1.31 (the median ride, S3 slide 18): closer to what usually happens
ETA_PREDICTOR picks the one that triggers: p50 (measured: as many late orders caught, fewer false calls;
docs/DECISIONS.md, D2).
Drill: POST /admin/drill {"eta_inflate": 2, "for_s": 60} multiplies every ETA by 2 for 60 s: a broken or
stale input that makes a whole city "late" at once.
"""
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

import config
import store
from store import r

P50_RATIO = float(os.environ.get("P50_RATIO", 1.31))
WAIT_MIN = 5.0          # route's allowance before pick-up (route/app.py WAIT_MIN)
PREDICTOR = os.environ.get("ETA_PREDICTOR", "p50")
TOOK = re.compile(r"in (\d+) min")

hub = httpx.Client(base_url=config.HUB, timeout=2.0)
route = httpx.Client(base_url=config.ROUTE, timeout=config.ROUTE_TIMEOUT_S)
pool = ThreadPoolExecutor(8)
memory = {}             # order_key -> {"p90": worst predicted, "p50": ..., "first_name": ...}


def minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def which_run(snap):
    """The hub numbers its orders L-0001... again after a restart: our keys carry the run, so an L-0001 of
    tonight is never mistaken for yesterday's. A new run = the hub's uptime went backwards."""
    uptime = hub.get("/metrics").json()["uptime_s"]
    run = r.hgetall(store.RUN)
    if not run.get("id") or uptime < float(run.get("last_uptime", 0)) - 5:
        run = {"id": time.strftime("%m%d-%H%M%S"), "day_text": snap["day"], "day_index": 0, "last_seq": 0}
        r.delete(store.RUN)
        r.hset(store.RUN, mapping=run)
        memory.clear()
        print(f"new run {run['id']} (the hub started {uptime:.0f} s ago)", flush=True)
    if snap["day"] != run.get("day_text"):
        run["day_index"] = int(run.get("day_index", 0)) + 1
        run["day_text"] = snap["day"]
        r.hset(store.RUN, mapping={"day_index": run["day_index"], "day_text": snap["day"]})
    r.hset(store.RUN, "last_uptime", uptime)
    return run["id"], int(run.get("day_index", 0)), int(run.get("last_seq", 0))


def eta_of(order_id):
    try:
        resp = route.get(f"/eta/{order_id}")
        return resp.json() if resp.status_code == 200 else None
    except httpx.HTTPError:
        return None


def look(snap, run_id, day_index, inflate):
    now_min = minutes(snap["clock"])
    live = [o for o in snap["orders"] if o["state"] != "delivered"]
    etas = list(pool.map(lambda o: eta_of(o["id"]), live))
    failed = 0
    for o, eta in zip(live, etas):
        if eta is None:
            failed += 1
            continue
        key = f"{run_id}:{o['id']}"
        elapsed = (now_min - minutes(o["placed"])) % 1440
        wait = WAIT_MIN if o["state"] in ("preparing", "waiting") else 0
        p90 = elapsed + eta["minutes_left"] - config.PROMISED_MIN                  # as measured (kept)
        p50 = elapsed + eta["route_minutes"] * P50_RATIO + wait - config.PROMISED_MIN
        m = memory.setdefault(key, {"p90": p90, "p50": p50, "first_name": o["name"].split()[0]})
        m["p90"], m["p50"] = max(m["p90"], p90), max(m["p50"], p50)
        if PREDICTOR == "p90":                   # what triggers: with the drill's broken input, if any
            predicted = elapsed + eta["minutes_left"] * inflate - config.PROMISED_MIN
        else:
            predicted = elapsed + eta["route_minutes"] * P50_RATIO * inflate + wait - config.PROMISED_MIN
        if predicted >= config.LATE_TRIGGER_MIN:
            job = {"run_id": run_id, "order_id": o["id"], "customer_id": o["customer_id"],
                   "first_name": m["first_name"], "predicted_late_min": round(predicted, 1),
                   "minutes_left": eta["minutes_left"], "eta_inflate": inflate, "state": o["state"],
                   "detected_ts": time.time(), "clock": snap["clock"], "sim_day": day_index}
            if store.emit_once("in_flight", key, job):
                r.set(f"apology:call:{key}", json.dumps(job), ex=store.SEEN_TTL_S)
                store.event("turned_late", job, f"{o['id']} will be about {predicted:.0f} min late "
                                                f"({o['state']}, ETA {eta['minutes_left']:.0f} min"
                                                + (f", ETA x{inflate:g} DRILL" if inflate != 1 else "") + ")")
    return len(live), failed


def deliveries(run_id, day_index, last_seq):
    """Read the city's events: each delivery says how long it took. Record it; if we called it late,
    emit the "delivered" job with the real lateness."""
    evs = hub.get("/api/sim/events", params={"since": last_seq, "limit": 500}).json()["events"]
    rows = []
    for e in evs:
        last_seq = max(last_seq, e["seq"])
        if e["type"] != "delivered":
            continue
        took = int(TOOK.search(e["detail"]).group(1))
        key = f"{run_id}:{e['order_id']}"
        call = r.get(f"apology:call:{key}")
        call = json.loads(call) if call else None
        m = memory.pop(key, {})
        actual = took - config.PROMISED_MIN
        rows.append((key, run_id, e["order_id"], e["customer_id"], day_index, e["at"], took, actual,
                     m.get("p90"), m.get("p50"), call is not None,
                     call["predicted_late_min"] if call else None, call["eta_inflate"] if call else None))
        if call:
            job = {"run_id": run_id, "order_id": e["order_id"], "customer_id": e["customer_id"],
                   "first_name": call["first_name"], "actual_late_min": actual, "took_min": took,
                   "predicted_late_min": call["predicted_late_min"], "detected_ts": time.time(),
                   "clock": e["at"], "sim_day": day_index}
            store.emit_once("delivered", key, job)
    if rows:
        try:
            with store.pool().connection() as c:
                c.cursor().executemany(
                    "INSERT INTO apology.deliveries (order_key, run_id, order_id, customer_id, sim_day,"
                    " delivered_clock, took_min, actual_late_min, max_predicted_late_min, max_predicted_p50,"
                    " called, predicted_late_at_call, eta_inflate_at_call)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (order_key) DO NOTHING", rows)
        except Exception as ex:   # measurement only: the gestures do not depend on it
            store.count("deliveries_not_recorded", len(rows))
            print(f"deliveries not recorded: {type(ex).__name__}: {ex}", flush=True)
    r.hset(store.RUN, "last_seq", last_seq)


def main():
    store.ensure_schema()
    print(f"watcher: trigger {config.LATE_TRIGGER_MIN:g} min late ({PREDICTOR}), every {config.WATCH_S:g} s",
          flush=True)
    while True:
        t0 = time.time()
        try:
            snap = hub.get("/api/sim/snapshot").json()
            run_id, day_index, last_seq = which_run(snap)
            inflate = float(r.get("apology:drill:eta_inflate") or 1.0)
            n, failed = look(snap, run_id, day_index, inflate)
            deliveries(run_id, day_index, last_seq)
            ms = round((time.time() - t0) * 1000)
            r.hset(store.WATCH, mapping={"clock": snap["clock"], "day": snap["day"], "run_id": run_id,
                                          "orders_live": n, "eta_failed": failed, "loop_ms": ms,
                                          "eta_inflate": inflate, "predictor": PREDICTOR, "t": time.time()})
            store.heartbeat("watch", f"{snap['clock']} {n} live orders" + (f", {failed} ETAs failed" if failed else ""))
            if failed:
                store.count("eta_failed", failed)
        except Exception as e:     # the hub or route is down: say it, keep watching
            store.heartbeat("watch", f"cannot see the city: {type(e).__name__}")
            print(f"watch loop failed: {type(e).__name__}: {e}", flush=True)
        time.sleep(max(0.2, config.WATCH_S - (time.time() - t0)))


if __name__ == "__main__":
    main()
