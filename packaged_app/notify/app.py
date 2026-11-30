"""notify: push messages to the customer's phone ("Ines, your courier is 6 min away").

  POST /notify   {"customer_id": "C-0707", "title": "Yanis is on the way", "body": "6 min", "order_id": "L-0117"}
  -> 202 {"id": 41, "queued_at": "19:42:05"}

  GET /notifications?customer_id=C-0707&since=40     POLLING: "anything new since message 40?"
  -> {"notifications": [{"id": 41, "at": "19:42", "customer_id": "C-0707", "order_id": "L-0117",
                         "title": "Yanis is on the way", "body": "Arrives in about 6 min."}]}

  GET /stream?customer_id=C-0707                    PUSH: the phone opens ONE connection and keeps it
                                                     open; each new message is written into it at once
                                                     (server-sent events, the format of the hub's own stream)

The watcher (below) runs inside notify: every 2 seconds it looks at the orders on the way (hub world
API), asks YOUR route service for each ETA, and asks watcher.message_for(...) (YOUR rule) whether to
send something. Contract: CONTRACTS.md, section 4. Messages are kept in memory: a restart forgets them.
"""
import asyncio
import json
import os
import threading
import time
from collections import OrderedDict, deque
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import watcher
from metrics import log, metrics

HUB = os.environ.get("HUB_URL", "http://hub:8000")
ROUTE = os.environ.get("ROUTE_URL", "http://route:8002")
WATCH_S = 2.0

NOTES = deque(maxlen=5000)       # every message, oldest first
STREAMS = {}                     # customer_id -> set of queues, one per open connection ("*" = everyone)
state = {"next_id": 1, "clock": "--:--", "pushed": 0, "duplicates": 0}
polls = deque(maxlen=20000)      # (time, useful): did the poll bring something new?
deps = {"hub": {"name": "hub", "ok": False, "detail": "not checked yet"},
        "route": {"name": "route", "ok": False, "detail": "not checked yet"}}


def add_note(customer_id, title, body, order_id=None):
    """Store the message (for the pollers) and write it into every open connection of that customer (push)."""
    note = {"id": state["next_id"], "at": state["clock"], "customer_id": customer_id, "order_id": order_id,
            "title": title, "body": body}
    state["next_id"] += 1
    NOTES.append(note)
    for q in STREAMS.get(customer_id, set()) | STREAMS.get("*", set()):
        q.put_nowait(note)
        state["pushed"] += 1
    log(f"notify {customer_id} {order_id or '':7} '{title}' (pushed to {len(STREAMS.get(customer_id, ()))} open phone(s))")
    return note


async def watch(client):
    """Every 2 s: which orders are on the way, what does route say, does watcher.message_for send something?"""
    sent = {}                    # (order_id, customer_id) -> kinds of messages already sent
    while True:
        await asyncio.sleep(WATCH_S)
        try:
            snap = (await client.get(f"{HUB}/api/sim/snapshot", timeout=2)).json()
            deps["hub"].update(ok=True, detail=f"Popote clock {snap['clock']}")
        except Exception as e:
            deps["hub"].update(ok=False, detail=f"down: {type(e).__name__}")
            continue
        state["clock"] = snap["clock"]
        couriers = {k["id"]: k["name"] for k in snap["couriers"]}
        riding = [o for o in snap["orders"] if o["state"] == "on_the_way"]
        etas = await asyncio.gather(*(client.get(f"{ROUTE}/eta/{o['id']}", timeout=2) for o in riding),
                                    return_exceptions=True)
        failed = 0
        for o, r in zip(riding, etas):
            if isinstance(r, Exception) or r.status_code != 200:
                failed += 1
                continue
            order = {"order_id": o["id"], "customer_id": o["customer_id"], "first_name": o["name"].split()[0],
                     "courier_name": couriers.get(o["courier"], "Your courier")}
            kinds = sent.setdefault((o["id"], o["customer_id"]), set())   # (ids restart when the hub does)
            try:
                msg = watcher.message_for(order, r.json(), set(kinds))
            except Exception as e:     # a bug in watcher.py: say it, keep watching
                log(f"watcher.message_for failed on {o['id']}: {type(e).__name__}: {e}")
                continue
            if msg:
                kind, title, body = msg
                kinds.add(kind)
                add_note(o["customer_id"], title, body, o["id"])
        detail = f"{len(riding)} orders on the way" + (f", {failed} ETAs failed" if failed else "")
        deps["route"].update(ok=not failed or failed < len(riding), detail=detail)
        live = {(o["id"], o["customer_id"]) for o in snap["orders"]}
        for key in [k for k in sent if k not in live]:
            del sent[key]


@asynccontextmanager
async def lifespan(app):
    client = httpx.AsyncClient()
    task = asyncio.create_task(watch(client))
    yield
    task.cancel()
    await client.aclose()


app = FastAPI(title="Popote notify: push to the customer's phone", lifespan=lifespan)


@app.get("/health")
def health():
    return {"ok": True, "service": "notify", "version": "1.0", "session": 3, "where": "laptop",
            "near_min": watcher.NEAR_MIN}


@app.get("/metrics")
def get_metrics():
    since = time.time() - 60
    last = [useful for t, useful in polls if t >= since]
    return metrics.snapshot(deps=list(deps.values()), notifications=len(NOTES), pushed=state["pushed"],
                            streams_open=sum(len(s) for s in STREAMS.values()), duplicates_refused=state["duplicates"],
                            polls_last_window=len(last), polls_with_news_last_window=sum(last))


class Note(BaseModel):
    customer_id: str
    title: str
    body: str = ""
    order_id: str | None = None
    key: str | None = None      # packaged_app: an idempotency key ("<run>:L-0117:message"): sent once


SENT_KEYS = OrderedDict()        # key -> the note it sent (the last 50,000 keys; in memory, like the notes)
keys_lock = threading.Lock()


@app.post("/notify", status_code=202)
def notify(n: Note, response: Response):
    """Send once per key: the same key again answers 200 with the first note, and sends nothing.
    "channel" says how it reached her: "stream" (her app is open: written into the open line now) or
    "push" (app closed: in a real Popote, Apple or Google would deliver it, when they decide)."""
    with keys_lock:
        if n.key and n.key in SENT_KEYS:
            first = SENT_KEYS[n.key]
            state["duplicates"] += 1
            log(f"notify duplicate key {n.key}: not sent again (first sent as #{first['id']})")
            response.status_code = 200
            return {"id": first["id"], "duplicate": True, "channel": first["channel"],
                    "queued_at": time.strftime("%H:%M:%S")}
        channel = "stream" if STREAMS.get(n.customer_id) else "push"
        note = add_note(n.customer_id, n.title, n.body, n.order_id)
        if n.key:
            SENT_KEYS[n.key] = {"id": note["id"], "channel": channel}
            while len(SENT_KEYS) > 50_000:
                SENT_KEYS.popitem(last=False)
    return {"id": note["id"], "duplicate": False, "channel": channel, "queued_at": time.strftime("%H:%M:%S")}


@app.get("/notifications")
def notifications(customer_id: str | None = None, since: int = 0, limit: int = 50):
    t0 = time.perf_counter()
    found = [n for n in NOTES if n["id"] > since and (customer_id is None or n["customer_id"] == customer_id)]
    ms = (time.perf_counter() - t0) * 1000
    polls.append((time.time(), bool(found)))
    metrics.record(ms, recent={"customer_id": customer_id, "since": since, "new": len(found), "ms": round(ms, 2)})
    return {"notifications": found[-limit:]}


@app.get("/stream")
async def stream(request: Request, customer_id: str = "*"):
    """Push: keep the connection open, write each new message as one 'data: {...}' line."""
    q = asyncio.Queue()
    STREAMS.setdefault(customer_id, set()).add(q)
    log(f"phone {customer_id} opened a connection ({sum(len(s) for s in STREAMS.values())} open)")

    async def lines():
        try:
            yield ": connected\n\n"
            while not await request.is_disconnected():
                try:
                    note = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(note)}\n\n"
                except asyncio.TimeoutError:
                    yield ": still here\n\n"          # a comment every 15 s keeps the line open
        finally:
            STREAMS[customer_id].discard(q)
            log(f"phone {customer_id} closed its connection")
    return StreamingResponse(lines(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
