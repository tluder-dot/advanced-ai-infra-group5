"""The failure drills of docs/OPERATIONS.md, run on the live product: break it, watch, bring it back, time it.

    cd packaged_app
    python3 drills.py notify-down 40     # notify stopped 40 real s (10 Popote min) at the peak
    python3 drills.py churn-down 40      # churn stopped: "risk unknown", the message still goes
    python3 drills.py duplicate          # the same "turned late" event twice: one gesture
    python3 drills.py worker-crash       # a worker dies after its commit, before "done": one gesture
    python3 drills.py relay-crash        # the relay dies after sending, before recording: one message
    python3 drills.py broken-eta 2 30    # every ETA x2 for 30 s (a stale/broken input): false apologies?

Plain Python 3 (no package), the product running (docker compose up). 1 real second = 15 Popote seconds.
Each drill prints a line every 2 s (the Popote clock, the outbox, the counters) and a summary to paste.
"""
import json
import subprocess
import sys
import time
import urllib.request

API = "http://localhost:8007"
SPEED = 15


def get(path):
    with urllib.request.urlopen(API + path, timeout=5) as resp:
        return json.loads(resp.read())


def post(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())


def compose(*args):
    subprocess.run(["docker", "compose", *args], check=True, capture_output=True)


def state():
    d = get("/api/summary")
    ob = {r["kind"]: r for r in d["outbox"]}
    m = ob.get("message", {})
    c = {k: int(v) for k, v in d["counters"].items()}
    gest = {(g["stage"], g["grp"], g["action"]): int(g["n"]) for g in d["gestures"]}
    return {"clock": d["clock"], "sent": m.get("sent", 0), "pending": m.get("pending", 0),
            "dropped": m.get("dropped", 0), "oldest_s": round(max(r.get("oldest_pending_s", 0) for r in ob.values()) if ob else 0, 1),
            "queue": d["queue"], "c": c, "gestures": gest, "quality": d["quality"], "sli": d["sli"]}


def line(t0, s):
    c = s["c"]
    print(f"{time.time() - t0:6.1f}s  Popote {s['clock']}  sent {s['sent']:4}  waiting {s['pending']:3}"
          f"  oldest {s['oldest_s']:5.1f}s  dropped {s['dropped']:3}  retried {c.get('send_failed', 0):3}"
          f"  risk unknown {c.get('risk_unknown', 0):3}  dup blocked {c.get('duplicates_blocked', 0)}"
          f"  reaped {c.get('reaped', 0)}  queue {s['queue']['waiting']}/{s['queue']['processing']}", flush=True)


def watch(seconds, t0, until=None):
    end = time.time() + seconds
    worst = 0
    while time.time() < end:
        s = state()
        worst = max(worst, s["oldest_s"])
        line(t0, s)
        if until and until(s):
            return s, worst
        time.sleep(2)
    return state(), worst


def diff(a, b):
    keys = sorted(set(a["c"]) | set(b["c"]))
    return {k: b["c"].get(k, 0) - a["c"].get(k, 0) for k in keys if b["c"].get(k, 0) != a["c"].get(k, 0)}


def down(service, seconds):
    before = state()
    t0 = time.time()
    print(f"== {service} DOWN for {seconds} real s ({seconds * SPEED / 60:.0f} Popote min), from Popote {before['clock']}")
    compose("stop", service)
    t_stop = time.time()
    mid, worst = watch(seconds, t0)
    compose("start", service)
    t_back = time.time()
    print(f"== {service} back after {t_back - t_stop:.0f} s; watching until the outbox is empty")
    after, worst2 = watch(120, t0, until=lambda s: s["pending"] == 0 and s["queue"]["waiting"] == 0)
    print(f"== back to normal {time.time() - t_back:.0f} s after {service} returned; Popote {after['clock']}")
    print("SUMMARY", json.dumps({"service": service, "down_s": round(t_back - t_stop), "worst_oldest_unsent_s": max(worst, worst2),
                                 "messages_sent": after["sent"] - before["sent"],
                                 "messages_dropped_ttl": after["dropped"] - before["dropped"],
                                 "counters": diff(before, after)}))


def armed(where):
    before = state()
    t0 = time.time()
    print(f"== crash armed: {where}, from Popote {before['clock']}")
    post("/admin/crash", {"where": where, "times": 1})
    key = f"crashed_{where}"
    s, _ = watch(120, t0, until=lambda s: s["c"].get(key, 0) > before["c"].get(key, 0))
    t_crash = time.time()
    print(f"== the process died at {t_crash - t0:.0f} s; watching recovery (lease {10} s)")
    after, _ = watch(40, t0, until=lambda s: s["queue"]["processing"] == 0 and s["queue"]["waiting"] == 0
                     and s["pending"] == 0 and time.time() - t_crash > 12)
    print("SUMMARY", json.dumps({"drill": where, "recovered_after_s": round(time.time() - t_crash),
                                 "counters": diff(before, after),
                                 "gestures_added": {"/".join(k): after["gestures"].get(k, 0) - before["gestures"].get(k, 0)
                                                    for k in after["gestures"]
                                                    if after["gestures"].get(k, 0) != before["gestures"].get(k, 0)}}))


def duplicate():
    before = state()
    t0 = time.time()
    print(f"== the same 'turned late' event a second time, Popote {before['clock']}")
    print(post("/admin/duplicate"))
    after, _ = watch(10, t0, until=lambda s: s["c"].get("duplicates_blocked", 0) > before["c"].get("duplicates_blocked", 0))
    print("SUMMARY", json.dumps({"drill": "duplicate", "counters": diff(before, after),
                                 "gestures_added": sum(after["gestures"].values()) - sum(before["gestures"].values()),
                                 "messages_sent_meanwhile": after["sent"] - before["sent"]}))


def broken_eta(factor, seconds):
    before = state()
    t0 = time.time()
    print(f"== every ETA x{factor} for {seconds} s ({seconds * SPEED / 60:.0f} Popote min), Popote {before['clock']}")
    post("/admin/drill", {"eta_inflate": factor, "for_s": seconds})
    during, _ = watch(seconds, t0)
    print("== drill over; waiting for those orders to be delivered (up to 3 min)")
    after, _ = watch(180, t0, until=lambda s: s["quality"]["called_in_drill"] >= 1
                     and s["c"].get("emitted_in_flight", 0) - before["c"].get("emitted_in_flight", 0)
                     <= s["quality"]["called"] - before["quality"]["called"])
    q0, q1 = before["quality"], after["quality"]
    print("SUMMARY", json.dumps({"drill": f"eta x{factor} for {seconds}s",
                                 "late_calls_during_drill": during["c"].get("emitted_in_flight", 0) - before["c"].get("emitted_in_flight", 0),
                                 "called_in_drill_delivered": q1["called_in_drill"] - q0["called_in_drill"],
                                 "called_on_time_added": q1["called_on_time"] - q0["called_on_time"],
                                 "called_late_added": q1["called_late"] - q0["called_late"],
                                 "counters": diff(before, after)}))


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd in ("notify-down", "churn-down"):
        down(cmd.split("-")[0], int(args[0]) if args else 40)
    elif cmd == "duplicate":
        duplicate()
    elif cmd == "worker-crash":
        armed("worker_after_commit")
    elif cmd == "relay-crash":
        armed("relay_after_send")
    elif cmd == "broken-eta":
        broken_eta(float(args[0]) if args else 2, int(args[1]) if len(args) > 1 else 30)
    else:
        sys.exit(__doc__)
