"""The warmer (Netflix's Populator): snapshot in the bucket -> Redis, adding keys only if missing.

Run it:  docker compose exec churn python warm_profiles.py
        docker compose exec churn python warm_profiles.py --overwrite   (the WRONG way, to watch Ines)

It never touches the database: one file from the bucket, then Redis. A profile keeps the time-to-live
it had left. It was built from the database at "built_at"; a snapshot does not make it younger.
Too old: not written.
"""
import json
import sys
import time
from datetime import datetime

from bucket import BUCKET, download_json, latest_snapshot
from profile import TTL_SECONDS, key, store


def seconds_left(profile):
    age = (datetime.now() - datetime.fromisoformat(profile["built_at"])).total_seconds()
    return int(TTL_SECONDS - age)


def main():
    start = time.perf_counter()
    overwrite = "--overwrite" in sys.argv
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    name = names[0] if names else latest_snapshot()
    if name is None:
        raise SystemExit(f"no snapshot in the bucket {BUCKET} yet: run dump_profiles.py first")
    snapshot = download_json(name)
    print(f"{BUCKET}/{name}: {snapshot['count']} profiles, dumped at {snapshot['dumped_at']}")

    written, kept, too_old = 0, 0, 0
    for customer_id, profile in snapshot["profiles"].items():
        ttl = seconds_left(profile)
        if ttl <= 0:
            too_old += 1                       # it would have expired by now: the next lookup runs the query
            continue
        done = store.set(key(customer_id), json.dumps(profile), ex=ttl, nx=not overwrite)
        if done:
            written += 1
        else:
            kept += 1                          # already in Redis, maybe fresher than the snapshot: keep it

    seconds = time.perf_counter() - start
    print(f"{written} profiles written, {kept} kept (already in Redis), {too_old} too old, in {seconds:.2f} s"
          + ("   [--overwrite: NX switched OFF, the snapshot wins]" if overwrite else ""))
    print(f"keys in Redis now: {store.dbsize()}")


if __name__ == "__main__":
    main()
