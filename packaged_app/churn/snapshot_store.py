"""Profiles from a SNAPSHOT FILE instead of Redis: how churn runs on Cloud Run (session 7).

In Google Cloud there is no Redis box next to churn. Memorystore (managed Redis) would work with the same
code, but it bills every hour, even at 3 a.m. with nobody ordering. So in the cloud churn reads the
snapshot that dump_profiles.py writes every night (one JSON file, about 1 MB for 2,000 customers) from a
Cloud Storage bucket, mounted as a folder, keeps it in memory and answers from there.

    PROFILE_STORE=snapshot  SNAPSHOT_PATH=/bucket/profiles.json

get_profile(customer_id) has the same shape as profile.py's: (profile, "cache"). A customer missing from
the snapshot: run the profile query on the database if DATABASE_URL is set (on your laptop), else
"unknown customer". In the cloud we run no database: Cloud SQL (managed Postgres) would answer with the
same code and the same variable, and, like Memorystore, it bills while it runs, busy or not. The price of the
snapshot: the profiles are as old as the file, and the events (POST /events) change nothing.
"""
import json
import os
import time
from pathlib import Path

import db

SNAPSHOT_PATH = Path(os.environ.get("SNAPSHOT_PATH", "/bucket/profiles.json"))
ASK_DB = bool(os.environ.get("DATABASE_URL"))

started = time.perf_counter()
snapshot = json.loads(SNAPSHOT_PATH.read_text())
PROFILES = snapshot["profiles"]
LOADED_MS = round((time.perf_counter() - started) * 1000, 1)
db.log(f"snapshot {SNAPSHOT_PATH}: {len(PROFILES)} profiles, dumped at {snapshot.get('dumped_at')}, "
       f"read in {LOADED_MS} ms" + (", misses go to the database" if ASK_DB else ", no database"))


def status():
    """The sub-row of churn in the System panel."""
    return {"name": "snapshot", "ok": True,
            "detail": f"{len(PROFILES)} profiles in memory from {SNAPSHOT_PATH} "
                      f"(dumped at {snapshot.get('dumped_at')}, read in {LOADED_MS} ms)"}


def get_profile(customer_id):
    profile = PROFILES.get(customer_id)
    if profile is not None:
        return profile, "cache"
    if not ASK_DB:
        raise db.NotFound(customer_id)
    return db.fetch_profile(customer_id), "db"
