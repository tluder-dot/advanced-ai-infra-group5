"""A phone in your terminal: polling vs push, for one minute, for the same customer (step 5).

    docker compose exec notify python phone.py                follow a customer whose order is on the way
    docker compose exec notify python phone.py --every 2      the polling phone asks every 2 seconds (default 1)
    docker compose exec notify python phone.py --customer C-0707 --seconds 120

Two phones follow the same customer at the same time:
  - the POLLING phone asks GET /notifications?since=... every N seconds ("anything new?");
  - the PUSH phone opens GET /stream once and waits: notify writes each message into it.
At the end it prints how many requests each one made, how many brought news, and how late the polling
phone saw each message compared with the push phone.
"""
import argparse
import json
import statistics
import threading
import time

import httpx

NOTIFY = "http://localhost:8003"
HUB = "http://hub:8000"


def pick_customer():
    """A customer whose order just left the store: the longest ETA, so the minute is eventful."""
    snap = httpx.get(f"{HUB}/api/sim/snapshot", timeout=5).json()
    riding = [o for o in snap["orders"] if o["state"] in ("on_the_way", "waiting", "preparing")]
    riding.sort(key=lambda o: (o["state"] != "on_the_way", -o["eta_min"]))
    if not riding:
        raise SystemExit("no order on the way right now: try again in a few seconds")
    o = riding[0]
    print(f"following {o['customer_id']} ({o['name']}), order {o['id']}, {o['state']}, "
          f"about {o['eta_min']:.0f} Popote min to go")
    return o["customer_id"]


def push_phone(customer, seen, stop, stats):
    with httpx.stream("GET", f"{NOTIFY}/stream", params={"customer_id": customer}, timeout=None) as r:
        stats["requests"] += 1                       # one connection, for the whole minute
        for line in r.iter_lines():
            if stop.is_set():
                break
            if line.startswith("data: "):
                n = json.loads(line[6:])
                seen.setdefault(n["id"], {})["push"] = time.time()
                stats["news"] += 1
                print(f"  push  {time.strftime('%H:%M:%S')}  #{n['id']} {n['title']} - {n['body']}")


def poll_phone(customer, every, seen, stop, stats):
    phone = httpx.Client(base_url=NOTIFY, timeout=5)  # like a real app: one client, connections kept open
    since = max([n["id"] for n in phone.get("/notifications", params={"customer_id": customer})
                 .json()["notifications"]] or [0])
    while not stop.wait(every):
        t0 = time.perf_counter()
        r = phone.get("/notifications", params={"customer_id": customer, "since": since})
        stats["ms"].append((time.perf_counter() - t0) * 1000)
        stats["requests"] += 1
        found = r.json()["notifications"]
        stats["news"] += bool(found)
        for n in found:
            since = max(since, n["id"])
            seen.setdefault(n["id"], {})["poll"] = time.time()
            print(f"  poll  {time.strftime('%H:%M:%S')}  #{n['id']} {n['title']}")


def main():
    ap = argparse.ArgumentParser(description="polling vs push, one minute")
    ap.add_argument("--customer", help="a customer id (default: one whose order is on the way)")
    ap.add_argument("--every", type=float, default=1.0, help="seconds between two polls (default 1, like the Control Room)")
    ap.add_argument("--seconds", type=float, default=60.0)
    args = ap.parse_args()
    customer = args.customer or pick_customer()
    seen, stop = {}, threading.Event()
    push, poll = {"requests": 0, "news": 0}, {"requests": 0, "news": 0, "ms": []}
    threads = [threading.Thread(target=push_phone, args=(customer, seen, stop, push), daemon=True),
               threading.Thread(target=poll_phone, args=(customer, args.every, seen, stop, poll), daemon=True)]
    for t in threads:
        t.start()
    print(f"listening for {args.seconds:g} s (the polling phone asks every {args.every:g} s)...")
    time.sleep(args.seconds)
    stop.set()

    late = [s["poll"] - s["push"] for s in seen.values() if "poll" in s and "push" in s]
    print(f"\nin {args.seconds:g} seconds, for {customer}: {len(seen)} new message(s)")
    print(f"  polling phone : {poll['requests']:4} requests, {poll['news']} with news, "
          f"{poll['requests'] - poll['news']} answered 'nothing new' (median {statistics.median(poll['ms'] or [0]):.1f} ms, slowest {max(poll['ms'] or [0]):.0f} ms)")
    print(f"  push phone    : {push['requests']:4} connection, {push['news']} messages written into it")
    if late:
        print(f"  the polling phone saw each message {sum(late) / len(late):.2f} s after the push phone (on average)")
    print(f"  10,000 phones polling every {args.every:g} s = {10000 / args.every:,.0f} requests per second on notify")


if __name__ == "__main__":
    main()
