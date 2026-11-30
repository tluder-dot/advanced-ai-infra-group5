"""The snapshot job (Netflix's Dumper): every profile in Redis -> one file in the bucket (the lab 2
solution, in place). You don't need to edit it today.

Run it:  docker compose exec churn python dump_profiles.py
Session 7: ... --file   also writes it to churn/models/profiles.json on your laptop: the file the cloud
                         churn reads (cloud/README.md uploads it to Cloud Storage)
"""
import json
import sys
import time
from pathlib import Path

from bucket import BUCKET, upload_json
from profile import store


def main():
    start = time.perf_counter()
    profiles = {}
    for k in store.scan_iter(match="profile:*", count=500):   # SCAN, not KEYS: Redis keeps serving meanwhile
        text = store.get(k)
        if text is not None:                                    # expired or evicted since the scan saw it
            profiles[k.removeprefix("profile:")] = json.loads(text)
    snapshot = {"dumped_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "count": len(profiles),
                "profiles": dict(sorted(profiles.items()))}     # sorted by id: the same file, run after run
    name = f"profiles-{time.strftime('%Y-%m-%d')}.json"
    size = upload_json(name, snapshot)
    seconds = time.perf_counter() - start
    print(f"{len(profiles)} profiles read from Redis in {seconds:.1f} s")
    print(f"snapshot written: {BUCKET}/{name} ({size / 1e6:.2f} MB)")
    if "--file" in sys.argv:
        out = Path(__file__).parent / "models" / "profiles.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(snapshot))
        print(f"and to churn/models/profiles.json on your laptop ({out.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
