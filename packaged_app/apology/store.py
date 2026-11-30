"""Where the apology's data lives, and the small moves every process shares.

Postgres (db, the truth, survives a restart; `down -v` deletes it), schema `apology`:
  deliveries   every order the watcher saw delivered: how late it really was, what we had predicted.
               The ground truth for "false late" (we called it late, it was not).
  gestures     one row per order and stage (in_flight, delivered): the decision, why, the risk and the
               model version it rested on. PRIMARY KEY (order_key, stage) = the idempotency key: the same
               job twice writes one row, so one gesture.
  outbox       the messages to send, written IN THE SAME TRANSACTION as their gesture. The relay sends
               them; a relay that dies between "sent" and "recorded" sends again with the same key, and
               notify refuses the second one.

Redis "queue" (a second Redis, noeviction, append-only file): the jobs between the watcher and the worker.
  apology:q:jobs        waiting jobs (LPUSH new ones, workers take from the right: first in, first out)
  apology:q:processing  taken, not finished (a lease: LEASE_S seconds, then the reaper puts it back)
  apology:q:retry       sorted set: jobs waiting for their next try (the database was down...)
  apology:q:dead        dead letters: gave up, with the reason; replayed from the dashboard
  apology:seen:<stage>:<order_key>   "already emitted": the watcher emits each stage once per order
"""
import json
import os
import random
import time

import psycopg
import redis
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import config

Q_JOBS, Q_PROC, Q_TAKEN, Q_RETRY, Q_DEAD = ("apology:q:jobs", "apology:q:processing", "apology:q:taken_at",
                                            "apology:q:retry", "apology:q:dead")
COUNTERS, EVENTS, RUN, WATCH = "apology:counters", "apology:events", "apology:run", "apology:watch"
SEEN_TTL_S = 3 * 24 * 3600

r = redis.Redis.from_url(config.QUEUE_URL, decode_responses=True, socket_connect_timeout=2, socket_timeout=5,
                         health_check_interval=10)
_pool = None


def pool():
    global _pool
    if _pool is None:
        _pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=int(os.environ.get("DB_POOL", 4)),
                               kwargs={"row_factory": dict_row, "autocommit": False}, open=True, timeout=5)
    return _pool


SCHEMA = """
CREATE SCHEMA IF NOT EXISTS apology;
CREATE TABLE IF NOT EXISTS apology.deliveries (
    order_key text PRIMARY KEY,
    run_id text NOT NULL, order_id text NOT NULL, customer_id text NOT NULL, sim_day int,
    delivered_clock text, took_min real NOT NULL, actual_late_min real NOT NULL,
    max_predicted_late_min real,           -- the worst lateness route's ETA (p90) ever predicted for it
    max_predicted_p50 real,                -- the same with the median ride (map x 1.31)
    called boolean NOT NULL,               -- did the watcher call it late (and emit the job)?
    predicted_late_at_call real,           -- what it predicted at that moment
    eta_inflate_at_call real,              -- 1.0, or the drill's factor (a broken ETA input)
    recorded_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS apology.gestures (
    order_key text NOT NULL,
    stage text NOT NULL CHECK (stage IN ('in_flight', 'delivered')),
    run_id text, order_id text, customer_id text, sim_day int,
    grp text NOT NULL CHECK (grp IN ('held_out', 'treated')),
    action text NOT NULL CHECK (action IN ('nothing', 'message', 'voucher')),
    reason text,
    churn_risk real, segment text, spend_90d real, model_version text, risk_unknown boolean,
    voucher_eur real NOT NULL DEFAULT 0,
    predicted_late_min real, actual_late_min real,
    detected_at timestamptz,               -- when the watcher emitted the job (the SLI starts here)
    decided_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (order_key, stage));
CREATE TABLE IF NOT EXISTS apology.outbox (
    id bigserial PRIMARY KEY,
    key text NOT NULL UNIQUE,              -- the idempotency key notify sees: <order_key>:<stage>
    order_key text NOT NULL, kind text NOT NULL,
    customer_id text NOT NULL, order_id text NOT NULL, title text NOT NULL, body text NOT NULL,
    detected_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
    not_after timestamptz,                 -- the time to live: after it, the message is useless
    next_try_at timestamptz NOT NULL DEFAULT now(), attempts int NOT NULL DEFAULT 0, last_error text,
    sent_at timestamptz, notify_id int, channel text, duplicate boolean,
    dropped_at timestamptz, drop_reason text);
CREATE INDEX IF NOT EXISTS outbox_pending ON apology.outbox (next_try_at)
    WHERE sent_at IS NULL AND dropped_at IS NULL;
CREATE INDEX IF NOT EXISTS gestures_customer ON apology.gestures (customer_id, run_id);
"""


def ensure_schema():
    """Create the tables if missing. Four processes start at once: an advisory lock lets one at a time in."""
    for attempt in range(60):
        try:
            with psycopg.connect(config.DATABASE_URL, autocommit=True) as c:
                c.execute("SELECT pg_advisory_lock(424242)")
                try:
                    c.execute(SCHEMA)
                finally:
                    c.execute("SELECT pg_advisory_unlock(424242)")
            return
        except psycopg.OperationalError as e:
            print(f"waiting for the database ({e.__class__.__name__}), try {attempt + 1}", flush=True)
            time.sleep(2)
    raise SystemExit("the database never answered")


# ---------- the queue ----------
EMIT_ONCE = r.register_script("""
if redis.call('SET', KEYS[1], '1', 'NX', 'EX', ARGV[1]) then
  redis.call('LPUSH', KEYS[2], ARGV[2])
  redis.call('HINCRBY', KEYS[3], ARGV[3], 1)
  return 1
end
return 0
""")


def seen_key(stage, order_key):
    return f"apology:seen:{stage}:{order_key}"


def emit_once(stage, order_key, job):
    """Put the job in line, once per order and stage, in ONE atomic step (mark + push): never twice, and
    never "marked but not pushed" if the watcher dies in between."""
    job = {**job, "id": f"{stage}:{order_key}", "stage": stage, "order_key": order_key, "tries": 0}
    return bool(EMIT_ONCE(keys=[seen_key(stage, order_key), Q_JOBS, COUNTERS],
                          args=[SEEN_TTL_S, json.dumps(job), f"emitted_{stage}"]))


def take_job(block_s=1):
    raw = r.blmove(Q_JOBS, Q_PROC, block_s, "RIGHT", "LEFT")
    if raw:
        r.hset(Q_TAKEN, raw, time.time())
    return raw


def finish(raw):
    r.lrem(Q_PROC, 1, raw)
    r.hdel(Q_TAKEN, raw)


def retry_or_dead(raw, error):
    """A hard failure (the database did not answer): wait longer each time (with jitter), then a dead letter."""
    job = json.loads(raw)
    job["tries"] = job.get("tries", 0) + 1
    job["last_error"] = error
    if job["tries"] >= config.MAX_TRIES:
        job["why"], job["dead_at"] = f"gave up after {job['tries']} tries: {error}", time.time()
        r.lpush(Q_DEAD, json.dumps(job))
        count("dead_letters")
        event("dead_letter", job, job["why"])
    else:
        wait = min(2 ** job["tries"], 60)
        r.zadd(Q_RETRY, {json.dumps(job): time.time() + wait + random.uniform(0, wait / 2)})
        count("retries")
    finish(raw)


def housekeeping():
    """Move due retries back in line; put back the jobs whose lease ran out (their worker died).
    Several workers may run it at once: LREM / ZREM let only one of them move a given job."""
    now = time.time()
    taken = r.hgetall(Q_TAKEN)
    for raw in r.lrange(Q_PROC, 0, -1):     # taken by a worker that died before writing when (rare)
        if raw not in taken:
            r.hsetnx(Q_TAKEN, raw, now)
    for raw in r.zrangebyscore(Q_RETRY, 0, now, start=0, num=50):
        if r.zrem(Q_RETRY, raw):
            r.lpush(Q_JOBS, raw)
    for raw, taken in r.hgetall(Q_TAKEN).items():
        if now - float(taken) > config.LEASE_S and r.lrem(Q_PROC, 1, raw):
            r.hdel(Q_TAKEN, raw)
            job = json.loads(raw)
            job["reaped"] = job.get("reaped", 0) + 1
            count("reaped")
            if job["reaped"] > 3:   # a job that kills its worker every time: park it, don't loop forever
                job["why"], job["dead_at"] = "its worker died 4 times on it", now
                r.lpush(Q_DEAD, json.dumps(job))
                count("dead_letters")
            else:
                r.rpush(Q_JOBS, json.dumps(job))   # the front of the line: it has waited long enough
                event("reaped", job, f"lease of {config.LEASE_S:.0f} s ran out: back in line")


# ---------- small shared things ----------
def count(name, n=1):
    try:
        r.hincrby(COUNTERS, name, n)
    except redis.RedisError:
        pass


def event(kind, job, detail):
    """A line for the dashboard's feed (the last 300)."""
    try:
        line = {"t": time.time(), "type": kind, "order_id": job.get("order_id"), "customer_id": job.get("customer_id"),
                "clock": job.get("clock"), "detail": detail}
        r.lpush(EVENTS, json.dumps(line))
        r.ltrim(EVENTS, 0, 299)
    except redis.RedisError:
        pass


def heartbeat(name, detail=""):
    try:
        r.set(f"apology:hb:{name}", json.dumps({"t": time.time(), "detail": detail}), ex=8)
    except redis.RedisError:
        pass


def crash_if(where):
    """The drill switch: POST /admin/crash {"where": ...} makes the next process that passes here die."""
    try:
        if int(r.get(f"apology:crash:{where}") or 0) > 0 and r.decr(f"apology:crash:{where}") >= 0:
            print(f"CRASH DRILL: dying at {where}", flush=True)
            count(f"crashed_{where}")
            os._exit(1)
    except redis.RedisError:
        pass


def current_run():
    return r.hget(RUN, "id")
