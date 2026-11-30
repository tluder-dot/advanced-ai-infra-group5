"""The bucket: where Popote keeps the snapshot of every profile. You do not need to edit this file.

A bucket stores whole files ("objects") by name: put a file in, get it back by its name. MinIO runs
on your laptop and speaks the same language as Amazon S3, so this code would work against S3 with
another address and other keys. Our bucket is called "snapshots"; one file per day:
snapshots/profiles-2026-11-17.json.

    upload_json("profiles-2026-11-17.json", {...})   write a file (a whole file, every time)
    download_json("profiles-2026-11-17.json")        read it back
    latest_snapshot()                                the name of the newest profiles-*.json, or None
    list_snapshots()                                 every snapshot: name, size in bytes, when it was written
"""
import io
import json
import os

from minio import Minio

BUCKET = "snapshots"
client = Minio(os.environ.get("MINIO_ENDPOINT", "minio:9000"),
               access_key=os.environ.get("MINIO_ROOT_USER", "popote"),
               secret_key=os.environ.get("MINIO_ROOT_PASSWORD", ""),
               secure=False)   # plain HTTP: it never leaves your laptop


def ensure_bucket():
    if not client.bucket_exists(BUCKET):
        client.make_bucket(BUCKET)


def upload_json(name, data):
    """Write `data` (a dict) as one JSON file in the bucket. Return its size in bytes."""
    ensure_bucket()
    body = json.dumps(data).encode()
    client.put_object(BUCKET, name, io.BytesIO(body), len(body), content_type="application/json")
    return len(body)


def download_json(name):
    response = client.get_object(BUCKET, name)
    try:
        return json.loads(response.read())
    finally:
        response.close()
        response.release_conn()


def list_snapshots():
    if not client.bucket_exists(BUCKET):
        return []
    return [{"name": o.object_name, "bytes": o.size, "written": o.last_modified}
            for o in client.list_objects(BUCKET, prefix="profiles-")]


def latest_snapshot():
    names = sorted(s["name"] for s in list_snapshots())   # profiles-YYYY-MM-DD.json: the last name is the newest
    return names[-1] if names else None
