"""Rebuild the whole profile store from the database: the profile query once per customer.

    docker compose exec churn python build_profiles.py

2,000 customers = 2,000 analytical queries, 16 at a time, on the SAME database the checkout writes
to. A few seconds, and while it runs the checkout waits longer (the notebook measures how much).
After a Redis restart, the snapshot in the bucket (warm_profiles.py) refills the store without
touching the database.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import db
from profile import TTL_SECONDS, key, store

WORKERS = 16


def build_one(customer_id, tries=2):
    """Run one customer's profile query and store the profile. Return True if it is stored."""
    for attempt in range(1, tries + 1):
        try:
            profile = db.fetch_profile(customer_id)
            store.set(key(customer_id), json.dumps(profile), ex=TTL_SECONDS)
            return True
        except Exception as e:  # one failing customer must not stop the job: report it, try once more, go on
            db.log(f"{customer_id}: not stored ({e}), attempt {attempt} of {tries}")
    return False


def main():
    ids = db.list_customer_ids()
    start = time.perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        stored = sum(pool.map(build_one, ids))
    seconds = time.perf_counter() - start
    print(f"{stored} of {len(ids)} profiles written to Redis in {seconds:.2f} s "
          f"({len(ids)} profile queries on the database, {WORKERS} at a time)")
    print(f"keys in Redis now: {store.dbsize()}")


if __name__ == "__main__":
    main()
