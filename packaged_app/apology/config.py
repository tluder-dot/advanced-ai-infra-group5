"""The late-delivery apology: every knob in one place (each can be set by an environment variable).

THE ONE DEFINITION OF LATE. Popote promises 30 minutes from the tap on "order" (world/sim.py PROMISED_MIN,
shop's promised_min, the history in customers.json). An order is LATE when it reaches the door more than
30 minutes after it was placed; "N minutes late" always means minutes past that 30-minute promise.
Two lines are drawn on that one definition (docs/DECISIONS.md, D1):
  - LATE_TRIGGER_MIN = 5: while the order is on its way, when route's ETA says it will be 5 minutes late or
    more, we send ONE honest message (from 5 minutes late, customers start to leave: 14.8% vs 9.7% on time);
  - VOUCHER_LATE_MIN = 15: after delivery, only if it really arrived 15 minutes late or more (23.8% leave),
    a voucher may follow, for the customers worth it. A voucher never rests on a prediction.
"""
import os


def _f(name, default):
    return float(os.environ.get(name, default))


SIM_SPEED = _f("SIM_SPEED", 15)          # Popote minutes per real minute (the hub's clock)
PROMISED_MIN = _f("PROMISED_MIN", 30)    # the promise every customer sees

LATE_TRIGGER_MIN = _f("LATE_TRIGGER_MIN", 5)     # predicted minutes late that trigger the honest message
VOUCHER_LATE_MIN = _f("VOUCHER_LATE_MIN", 15)    # minutes late, measured at the door, before any voucher
VOUCHER_EUR = _f("VOUCHER_EUR", 5)               # Popote's own amount for a late order (never more)
VOUCHER_MIN_RISK = _f("VOUCHER_MIN_RISK", 0.30)  # churn risk under this: the message is enough
VOUCHER_MIN_SPEND_90D = _f("VOUCHER_MIN_SPEND_90D", 60)   # EUR spent in 90 days: worth keeping
VOUCHER_BUDGET_EUR_PER_DAY = _f("VOUCHER_BUDGET_EUR_PER_DAY", 60)   # a HARD cap per Popote day
VOUCHER_COOLDOWN_DAYS = int(_f("VOUCHER_COOLDOWN_DAYS", 30))        # one voucher per customer per 30 days
HELD_OUT_PCT = int(_f("HELD_OUT_PCT", 20))       # one late order in five gets nothing: the comparison group

CHURN_TIMEOUT_S = _f("CHURN_TIMEOUT_S", 1.0)     # churn slower than this: "risk unknown", no voucher
ROUTE_TIMEOUT_S = _f("ROUTE_TIMEOUT_S", 1.5)
NOTIFY_TIMEOUT_S = _f("NOTIFY_TIMEOUT_S", 2.0)
WATCH_S = _f("WATCH_S", 2.0)                     # the watcher looks at every order every 2 real seconds
MAX_SENDS_PER_S = _f("MAX_SENDS_PER_S", 20)      # push rate limit (a storm waits in the outbox)
LEASE_S = _f("LEASE_S", 10)                      # a job taken and not done after 10 s goes back in line
MAX_TRIES = int(_f("MAX_TRIES", 8))              # hard failures (db down): 8 tries over ~4 min, then dead letter
VOUCHER_SEND_TTL_S = _f("VOUCHER_SEND_TTL_S", 24 * 3600)   # a voucher message may wait for notify up to a day

HUB = os.environ.get("HUB_URL", "http://hub:8000")
ROUTE = os.environ.get("ROUTE_URL", "http://route:8002")
CHURN = os.environ.get("CHURN_URL", "http://churn:8001")
NOTIFY = os.environ.get("NOTIFY_URL", "http://notify:8003")
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://popote:popote-local-only@db:5432/popote")
QUEUE_URL = os.environ.get("QUEUE_URL", "redis://queue:6379/0")


def popote_min(real_seconds):
    """Real seconds -> Popote minutes (x15: 4 real seconds are 1 Popote minute)."""
    return real_seconds * SIM_SPEED / 60


def real_s(popote_minutes):
    """Popote minutes -> real seconds."""
    return popote_minutes * 60 / SIM_SPEED


def knobs():
    return {k: v for k, v in globals().items() if k.isupper() and isinstance(v, (int, float))}
