"""The relay: sends what the worker wrote in the outbox to notify, then marks it sent.

One message at a time, inside a short transaction that LOCKS its row (FOR UPDATE SKIP LOCKED): two relays
never send the same row, and a relay that dies mid-send leaves the row unsent (its lock goes with it), so
the next relay sends it again WITH THE SAME KEY, and notify answers "duplicate": she gets it once.

Before each send:
  time to live  a message about a late order is useless once the courier has rung: past `not_after`
                (her ETA at detection), or when the city says the order is already delivered, it is
                DROPPED, never sent late. Old runs of the city are dropped too.
  rate limit    at most MAX_SENDS_PER_S messages a second (a token bucket): a storm waits in the outbox.
notify down: try again after 1, 2, 4... up to 30 s (with jitter), until it answers or the TTL runs out.
"""
import random
import time

import httpx

import config
import store

notify = httpx.Client(base_url=config.NOTIFY, timeout=config.NOTIFY_TIMEOUT_S)
hub = httpx.Client(base_url=config.HUB, timeout=1.0)


class Bucket:
    """A token bucket: `rate` tokens a second, up to `rate` saved; one token per message."""

    def __init__(self, rate):
        self.rate, self.tokens, self.t = rate, rate, time.time()

    def take(self):
        now = time.time()
        self.tokens = min(self.rate, self.tokens + (now - self.t) * self.rate)
        self.t = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


def already_delivered(order_id):
    """Ask the city; if it cannot say (hub down), trust the TTL alone."""
    try:
        resp = hub.get(f"/api/sim/orders/{order_id}")
        return resp.status_code == 404 or resp.json().get("state") == "delivered"
    except (httpx.HTTPError, ValueError):
        return False


def send_one(conn, bucket, run_id):
    """Returns True if it found a row to work on."""
    with conn.transaction():
        cur = conn.cursor()
        cur.execute("SELECT *, extract(epoch FROM now() - created_at) AS waited_s FROM apology.outbox"
                    " WHERE sent_at IS NULL AND dropped_at IS NULL AND next_try_at <= now()"
                    " ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED")
        row = cur.fetchone()
        if row is None:
            return False
        why = None
        if row["not_after"] is not None and cur.execute("SELECT now() > %s AS late", (row["not_after"],)).fetchone()["late"]:
            why = "time to live passed: the courier is there by now"
        elif row["kind"] == "message" and not row["order_key"].startswith(f"{run_id}:"):
            why = "an order of an earlier run of the city"
        elif row["kind"] == "message" and already_delivered(row["order_id"]):
            why = "delivered before we could say sorry"
        if why:
            cur.execute("UPDATE apology.outbox SET dropped_at = now(), drop_reason = %s WHERE id = %s", (why, row["id"]))
            store.count("dropped_ttl")
            store.event("dropped", row, f"{row['order_id']} {row['kind']} not sent: {why}")
            return True
        if not bucket.take():
            raise RateLimited()
        try:
            resp = notify.post("/notify", json={"customer_id": row["customer_id"], "order_id": row["order_id"],
                                                "title": row["title"], "body": row["body"], "key": row["key"]})
            resp.raise_for_status()
            sent = resp.json()
        except (httpx.HTTPError, ValueError) as e:
            wait = min(2 ** row["attempts"], 30)
            cur.execute("UPDATE apology.outbox SET attempts = attempts + 1, last_error = %s,"
                        " next_try_at = now() + make_interval(secs => %s) WHERE id = %s",
                        (f"{type(e).__name__}: {e}"[:200], wait + random.uniform(0, wait / 2), row["id"]))
            store.count("send_failed")
            if row["attempts"] == 0:
                store.event("send_failed", row, f"{row['order_id']}: notify did not answer, trying again")
            return True
        store.crash_if("relay_after_send")     # drill: sent, not recorded -> the next relay sends it again
        cur.execute("UPDATE apology.outbox SET sent_at = now(), attempts = attempts + 1, notify_id = %s,"
                    " channel = %s, duplicate = %s WHERE id = %s",
                    (sent.get("id"), sent.get("channel"), sent.get("duplicate", False), row["id"]))
        store.count("sent_duplicate_refused" if sent.get("duplicate") else f"sent_{row['kind']}")
        store.event("sent", row, f"{row['order_id']} {row['kind']} sent by {sent.get('channel')}"
                                 + (" (notify: already sent, not twice)" if sent.get("duplicate") else "")
                                 + f" after {row['waited_s']:.1f} s")
        return True


class RateLimited(Exception):
    pass


def main():
    store.ensure_schema()
    bucket = Bucket(config.MAX_SENDS_PER_S)
    print(f"relay: ready, at most {config.MAX_SENDS_PER_S:g} messages a second", flush=True)
    while True:
        try:
            run_id = store.current_run() or ""
            with store.pool().connection() as conn:
                conn.autocommit = True
                busy = 0
                while busy < 200:            # drain, then breathe
                    if not send_one(conn, bucket, run_id):
                        break
                    busy += 1
            store.heartbeat("relay", f"{busy} handled in the last pass" if busy else "outbox empty")
            time.sleep(0.25 if busy == 0 else 0)
        except RateLimited:
            store.count("rate_limited")
            time.sleep(1 / max(config.MAX_SENDS_PER_S, 0.1))
        except Exception as e:                # the database is down: wait, try again
            store.heartbeat("relay", f"cannot read the outbox: {type(e).__name__}")
            print(f"relay loop failed: {type(e).__name__}: {e}", flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main()
