"""apology: the API and the dashboard of the late-delivery apology (http://localhost:8007).

  GET  /                  the dashboard (static/index.html): the SLI, the funnel, the caps, the drills
  GET  /api/summary       everything the dashboard shows, for the current run of the city
  GET  /api/report        the numbers for docs/DECISIONS.md: false "late" calls per threshold and predictor
  GET  /health  /metrics  for the Control Room's System panel (HUB_EXTRA_SERVICES)
  Drills (docs/OPERATIONS.md):
  POST /admin/drill      {"eta_inflate": 2, "for_s": 60}    every ETA x2 for 60 s: a broken/stale input
  POST /admin/crash      {"where": "worker_after_commit" | "relay_after_send", "times": 1}
  POST /admin/duplicate  push the last "turned late" job again (a duplicate event)
  POST /admin/replay_dead   put the dead letters back in line
The work itself is done by three other processes of the same image: watch.py, worker.py, relay.py.
"""
import json
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import config
import store
from metrics import metrics
from store import r

HERE = Path(__file__).parent
app = FastAPI(title="Popote apology: say sorry before she asks")
store.ensure_schema()


def q(sql, args=()):
    with store.pool().connection() as c:
        return c.execute(sql, args).fetchall()


def processes():
    rows = []
    for key in sorted(r.scan_iter("apology:hb:*")):
        hb = json.loads(r.get(key) or "{}")
        age = time.time() - hb.get("t", 0)
        rows.append({"name": key.split(":", 2)[2], "ok": age < 6, "age_s": round(age, 1), "detail": hb.get("detail", "")})
    return rows


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health():
    return {"ok": True, "service": "apology", "version": "1.0", "where": "laptop",
            "trigger_min": config.LATE_TRIGGER_MIN, "voucher_min": config.VOUCHER_LATE_MIN}


@app.get("/metrics")
def get_metrics():
    t0 = time.perf_counter()
    deps = [{"name": p["name"], "ok": p["ok"], "detail": p["detail"]} for p in processes()]
    try:
        depth, dead = r.llen(store.Q_JOBS), r.llen(store.Q_DEAD)
        deps.append({"name": "queue", "ok": dead == 0, "detail": f"{depth} waiting, {dead} dead letters"})
    except Exception as e:
        deps.append({"name": "queue", "ok": False, "detail": f"down: {type(e).__name__}"})
    try:
        lag = q("SELECT coalesce(max(extract(epoch FROM now() - created_at)), 0) AS lag FROM apology.outbox"
                " WHERE sent_at IS NULL AND dropped_at IS NULL")[0]["lag"]
        deps.append({"name": "outbox", "ok": lag < 30, "detail": f"oldest unsent message: {lag:.0f} s"})
    except Exception as e:
        deps.append({"name": "db", "ok": False, "detail": f"down: {type(e).__name__}"})
    metrics.record((time.perf_counter() - t0) * 1000)
    return metrics.snapshot(deps=deps)


@app.get("/api/summary")
def summary(run: str | None = None):
    run_id = run or store.current_run() or ""
    watch = r.hgetall(store.WATCH)
    day = int(r.hget(store.RUN, "day_index") or 0)
    like = f"{run_id}:%"
    gestures = q("SELECT stage, grp, action, count(*) AS n, coalesce(sum(voucher_eur), 0) AS eur,"
                 " count(*) FILTER (WHERE risk_unknown) AS risk_unknown FROM apology.gestures WHERE run_id = %s"
                 " GROUP BY 1, 2, 3 ORDER BY 1, 2, 3", (run_id,))
    outbox = q("SELECT kind, count(*) FILTER (WHERE sent_at IS NOT NULL) AS sent,"
               " count(*) FILTER (WHERE dropped_at IS NOT NULL) AS dropped,"
               " count(*) FILTER (WHERE sent_at IS NULL AND dropped_at IS NULL) AS pending,"
               " count(*) FILTER (WHERE duplicate) AS refused_by_notify,"
               " count(*) FILTER (WHERE channel = 'stream') AS by_stream,"
               " coalesce(max(extract(epoch FROM now() - created_at)) FILTER"
               "   (WHERE sent_at IS NULL AND dropped_at IS NULL), 0) AS oldest_pending_s"
               " FROM apology.outbox WHERE order_key LIKE %s GROUP BY kind", (like,))
    sli = q("SELECT count(*) AS n,"
            " percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM sent_at - detected_at)) AS p50,"
            " percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM sent_at - detected_at)) AS p95,"
            " avg((extract(epoch FROM sent_at - detected_at) <= %s)::int) AS within_slo"
            " FROM apology.outbox WHERE kind = 'message' AND sent_at IS NOT NULL AND order_key LIKE %s",
            (config.real_s(2), like))[0]
    quality = q("SELECT count(*) AS delivered, avg((actual_late_min > 0)::int) AS late_share,"
                " count(*) FILTER (WHERE actual_late_min >= %s) AS late_trigger,"
                " count(*) FILTER (WHERE actual_late_min >= %s) AS late_voucher,"
                " count(*) FILTER (WHERE called) AS called,"
                " count(*) FILTER (WHERE called AND actual_late_min > 0) AS called_late,"
                " count(*) FILTER (WHERE called AND actual_late_min <= 0) AS called_on_time,"
                " count(*) FILTER (WHERE called AND actual_late_min >= %s) AS called_late_trigger,"
                " count(*) FILTER (WHERE called AND eta_inflate_at_call > 1) AS called_in_drill"
                " FROM apology.deliveries WHERE run_id = %s",
                (config.LATE_TRIGGER_MIN, config.VOUCHER_LATE_MIN, config.LATE_TRIGGER_MIN, run_id))[0]
    lead = q("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM d.recorded_at - o.sent_at)) AS p50"
             " FROM apology.outbox o JOIN apology.deliveries d ON d.order_key = o.order_key"
             " WHERE o.kind = 'message' AND o.sent_at IS NOT NULL AND o.order_key LIKE %s", (like,))[0]["p50"]
    today = q("SELECT coalesce(sum(voucher_eur), 0) AS eur, count(*) AS n FROM apology.gestures"
              " WHERE run_id = %s AND sim_day = %s AND action = 'voucher'", (run_id, day))[0]
    models = q("SELECT coalesce(model_version, '(not asked / unknown)') AS model, count(*) AS asked,"
               " count(*) FILTER (WHERE action = 'voucher') AS vouchers, avg(churn_risk) AS mean_risk"
               " FROM apology.gestures WHERE run_id = %s AND stage = 'delivered' AND grp = 'treated'"
               " GROUP BY 1 ORDER BY 1", (run_id,))
    recent = q("SELECT g.order_id, g.customer_id, g.stage, g.grp, g.action, g.reason, g.churn_risk, g.model_version,"
               " g.voucher_eur, g.predicted_late_min, g.actual_late_min, to_char(g.decided_at, 'HH24:MI:SS') AS at,"
               " o.sent_at IS NOT NULL AS sent, o.drop_reason, o.channel"
               " FROM apology.gestures g LEFT JOIN apology.outbox o ON o.key = g.order_key || ':' || g.stage"
               " WHERE g.run_id = %s ORDER BY g.decided_at DESC LIMIT 25", (run_id,))
    counters = r.hgetall(store.COUNTERS)
    return {
        "run_id": run_id, "clock": watch.get("clock"), "day": watch.get("day"), "day_index": day,
        "watch": watch, "processes": processes(), "knobs": config.knobs(),
        "drill": {"eta_inflate": r.get("apology:drill:eta_inflate"), "eta_inflate_ttl_s": r.ttl("apology:drill:eta_inflate"),
                  "crash": {w: r.get(f"apology:crash:{w}") for w in ("worker_after_commit", "relay_after_send")}},
        "queue": {"waiting": r.llen(store.Q_JOBS), "processing": r.llen(store.Q_PROC),
                  "retry": r.zcard(store.Q_RETRY), "dead": r.llen(store.Q_DEAD)},
        "counters": counters, "gestures": gestures, "outbox": outbox,
        "sli": {"n": sli["n"], "p50_s": sli["p50"], "p95_s": sli["p95"], "within_slo": sli["within_slo"],
                "slo_s": config.real_s(2), "slo_popote_min": 2},
        "lead_s": lead, "quality": quality,
        "vouchers_today": {"eur": today["eur"], "n": today["n"], "budget_eur": config.VOUCHER_BUDGET_EUR_PER_DAY},
        "models": models, "recent": recent,
        "events": [json.loads(e) for e in r.lrange(store.EVENTS, 0, 39)],
    }


@app.get("/api/report")
def report(run: str = "all"):
    """False "late" calls on the history we recorded: for each threshold and predictor, how many orders
    would get a message, and how many of those were really late. (A threshold fires when the worst
    prediction ever made for the order reached it: that is when the watcher's first crossing happens.)"""
    where, args = ("", ()) if run == "all" else (" WHERE run_id = %s", (run,))
    base = q("SELECT count(*) AS orders, count(*) FILTER (WHERE actual_late_min > 0) AS late,"
             " count(*) FILTER (WHERE actual_late_min >= 5) AS late5, count(*) FILTER (WHERE actual_late_min >= 10) AS late10,"
             " count(*) FILTER (WHERE actual_late_min >= 15) AS late15 FROM apology.deliveries"
             " WHERE max_predicted_late_min IS NOT NULL"
             + where.replace("WHERE", "AND"), args)[0]
    rows = []
    for col, name in (("max_predicted_late_min", "p90 (route's ETA)"), ("max_predicted_p50", "p50 (median ride)")):
        for t in (0, 3, 5, 8, 10, 15):
            x = q(f"SELECT count(*) FILTER (WHERE {col} >= %s) AS called,"
                  f" count(*) FILTER (WHERE {col} >= %s AND actual_late_min > 0) AS right_late,"
                  f" count(*) FILTER (WHERE {col} >= %s AND actual_late_min <= 0) AS on_time,"
                  f" count(*) FILTER (WHERE {col} >= %s AND actual_late_min >= 5) AS right_5,"
                  f" count(*) FILTER (WHERE actual_late_min >= 5 AND {col} >= %s) AS caught_5"
                  " FROM apology.deliveries WHERE max_predicted_late_min IS NOT NULL" + where.replace("WHERE", "AND"),
                  (t, t, t, t, t) + args)[0]
            rows.append({"predictor": name, "threshold_min": t, "messages_per_100_orders":
                         round(100 * x["called"] / base["orders"], 1) if base["orders"] else None,
                         "precision_late": round(x["right_late"] / x["called"], 3) if x["called"] else None,
                         "false_late_share": round(x["on_time"] / x["called"], 3) if x["called"] else None,
                         "recall_late5": round(x["caught_5"] / base["late5"], 3) if base["late5"] else None,
                         **x})
    return {"orders": base, "thresholds": rows,
            "note": "orders the watcher saw before delivery; predictions without any drill factor; precision = called and really late"}


class Drill(BaseModel):
    eta_inflate: float = Field(1.0, ge=0.1, le=10)
    for_s: int = Field(60, ge=1, le=3600)


@app.post("/admin/drill")
def drill(d: Drill):
    if d.eta_inflate == 1:
        r.delete("apology:drill:eta_inflate")
        return {"eta_inflate": 1, "detail": "drill off"}
    r.set("apology:drill:eta_inflate", d.eta_inflate, ex=d.for_s)
    return {"eta_inflate": d.eta_inflate, "for_s": d.for_s,
            "detail": f"every ETA x{d.eta_inflate:g} for {d.for_s} s ({config.popote_min(d.for_s):.0f} Popote min)"}


class Crash(BaseModel):
    where: str
    times: int = Field(1, ge=1, le=10)


@app.post("/admin/crash")
def crash(c: Crash):
    if c.where not in ("worker_after_commit", "relay_after_send"):
        raise HTTPException(422, "where: worker_after_commit or relay_after_send")
    r.set(f"apology:crash:{c.where}", c.times, ex=600)
    return {"armed": c.where, "times": c.times}


@app.post("/admin/duplicate")
def duplicate():
    """The same "turned late" event a second time (a sender that retried): it skips the 'emit once' mark on
    purpose, and the worker's primary key must still keep it to one gesture."""
    run_id = store.current_run() or ""
    last = q("SELECT order_key FROM apology.gestures WHERE run_id = %s AND stage = 'in_flight'"
             " ORDER BY decided_at DESC LIMIT 1", (run_id,))
    if not last:
        raise HTTPException(404, "no 'turned late' job decided yet in this run")
    key = last[0]["order_key"]
    call = r.get(f"apology:call:{key}")
    if not call:
        raise HTTPException(404, f"no job kept for {key}")
    job = {**json.loads(call), "id": f"in_flight:{key}", "stage": "in_flight", "order_key": key, "tries": 0,
           "duplicate_drill": True}
    r.lpush(store.Q_JOBS, json.dumps(job))
    store.count("duplicates_injected")
    return {"pushed_again": key}


@app.post("/admin/replay_dead")
def replay_dead():
    n = 0
    while raw := r.rpop(store.Q_DEAD):
        job = json.loads(raw)
        job.update(tries=0, reaped=0)
        r.lpush(store.Q_JOBS, json.dumps(job))
        n += 1
    return {"replayed": n}
