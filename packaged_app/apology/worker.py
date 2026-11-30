"""The gesture worker: takes one job at a time, decides, writes the decision AND the message to send in ONE
database transaction (the outbox), then says "done". It never talks to the phone: the relay does.

  in_flight job (the order is on its way, predicted 5+ min late):
      held out (hash of the order, 1 in 5)  -> write "nothing" (the comparison group)
      otherwise                             -> write "message" + the honest message in the outbox
      (her churn risk is read and logged, with the model's version, but a message needs no risk:
       churn down = "risk unknown", and the message still goes)
  delivered job (an order we called late is at the door; how late it really was):
      held out                              -> nothing
      under 15 min late, risk unknown, low risk, low spend -> "nothing", with the reason
      otherwise, if the caps allow          -> "voucher" (5 EUR) + its message in the outbox

Twice the same job (a duplicate event, a worker that died after its commit): the second INSERT hits the
primary key (order_key, stage) and writes nothing: one gesture. Run several: --scale apology-worker=3.
"""
import json
import socket
import time

import httpx
import psycopg

import config
import decide
import store

NAME = f"worker-{socket.gethostname()[:6]}"
churn = httpx.Client(base_url=config.CHURN, timeout=config.CHURN_TIMEOUT_S)


def read_risk(customer_id):
    """Her churn risk, segment, spend and the model that scored her; None = "risk unknown"."""
    try:
        resp = churn.get(f"/customers/{customer_id}/risk")
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        pass
    store.count("risk_unknown")
    return None


def insert_gesture(cur, job, grp, action, reason, risk, voucher_eur=0.0, asked=True):
    """asked=False: churn was not asked (held out, or under the voucher line): risk_unknown stays empty."""
    profile = (risk or {}).get("profile", {})
    cur.execute(
        "INSERT INTO apology.gestures (order_key, stage, run_id, order_id, customer_id, sim_day, grp, action, reason,"
        " churn_risk, segment, spend_90d, model_version, risk_unknown, voucher_eur, predicted_late_min,"
        " actual_late_min, detected_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, to_timestamp(%s))"
        " ON CONFLICT (order_key, stage) DO NOTHING RETURNING order_key",
        (job["order_key"], job["stage"], job["run_id"], job["order_id"], job["customer_id"], job["sim_day"], grp,
         action, reason, risk["churn_risk"] if risk else None, risk["segment"] if risk else None,
         decide.spend_90d(profile) if risk else None, risk["model"] if risk else None,
         (risk is None) if asked else None, voucher_eur,
         job.get("predicted_late_min"), job.get("actual_late_min"), job["detected_ts"]))
    return cur.fetchone() is not None


def insert_outbox(cur, job, kind, title, body, not_after_ts):
    cur.execute(
        "INSERT INTO apology.outbox (key, order_key, kind, customer_id, order_id, title, body, detected_at, not_after)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s, to_timestamp(%s), to_timestamp(%s))",
        (f"{job['order_key']}:{job['stage']}", job["order_key"], kind, job["customer_id"], job["order_id"],
         title, body, job["detected_ts"], not_after_ts))


def in_flight(job, cur):
    grp = "held_out" if decide.held_out(job["order_key"]) else "treated"
    if grp == "held_out":
        return insert_gesture(cur, job, grp, "nothing", "held out: the comparison group", None,
                              asked=False), "held out"
    risk = read_risk(job["customer_id"])    # logged for the analysis; the message does not depend on it
    reason = "honest message: the order will be late" + ("" if risk else " (risk unknown: churn did not answer)")
    if not insert_gesture(cur, job, grp, "message", reason, risk):
        return False, "duplicate"
    title, body = decide.message_text(job["first_name"], job["predicted_late_min"])
    # Time to live: useless once the courier has rung. Her ETA, in real seconds from the detection.
    not_after = job["detected_ts"] + config.real_s(job["minutes_left"])
    insert_outbox(cur, job, "message", title, body, not_after)
    return True, f"message: about {job['predicted_late_min']:.0f} min late"


def delivered(job, cur):
    grp = "held_out" if decide.held_out(job["order_key"]) else "treated"
    if grp == "held_out":
        return insert_gesture(cur, job, grp, "nothing", "held out: the comparison group", None,
                              asked=False), "held out"
    late = job["actual_late_min"]
    asked = late >= config.VOUCHER_LATE_MIN          # under the voucher line, churn is not even asked
    risk = read_risk(job["customer_id"]) if asked else None
    ok, reason = decide.voucher_eligibility(late, risk)
    if ok:
        # The caps: one voucher grant at a time in the whole company (an advisory lock), so two workers
        # can never both spend the last 5 EUR of today's budget.
        cur.execute("SELECT pg_advisory_xact_lock(777)")
        cur.execute("SELECT coalesce(sum(voucher_eur), 0) AS spent FROM apology.gestures"
                    " WHERE run_id = %s AND sim_day = %s AND action = 'voucher'", (job["run_id"], job["sim_day"]))
        spent = cur.fetchone()["spent"]
        cur.execute("SELECT count(*) AS n FROM apology.gestures WHERE customer_id = %s AND run_id = %s"
                    " AND action = 'voucher' AND sim_day > %s", (job["customer_id"], job["run_id"],
                                                                 job["sim_day"] - config.VOUCHER_COOLDOWN_DAYS))
        allowed, why_not = decide.caps_allow(spent, cur.fetchone()["n"])
        if not allowed:
            ok, reason = False, why_not
            store.count("capped")
    if not ok:
        return insert_gesture(cur, job, grp, "nothing", reason, risk, asked=asked), f"no voucher: {reason}"
    if not insert_gesture(cur, job, grp, "voucher", reason, risk, config.VOUCHER_EUR):
        return False, "duplicate"
    title, body = decide.voucher_text(job["first_name"], late, config.VOUCHER_EUR)
    insert_outbox(cur, job, "voucher", title, body, job["detected_ts"] + config.VOUCHER_SEND_TTL_S)
    return True, f"voucher {config.VOUCHER_EUR:.0f} EUR: {reason}"


def handle(raw):
    job = json.loads(raw)
    try:
        with store.pool().connection() as conn:
            with conn.cursor() as cur:
                wrote, what = (in_flight if job["stage"] == "in_flight" else delivered)(job, cur)
            conn.commit()
    except (psycopg.Error, OSError) as e:     # the database is down or slow: try again later
        store.retry_or_dead(raw, f"{type(e).__name__}: {e}".strip()[:200])
        return
    store.crash_if("worker_after_commit")      # drill: recorded, not acknowledged -> the reaper re-queues it
    if wrote:
        store.count(f"decided_{job['stage']}")
        store.event("decided", job, f"{job['order_id']} {job['stage']}: {what}")
    else:
        store.count("duplicates_blocked")
        store.event("duplicate", job, f"{job['order_id']} {job['stage']}: already decided, nothing written twice")
    store.finish(raw)


def main():
    store.ensure_schema()
    print(f"{NAME}: ready", flush=True)
    last_house = 0.0
    while True:
        try:
            if time.time() - last_house > 2:
                store.housekeeping()
                last_house = time.time()
            store.heartbeat(NAME, "waiting for jobs")
            raw = store.take_job(block_s=1)
            if raw:
                handle(raw)
        except Exception as e:       # the queue's Redis is down: wait, try again
            print(f"{NAME} loop failed: {type(e).__name__}: {e}", flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main()
