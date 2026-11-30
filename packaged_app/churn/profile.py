"""Where `churn` gets a customer's profile: cache-aside with Redis and a time-to-live.

get_profile(customer_id) looks in Redis first ("cache", about 1 ms), and on a miss runs the profile
query on the database ("db": the analytical query of db.py) and keeps the answer in Redis for next
time. refresh(customer_id) is what an event does: run the query now and overwrite the copy in Redis.
You don't need to edit it today.
"""
import json
import os
import time

import redis

import db

store = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"), decode_responses=True,
                             socket_connect_timeout=1, socket_timeout=1)
TTL_SECONDS = 24 * 3600   # one day: a profile is rebuilt at least once a day, even without an event
SKIP_REDIS_SECONDS = 10   # after a Redis failure, don't even try it for 10 s
skip_until = 0.0


def key(customer_id):
    return f"profile:{customer_id}"


def ask_redis(command, *args, **kwargs):
    """Run one Redis command. If Redis is down, answer None and leave it alone for a while:
    a dead cache must not make us slower than no cache at all (finding a stopped box can take seconds)."""
    global skip_until
    if time.monotonic() < skip_until:
        return None
    try:
        return command(*args, **kwargs)
    except redis.RedisError as e:
        skip_until = time.monotonic() + SKIP_REDIS_SECONDS
        db.log(f"redis unavailable ({e}): going to the database for the next {SKIP_REDIS_SECONDS} s")
        return None


def get_profile(customer_id):
    # 1. Look aside, in the store, first.
    text = ask_redis(store.get, key(customer_id))
    if text is not None:
        return json.loads(text), "cache"
    # 2. A miss (or Redis is down): run the profile query on the database, then keep the answer.
    profile = db.fetch_profile(customer_id)
    ask_redis(store.set, key(customer_id), json.dumps(profile), ex=TTL_SECONDS)
    return profile, "db"


def refresh(customer_id):
    """An event says this customer changed: build her profile again and REPLACE the copy in Redis."""
    profile = db.fetch_profile(customer_id)
    ask_redis(store.set, key(customer_id), json.dumps(profile), ex=TTL_SECONDS)
    return profile
