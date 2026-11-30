"""How `churn` reads the database (Postgres, the box `db`). You do not need to edit this file.

fetch_profile(customer_id) runs ONE analytical query: it reads every order of the customer, the
delivery of each one and her complaints, and sums them up into a PROFILE (the few numbers the churn
model needs). Analytical = it reads many rows to compute a summary. The checkout (`shop`) writes
the same tables, one order at a time: both share the same database, so every profile query takes
a little of the checkout's machine.

The world's "today" (Fri 6 Nov 2026, world/data/customers.json) is the day the ages are counted from.
"""
import os
import sys
import threading
from datetime import datetime

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

sys.path.insert(0, os.environ.get("WORLD_DIR", "/world"))
from data_access import load  # noqa: E402  (lives in /world)
from metrics import log  # noqa: E402,F401  (profile.py and build_profiles.py use db.log)

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://popote:popote-local-only@db:5432/popote")
TODAY = datetime.fromisoformat(load("customers.json")["today"]).date()   # the world's today (6 Nov 2026)
# A pool: a few connections opened once and reused (opening one costs more than a small query).
# Opened at the first query only: a job that never queries (the warmer) never connects.
pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=int(os.environ.get("DB_POOL", 16)), open=False,
                      kwargs={"row_factory": dict_row, "autocommit": True})
opening = threading.Lock()


def connection(**kwargs):
    if pool.closed:
        with opening:
            if pool.closed:
                pool.open()
    return pool.connection(**kwargs)

# The profile of ONE customer, in one query. %(id)s is her id, %(today)s the world's today.
PROFILE_SQL = """
WITH her_orders AS (                       -- every order she ever placed, with how late it came
    SELECT o.order_id, o.placed_at, o.total_eur,
           %(today)s::date - o.placed_at::date                        AS age_days,
           coalesce(greatest(d.delivered_min - d.promised_min, 0), 0) AS late_min
    FROM orders o LEFT JOIN deliveries d ON d.order_id = o.order_id
    WHERE o.customer_id = %(id)s
),
last5 AS (SELECT late_min FROM her_orders ORDER BY placed_at DESC, order_id DESC LIMIT 5),
her_tickets AS (SELECT %(today)s::date - opened_at AS age_days FROM tickets WHERE customer_id = %(id)s)
SELECT c.customer_id, c.first_name, c.last_name, c.district, c.store_id,
       c.usual_delivery_min                                                     AS delivery_minutes,
       %(today)s::date - c.signup_date                                          AS tenure_days,
       (SELECT to_char(max(placed_at), 'YYYY-MM-DD"T"HH24:MI') FROM her_orders)   AS last_order_at,
       (SELECT coalesce(min(age_days), 999) FROM her_orders)                      AS recency_days,
       (SELECT count(*) FILTER (WHERE age_days < 30) FROM her_orders)             AS orders_30d,
       (SELECT count(*) FILTER (WHERE age_days < 90) FROM her_orders)             AS orders_90d,
       (SELECT count(*) FILTER (WHERE age_days < 365) FROM her_orders)            AS orders_365d,
       (SELECT coalesce(sum(total_eur::float8) FILTER (WHERE age_days < 365), 0)
        FROM her_orders)                                                        AS basket_eur_365d,
       (SELECT count(*) FILTER (WHERE age_days < 90 AND late_min > 10) FROM her_orders) AS late_90d,
       (SELECT coalesce(sum(late_min), 0) FROM last5)                             AS delay_last5_min,
       (SELECT count(*) FROM last5)                                               AS n_last5,
       (SELECT count(*) FILTER (WHERE age_days < 90) FROM her_tickets)            AS complaints_90d,
       (SELECT coalesce(min(age_days), 999) FROM her_tickets)                     AS days_since_complaint
FROM customers c
WHERE c.customer_id = %(id)s
"""


class NotFound(Exception):
    pass


def fetch_profile(customer_id):
    """One analytical query -> one profile (a small dict that can be stored as JSON)."""
    with connection() as conn:
        row = conn.execute(PROFILE_SQL, {"id": customer_id, "today": TODAY}).fetchone()
    if row is None:
        raise NotFound(customer_id)
    profile = {"customer_id": row["customer_id"], "name": f"{row['first_name']} {row['last_name']}",
               "first_name": row["first_name"], "district": row["district"], "store_id": row["store_id"],
               "last_order_at": row["last_order_at"]}
    for k in ("recency_days", "orders_30d", "orders_90d", "orders_365d", "tenure_days", "complaints_90d",
              "days_since_complaint"):
        profile[k] = int(row[k])
    # the averages: the same divisions and roundings as world/features.py (the model was trained on them)
    n365, n90, n5 = profile["orders_365d"], profile["orders_90d"], int(row["n_last5"])
    profile["avg_basket_eur"] = round(float(row["basket_eur_365d"]) / n365, 2) if n365 else 0.0
    profile["late_share_90d"] = round(int(row["late_90d"]) / n90, 3) if n90 else 0.0
    profile["avg_delay_last5_min"] = round(int(row["delay_last5_min"]) / n5, 1) if n5 else 0.0
    profile["delivery_minutes"] = float(row["delivery_minutes"])
    profile["built_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")   # the time-to-live counts from here
    return profile


def list_customer_ids():
    with connection() as conn:
        return [r["customer_id"] for r in conn.execute("SELECT customer_id FROM customers ORDER BY 1")]


def status():
    """For the System panel: is the database there, and how big is it? (a dep row under churn)"""
    with connection(timeout=1) as conn:
        r = conn.execute("SELECT (SELECT count(*) FROM orders) AS orders, "
                         "pg_size_pretty(pg_database_size(current_database())) AS size").fetchone()
    return f"{r['orders']} orders, {r['size']}"
