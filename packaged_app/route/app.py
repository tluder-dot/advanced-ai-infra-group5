"""route: Popote's routing service. The shortest path on the city graph, and the ETA of a live order.

  POST /route   {"from_node": 121, "to_node": 238}
  -> {"from_node": 121, "to_node": 238, "path": [121, 140, ...], "minutes": 10.19,
      "timings_ms": {"total": 0.3}, "algorithm": "dijkstra"}
     optional in the request (old callers don't send them, so nothing breaks):
       "algorithm": "slow"                    run the provided slow_route instead of Dijkstra
       "bridges_factor": 2                    rush hour: every river crossing takes twice as long
       "slow_streets": [[397, 398, 3], ...]   road works or a jam: these streets take 3 times as long

  GET /eta/L-0117
  -> {"order_id": "L-0117", "minutes_left": 6.2, "route_minutes": 3.56, "correction_min": 2.62,
      "path": [197, 217, 238], "courier_id": "K-13", "timings_ms": {"total": 1.3}, ...}

ETA = route minutes (shortest_path in dijkstra.py, on graph.json) + the buffer of a rule (promise.py: the
map x what 9 rides in 10 took). No model here: `correction_min` is the buffer the rule adds.
Where the order is right now comes from the hub's world API (GET http://hub:8000/api/sim/orders/L-0117).
Contract: CONTRACTS.md, section 3.

Session 4 adds a FAULT SWITCH, to break route on purpose (lab 4). It only touches POST /route, the call orders'
dispatch workers make; GET /eta keeps working, so the Map still draws.
  GET  /admin/fault                                  what is switched on
  POST /admin/fault  {"fail_pct": 30}                 30% of trips answer 503 "busy" (it may work later)
                     {"no_path_pct": 100}             every trip answers 422 "no path" (it will never work)
                     {"slow_ms": 500}                 one trip at a time, 500 ms each: route is saturated
                     {}                               everything off
(orders/break_it.py does it for you.) Route DOWN is simpler: docker compose stop route.
"""
import os
import random
import threading
import time

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

import dijkstra
from graph import load_graph
from metrics import log, metrics
from promise import Promise
from slow_route import slow_route

HUB = os.environ.get("HUB_URL", "http://hub:8000")
WAIT_MIN = 5.0        # not picked up yet: a rough allowance for packing and waiting for a courier

GRAPH = load_graph()
PROMISE = Promise()           # the rule, learned once at start from data/history.csv (promise.py)
fault = {"fail_pct": 0, "no_path_pct": 0, "slow_ms": 0}   # the fault switch: all off
slow_lock = threading.Lock()   # slow_ms on: only one trip at a time gets through
hub = httpx.Client(base_url=HUB, timeout=2.0)
clock = {"name": "hub", "ok": False, "detail": "not checked yet", "hour": None}

app = FastAPI(title="Popote route: shortest path and ETA")


def watch_clock():
    """Every 2 s, check the hub answers (route needs its world API) and read the Popote clock.
    In the background, so /health never waits for the hub."""
    while True:
        try:
            hhmm = hub.get("/health").json()["sim_clock"]
            clock.update(ok=True, detail=f"Popote clock {hhmm}", hour=int(hhmm[:2]))
        except Exception as e:
            clock.update(ok=False, detail=f"down: {type(e).__name__}")
        time.sleep(2)


threading.Thread(target=watch_clock, daemon=True).start()


def dijkstra_written():
    try:
        dijkstra.shortest_path(GRAPH, 0, 0)
        return True
    except Exception:     # NotImplementedError (the starter) or a bug in it
        return False


@app.get("/health")
def health():
    return {"ok": True, "service": "route", "version": "1.0", "session": 3, "where": "laptop",
            "graph": f"{GRAPH.n} crossroads, {len(GRAPH.streets)} streets", "promise": PROMISE.name,
            "dijkstra_written": dijkstra_written()}


@app.get("/metrics")
def get_metrics():
    deps = [{k: v for k, v in clock.items() if k != "hour"}]
    if any(fault.values()):    # a red row in the System panel while route is broken on purpose
        deps.append({"name": "fault switch", "ok": False, "detail": fault_text()})
    return metrics.snapshot(deps=deps, promise=PROMISE.name)


# ---------- the fault switch (session 4) ----------
def fault_text():
    on = [f"{fault['fail_pct']}% busy (503)" if fault["fail_pct"] else "",
          f"{fault['no_path_pct']}% no path (422)" if fault["no_path_pct"] else "",
          f"one trip at a time, {fault['slow_ms']} ms each" if fault["slow_ms"] else ""]
    return ", ".join(x for x in on if x) or "off"


class Fault(BaseModel):
    fail_pct: int = 0
    no_path_pct: int = 0
    slow_ms: int = 0


@app.get("/admin/fault")
def get_fault():
    return {**fault, "text": fault_text()}


@app.post("/admin/fault")
def set_fault(f: Fault):
    fault.update(fail_pct=max(0, min(100, f.fail_pct)), no_path_pct=max(0, min(100, f.no_path_pct)),
                 slow_ms=max(0, min(5000, f.slow_ms)))
    log(f"FAULT SWITCH: {fault_text()}")
    return get_fault()


def apply_fault():
    """Called at the start of POST /route: maybe slow, maybe busy, maybe no path (on purpose)."""
    if fault["slow_ms"]:
        with slow_lock:                       # the others wait here, in line
            time.sleep(fault["slow_ms"] / 1000)
    if random.uniform(0, 100) < fault["fail_pct"]:
        raise HTTPException(503, "route is busy, try again (fault switch)")
    if random.uniform(0, 100) < fault["no_path_pct"]:
        raise HTTPException(422, "no path (fault switch)")


def shortest(a, b, graph=GRAPH):
    try:
        return dijkstra.shortest_path(graph, a, b)
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    except dijkstra.NoPath as e:
        raise HTTPException(422, str(e))


class Trip(BaseModel):
    from_node: int
    to_node: int
    algorithm: str = "dijkstra"
    bridges_factor: float = 1.0                 # optional: 2 = the bridges take twice as long
    slow_streets: list[list[float]] = []        # optional: [[from, to, factor], ...]


@app.post("/route")
def route(trip: Trip):
    if any(fault.values()):
        t0 = time.perf_counter()
        try:
            apply_fault()
        except HTTPException as e:
            metrics.record((time.perf_counter() - t0) * 1000, ok=False)
            log(f"route {trip.from_node}->{trip.to_node} {e.status_code} {e.detail}")
            raise
    for node in (trip.from_node, trip.to_node):
        if not 0 <= node < GRAPH.n:
            raise HTTPException(404, f"no crossroad {node} (0 to {GRAPH.n - 1})")
    graph = GRAPH       # the map as it is, or the map with today's traffic (a copy, about 1 ms)
    if trip.bridges_factor != 1:
        graph = graph.with_bridges_times(trip.bridges_factor)
    if trip.slow_streets:
        graph = graph.with_slow_streets([[int(a), int(b), f] for a, b, f in trip.slow_streets])
    t0 = time.perf_counter()
    if trip.algorithm == "slow":
        slow = slow_route(graph, trip.from_node, trip.to_node)
        minutes, path = slow["minutes"], slow["path"]
    elif trip.algorithm == "dijkstra":
        minutes, path = shortest(trip.from_node, trip.to_node, graph)
    else:
        raise HTTPException(422, "algorithm is 'dijkstra' or 'slow'")
    ms = (time.perf_counter() - t0) * 1000
    metrics.record(ms, recent={"route": f"{trip.from_node}->{trip.to_node}", "ms": round(ms, 2),
                               "minutes": round(minutes, 2), "algorithm": trip.algorithm})
    log(f"route {trip.from_node}->{trip.to_node} {trip.algorithm:8} {minutes:6.2f} min  {ms:8.2f} ms")
    return {"from_node": trip.from_node, "to_node": trip.to_node, "path": path, "minutes": round(minutes, 2),
            "timings_ms": {"total": round(ms, 2)}, "algorithm": trip.algorithm,
            "bridges": GRAPH.bridges_on(path), "graph": graph.name}


@app.get("/eta/{order_id}")
def eta(order_id: str):
    t0 = time.perf_counter()
    try:
        r = hub.get(f"/api/sim/orders/{order_id}")
    except httpx.HTTPError as e:
        metrics.record((time.perf_counter() - t0) * 1000, ok=False)
        log(f"eta {order_id} FAILED: the hub's world API did not answer ({type(e).__name__})")
        raise HTTPException(502, f"the hub's world API did not answer: {e}")
    if r.status_code == 404:
        raise HTTPException(404, f"no live order {order_id}")
    o = r.json()
    t1 = time.perf_counter()

    if o["state"] == "delivered":
        minutes, path = 0.0, []
    else:   # on the way: from where the courier is now; not picked up yet: from the dark store
        minutes, path = shortest(o["courier_node"], o["dest_node"])
    t2 = time.perf_counter()
    hour = clock["hour"] if clock["hour"] is not None else int(o["placed_at"][:2])
    gap = PROMISE.buffer(minutes)           # the rule: map x ratio, so the buffer is the extra
    left = max(0.0, minutes + gap) + (WAIT_MIN if o["state"] in ("preparing", "waiting") else 0.0)
    t3 = time.perf_counter()

    timings = {"world": round((t1 - t0) * 1000, 2), "route": round((t2 - t1) * 1000, 2),
               "rule": round((t3 - t2) * 1000, 2), "total": round((t3 - t0) * 1000, 2)}
    metrics.record(timings["total"], recent={"order_id": order_id, "minutes_left": round(left, 1),
                                             "route_minutes": round(minutes, 1), "ms": timings["total"]})
    log(f"eta {order_id} {o['state']:10} {left:5.1f} min (route {minutes:5.1f} {gap:+5.1f})  "
        f"{timings['total']:6.2f} ms")
    return {"order_id": order_id, "minutes_left": round(left, 1), "route_minutes": round(minutes, 2),
            "correction_min": round(gap, 2), "path": path, "courier_id": o["courier_id"], "state": o["state"],
            "customer_id": o["customer_id"], "hour": hour, "timings_ms": timings, "promise": PROMISE.name}
