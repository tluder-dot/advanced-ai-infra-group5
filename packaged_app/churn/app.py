"""churn: Popote's customer service API. Customer id -> churn risk, segment and what marketing does.

  GET /customers/C-0042/risk
  -> {"customer_id": "C-0042", "churn_risk": 0.93, "segment": "at_risk", "action": "send a 20% coupon",
      "profile_source": "db", "timings_ms": {"profile": 3.1, "model": 0.4, "total": 3.6}, ...}
  POST /events  {"type": "order.placed", "customer_id": "C-0042", "order_id": "O-033365"}
  -> {"type": "order.placed", "customer_id": "C-0042", "action": "profile refreshed", "timings_ms": {...}}

The churn model (world/churn/model.json, XGBoost on one CPU core) needs a few numbers about the
customer: days since the last order, orders in 30 and 90 days, late deliveries, complaints... That
PROFILE comes from profile.get_profile(customer_id): Redis first, else the profile query on the
database (db.py). The model answers in well under a millisecond.

The EVENT: the checkout (shop) says "this customer just ordered"; churn runs her profile query again
and replaces her copy in Redis. From session 4 the event comes from the queue: shop puts every
order.placed in the list q:churn (the box `queue`) and churn takes them one by one (listen_to_queue,
below). churn stopped or restarting: the events wait in the list, nothing is lost. POST /events stays,
for any other service that wants to call churn directly.

Contract: CONTRACTS.md, sections 2 and 11. /health and /metrics: section 1.

Session 2: every lookup writes ONE structured log line (JSON), the same fields every time:
  {"customer_id": "C-0042", "source": "hit", "latency_ms": 1.2, "from": "cache", "segment": "at_risk",
   "event": "read", "service": "churn", "ts": "2026-11-17T18:02:11.123"}
It goes to the screen (docker compose logs churn; on Cloud Run: Cloud Logging), to the System panel's
log tail, and to logs/churn.jsonl on your laptop (logs_summary.py, shadow_report.py read it).

Session 7: the same code runs on your laptop and on Cloud Run. Everything that changes is a variable:
  WHERE=gcp:europe-west1      what /health says in "where" (the Cloud panel). Default "laptop".
  COST_EUR_PER_HOUR=0.0       what /health says it costs (the Cloud panel's meter)
  MODEL_PATH=...              the model that ANSWERS (the champion). Default: the world's model.
  SHADOW_MODEL=...            a second model (the challenger) that scores the same customer, in the
                              shadow: logged ({"event": "shadow", ...}), never shown to anyone.
  PROFILE_STORE=snapshot      profiles from a snapshot file (SNAPSHOT_PATH) instead of Redis: see
                              snapshot_store.py. Default "redis" (profile.py). No queue there either:
                              the events change nothing (the profiles are the snapshot's).
"""
import time

STARTED = time.perf_counter()   # first line: the start-up time includes loading the Python packages

import json  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
from pathlib import Path  # noqa: E402

import psycopg  # noqa: E402
import redis  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import db  # noqa: E402
from churn_models import CHAMPION, load_model, risk  # noqa: E402
from metrics import log, log_json, metrics  # noqa: E402

WORLD = Path(os.environ.get("WORLD_DIR", "/world"))
sys.path.insert(0, str(WORLD))
from features import ACTIONS, segment  # noqa: E402  (lives in /world)

WHERE = os.environ.get("WHERE") or ("gcp" if os.environ.get("K_SERVICE") else "laptop")   # K_SERVICE: set by Cloud Run
COST_EUR_PER_HOUR = float(os.environ.get("COST_EUR_PER_HOUR", "0") or 0)
PROFILE_STORE = os.environ.get("PROFILE_STORE", "redis")

booster, card = load_model(os.environ.get("MODEL_PATH") or CHAMPION)
MODEL = card["label"]
shadow_booster, shadow_card = (load_model(os.environ["SHADOW_MODEL"]) if os.environ.get("SHADOW_MODEL")
                               else (None, None))
SHADOW = shadow_card["label"] if shadow_card else None

if PROFILE_STORE == "snapshot":
    import snapshot_store as profile
else:
    import profile

STARTUP_MS = round((time.perf_counter() - STARTED) * 1000)
log(f"churn started in {STARTUP_MS} ms: model {MODEL}" + (f", shadow {SHADOW}" if SHADOW else "")
    + f", profiles from {PROFILE_STORE}, where {WHERE}")

app = FastAPI(title="Popote churn: churn risk and segment")
redis_status = {"name": "redis", "ok": False, "detail": "not checked yet"}
bucket_status = {"name": "minio", "ok": False, "detail": "not checked yet"}
db_status = {"name": "db", "ok": False, "detail": "not checked yet"}
queue_status = {"name": "queue (order.placed)", "ok": False, "detail": "not checked yet"}
events = {"received": 0, "refreshed": 0, "failed": 0, "from_queue": 0, "last": None, "recent": []}
QUEUE_URL = os.environ.get("QUEUE_URL", "redis://queue:6379/0")
CHURN_Q, TAKEN_Q = "q:churn", "q:churn:taken"   # shop pushes on the left; churn moves one to "taken", then done
shadow_stats = {"compared": 0, "same_segment": 0, "abs_diff": 0.0}
shadow_lock = threading.Lock()   # requests run in parallel threads: count one at a time


def watch_stores():
    """Every 2 s, look at the profile store, the bucket and the database (in the background: a stopped
    box can take seconds to fail). What we read here shows up as sub-rows of churn in the System panel."""
    import bucket
    watcher = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"),
                                   socket_connect_timeout=1, socket_timeout=1)
    while True:
        try:
            keys = watcher.dbsize()
            info = watcher.info()   # memory, persistence and stats in one call
            limit = f"{info['maxmemory_human']}B" if info["maxmemory"] else "no limit"
            redis_status.update(
                ok=True, keys=keys, evicted=info["evicted_keys"],
                detail=f"{keys} keys, evicted {info['evicted_keys']}, {info['used_memory_human']}B of {limit}, "
                       f"append-only file {'ON' if info['aof_enabled'] else 'off'}, {info['maxmemory_policy']}")
        except redis.RedisError as e:
            redis_status.update(ok=False, detail=f"down: {e}", keys=None)
        if not os.environ.get("MINIO_ENDPOINT"):   # packaged_app: no bucket in this product (no snapshots)
            bucket_status.update(ok=True, detail="no bucket in this product: profiles come from db and redis")
        else:
            try:
                snaps = bucket.list_snapshots()
                if snaps:
                    last = max(snaps, key=lambda s: s["name"])
                    bucket_status.update(ok=True, detail=f"{bucket.BUCKET}/{last['name']} "
                                                         f"({last['bytes'] / 1e6:.2f} MB), {len(snaps)} snapshot(s)")
                else:
                    bucket_status.update(ok=True, detail=f"bucket {bucket.BUCKET}: no snapshot yet")
            except Exception as e:   # MinIO not started yet, wrong password...
                bucket_status.update(ok=False, detail=f"down: {type(e).__name__}")
        try:
            db_status.update(ok=True, detail=f"{db.status()}, {events['refreshed']} profiles refreshed by events")
        except Exception as e:   # the database is stopped or still starting
            db_status.update(ok=False, detail=f"down: {type(e).__name__}")
        time.sleep(2)


if PROFILE_STORE != "snapshot":   # in the cloud there is no Redis, no MinIO and no database to watch
    threading.Thread(target=watch_stores, daemon=True).start()


def deps():
    rows = ([profile.status()] if PROFILE_STORE == "snapshot"
            else [dict(redis_status), dict(db_status), dict(bucket_status), dict(queue_status)])
    if SHADOW:
        n = shadow_stats["compared"]
        rows.append({"name": "shadow", "ok": True,
                     "detail": f"{SHADOW} in the shadow: {n} compared" + (
                         f", same segment {shadow_stats['same_segment'] / n:.0%}, "
                         f"mean risk gap {shadow_stats['abs_diff'] / n:.3f}" if n else "")})
    return rows


@app.get("/health")
def health():
    return {"ok": True, "service": "churn", "version": "7.0", "session": 7, "where": WHERE,
            "cost_eur_per_hour": COST_EUR_PER_HOUR, "model": MODEL, "shadow": SHADOW,
            "profiles": PROFILE_STORE, "startup_ms": STARTUP_MS, "revision": os.environ.get("K_REVISION")}


@app.get("/metrics")
def get_metrics():
    return metrics.snapshot(deps=deps(), model=MODEL, events=dict(events))


@app.post("/admin/shadow")
def set_shadow(body: dict):
    """Put a model in the shadow, live: {"model": "/app/models/challenger.json"}, or {"model": null} to stop.
    The same thing as SHADOW_MODEL=... at start (the notebook uses this, so churn needs no restart)."""
    global shadow_booster, shadow_card, SHADOW
    path = body.get("model")
    if path and not Path(path).exists():
        raise HTTPException(404, f"no model file {path}: run retrain.py first")
    shadow_booster, shadow_card = load_model(path) if path else (None, None)
    SHADOW = shadow_card["label"] if shadow_card else None
    with shadow_lock:
        shadow_stats.update(compared=0, same_segment=0, abs_diff=0.0)
    log(f"shadow: {SHADOW or 'off'}")
    return {"shadow": SHADOW}


def score_in_the_shadow(customer_id, p, champion_risk, champion_segment):
    """The challenger scores the same profile. Its answer goes to the log only: nobody acts on it."""
    t0 = time.perf_counter()
    churn = risk(shadow_booster, p)
    seg = segment(p, churn)
    with shadow_lock:
        shadow_stats["compared"] += 1
        shadow_stats["same_segment"] += seg == champion_segment
        shadow_stats["abs_diff"] += abs(churn - champion_risk)
    log_json({"event": "shadow", "customer_id": customer_id, "new": p["tenure_days"] < 30,
              "champion": MODEL, "champion_risk": round(champion_risk, 3), "champion_segment": champion_segment,
              "challenger": SHADOW, "challenger_risk": round(churn, 3), "challenger_segment": seg,
              "shadow_ms": round((time.perf_counter() - t0) * 1000, 2)})


@app.get("/customers/{customer_id}/risk")
def risk_of(customer_id: str):
    t0 = time.perf_counter()
    try:
        p, source = profile.get_profile(customer_id)
    except db.NotFound:
        raise HTTPException(404, f"no customer {customer_id}")
    except psycopg.Error as e:
        ms = (time.perf_counter() - t0) * 1000
        metrics.record(ms, ok=False)
        log(f"{customer_id} FAILED after {ms:.0f} ms: the database did not answer ({type(e).__name__})")
        log_json({"customer_id": customer_id, "source": "error", "latency_ms": round(ms, 1), "event": "read"})
        raise HTTPException(502, f"the database did not answer: {type(e).__name__}")
    t1 = time.perf_counter()
    churn = risk(booster, p)
    seg = segment(p, churn)
    t2 = time.perf_counter()

    timings = {"profile": round((t1 - t0) * 1000, 1), "model": round((t2 - t1) * 1000, 2),
               "total": round((t2 - t0) * 1000, 1)}
    metrics.record(timings["total"], cache_hit=source == "cache",
                   recent={"customer_id": customer_id, "ms": timings["total"], "source": source,
                           "churn_risk": round(churn, 3), "segment": seg})
    log_json({"customer_id": customer_id, "source": "hit" if source == "cache" else "miss",
              "latency_ms": timings["total"], "from": source, "segment": seg, "model": MODEL, "event": "read"})
    if shadow_booster is not None:   # after the answer is ready: the shadow never changes it
        score_in_the_shadow(customer_id, p, churn, seg)
    return {"customer_id": customer_id, "churn_risk": round(churn, 3), "segment": seg,
            "profile_source": source, "timings_ms": timings, "name": p["name"], "district": p["district"],
            "action": ACTIONS[seg], "model": MODEL, "profile": p}


class Event(BaseModel):
    type: str
    customer_id: str
    order_id: str | None = None
    placed_at: str | None = None


def refresh_for(e, via):
    """order.placed: refresh that customer's profile now. Raises db.NotFound or psycopg.Error."""
    t0 = time.perf_counter()
    try:
        p = profile.refresh(e.customer_id)
    except (db.NotFound, psycopg.Error) as err:
        events["failed"] += 1
        log(f"event {e.type} {e.order_id} {e.customer_id} ({via}) FAILED: {type(err).__name__}")
        raise
    ms = round((time.perf_counter() - t0) * 1000, 2)
    events["refreshed"] += 1
    events["last"] = {"at": time.strftime("%H:%M:%S"), "type": e.type, "customer_id": e.customer_id,
                      "order_id": e.order_id, "ms": ms, "last_order_at": p["last_order_at"], "via": via}
    events["recent"] = events["recent"][-49:] + [events["last"]]   # the last 50, for the notebook
    log_json({"customer_id": e.customer_id, "event": e.type, "order_id": e.order_id, "latency_ms": ms,
              "action": "profile refreshed", "via": via})
    return p, ms


@app.post("/events")
def event(e: Event):
    """An event from another service. order.placed: refresh that customer's profile now.
    Other types: accepted and ignored (a new kind of event must never break churn)."""
    events["received"] += 1
    if e.type != "order.placed" or PROFILE_STORE == "snapshot":   # the cloud churn: profiles are the snapshot's
        why = "churn does not use this event" if e.type != "order.placed" else "profiles come from the snapshot"
        return JSONResponse({"type": e.type, "action": f"ignored: {why}"}, status_code=202)
    try:
        p, ms = refresh_for(e, "POST /events")
    except db.NotFound:
        raise HTTPException(404, f"no customer {e.customer_id}")
    except psycopg.Error:
        raise HTTPException(502, "the database did not answer")
    return {"type": e.type, "customer_id": e.customer_id, "action": "profile refreshed",
            "last_order_at": p["last_order_at"], "timings_ms": {"refresh": ms}}


def committed(order_id):
    """Is this order in the database yet? (one lookup by primary key, well under a millisecond)"""
    with db.connection() as conn:
        return conn.execute("SELECT 1 FROM orders WHERE order_id = %s", (order_id,)).fetchone() is not None


def listen_to_queue():
    """Take the order.placed events shop left in q:churn, oldest first, one at a time (session 4).
    Taken is not done: BLMOVE puts the event in q:churn:taken, and it leaves only once the profile is
    refreshed. churn is the only reader of this list, so at start it puts back whatever it held when it
    stopped. The database does not answer: the event goes back at the head of the line, try again in 1 s.
    shop queues before it commits, so an event can arrive a few ms before its order is visible: wait for it."""
    q = redis.Redis.from_url(QUEUE_URL, decode_responses=True, socket_timeout=5, socket_connect_timeout=2)
    early = {}   # event -> when we first saw it before its order was committed
    while True:
        try:
            while q.lmove(TAKEN_Q, CHURN_Q, "LEFT", "RIGHT"):   # what we held: back at the head of the line
                pass
            break
        except redis.RedisError:
            time.sleep(2)
    while True:
        try:
            queue_status.update(ok=True, detail=f"{q.llen(CHURN_Q)} order.placed waiting in q:churn, "
                                                f"{events['from_queue']} taken from the queue")
            raw = q.blmove(CHURN_Q, TAKEN_Q, 1, "RIGHT", "LEFT")
            if raw is None:
                continue
            e = Event(**json.loads(raw))
            try:
                if e.order_id and not committed(e.order_id):
                    # shop queues the event just BEFORE its commit: the row may not be visible yet. Wait for
                    # it (a few ms); after 5 s the transaction must have rolled back: no order, no refresh.
                    first = early.setdefault(raw, time.monotonic())
                    if time.monotonic() - first < 5:
                        q.rpush(CHURN_Q, raw)                # first in line again
                        q.lrem(TAKEN_Q, 1, raw)
                        time.sleep(0.02)
                        continue
                    log(f"event {e.type} {e.order_id}: the order was never committed, event dropped")
                else:
                    events["received"] += 1
                    refresh_for(e, "queue")
                    events["from_queue"] += 1
            except db.NotFound:
                pass                                         # no such customer: retrying won't help, drop it
            except psycopg.Error:
                q.rpush(CHURN_Q, raw)                        # the database is away: first in line again
                q.lrem(TAKEN_Q, 1, raw)
                time.sleep(1)
                continue
            early.pop(raw, None)
            q.lrem(TAKEN_Q, 1, raw)
        except redis.RedisError as err:
            queue_status.update(ok=False, detail=f"down: {type(err).__name__}")
            time.sleep(1)


if PROFILE_STORE != "snapshot":   # in the cloud there is no queue: the profiles are the snapshot's
    threading.Thread(target=listen_to_queue, daemon=True).start()
