# Architecture (on localhost)

Owner: Till Lüder   Group: Group 5   Modules picked: churn and its profile store (S1), route and notify (S3),
the queue, the outbox and the workers (S4); the model check of S6 on top

## The product in two sentences

- When a Popote order is going to be late, the customer gets an honest message while it is still on its way,
  before she asks; once it has really arrived 15+ minutes late, the customers worth keeping also get a 5 EUR
  voucher, and one late order in five is held out so we can prove the gesture works.
- One module alone cannot do it: route knows when an order will be late but not who is worth keeping, churn knows
  who is worth keeping but not when an order is late, notify reaches the phone but must never say it twice or too
  late: the product is the path between them, built so that nothing is lost, doubled or sent late.

## The functional view (step 3)

The steps in business words, no technology names.

| Step | Who starts it | Data it needs | How fresh |
| --- | --- | --- | --- |
| 1. Spot an order that will be late | the system, every 30 Popote seconds, for every order on its way | when it was placed, where the courier is, how long the rest of the ride usually takes | now (seconds) |
| 2. Hold it out, or not | the system | the order (one in five, always the same ones) | now |
| 3. Tell her honestly, before she asks | the system, within 2 minutes of step 1 | her first name, how late it will be, whether her app is open | now; useless once the courier has rung |
| 4. At the door: was it really late? | the delivery itself | when it was delivered | now |
| 5. Decide a voucher | the system | how late it really was, her risk of leaving, what she spent in 90 days, today's voucher budget, her last voucher | risk: seconds; her history: up to a day |
| 6. Give it, and tell her | the system | the voucher, her account | within a day |
| 7. Did it pay? | the customer care lead, every month | who got what, the held-out group, who ordered again within 30 days | after 30 days |

## The system view (high level)

![System view](system-view.png)

(`docs/system-view.excalidraw`, editable in excalidraw.com; `docs/system-view.svg`.)

```
  the city (hub) ── every 2 s, live orders ──▶ late watcher ◀── ETA ── route
                                                    │ "turned late" / "delivered late", once per order (a job)
                                                    ▼
  churn (risk, model) ◀── 1 s, or "risk unknown" ── gesture workers x2 ── gesture + message, one transaction ──▶ db
                                                                                                              │ the outbox
  her phone ◀── stream or push ── notify ◀── the message, with its key ── relay ◀───────────────────────────┘
```

One arrow, one label: the watcher PULLS the city and route; a job is an EVENT on the queue; the worker WRITES the
decision and the message together; the relay PULLS the outbox and PUSHES to notify; notify pushes to the phone.

## The detailed architecture (low level)

![Detailed architecture](detailed-architecture.png)

(`docs/detailed-architecture.excalidraw`, `docs/detailed-architecture.svg`.) What the drawing marks:

- **Load balancer and copies.** Locally there is none: `docker compose` gives each box one name. The two gesture
  workers are copies that share NO state in memory: they take jobs from the same queue (one job, one worker:
  BLMOVE) and write to the same database; the key (order, stage) makes their work safe to repeat. In the cloud
  (CLOUD.md), Cloud Run's own front end spreads requests over copies.
- **The orchestrator and its steps.** The real-time path has no orchestrator: each step waits for the one before
  through the queue and the outbox. The nightly and monthly jobs (the PSI on yesterday's scores, the "did it pay?"
  report, the false-late re-measure) are run by hand locally (`/api/report`, `voucher_shadow.py`) and by Cloud
  Scheduler in the cloud plan.
- **Queues, stores and where each piece of data lives.**

  | Data | Where | Survives a restart? | `down -v`? |
  | --- | --- | --- | --- |
  | customers, a year of orders (the history) | db (Postgres), seeded from `world/data` on an empty volume | yes | deleted, re-seeded on the next start |
  | gestures, outbox, deliveries (the product's truth) | db, schema `apology` | yes | deleted |
  | jobs, "emitted once" marks (3 days), counters, the dashboard's feed, the run's id | queue (a second Redis, append-only file, noeviction) | yes (the append-only file) | deleted |
  | customer profiles (a cache, 24 h) | redis (allkeys-lru, append-only file) | yes | deleted, rebuilt from db on the next read |
  | the worst prediction made for each live order | the watcher's memory | no (only the false-late measurement loses it) | - |
  | messages and their idempotency keys | notify's memory | **no** | - |
  | the city: orders, couriers, the clock | the hub's memory | no: a restart is a new run (our keys carry the run's id) | - |

- **Public and private.** Public on this laptop (127.0.0.1 only): the Control Room (8000) and the apology dashboard
  (8007), the two pages a browser needs. Private, called by name on the compose network: route, churn, notify,
  db, redis, queue, the watcher, the workers, the relay.
- **Every arrow: pulled or pushed, and what if it is lost or arrives twice.**

  | Arrow | Pulled / pushed | Lost | Twice |
  | --- | --- | --- | --- |
  | watcher → city (snapshot, events since N) | pulled, every 2 s | the next loop reads again; events resume from the last number read (kept in the queue Redis) | a delivery is recorded once (primary key) |
  | watcher → route (GET /eta, 1.5 s) | pulled, sync | that order is looked at again 2 s later (`eta_failed` counted) | harmless (a read) |
  | watcher → queue (one job per order and stage) | pushed | impossible half-way: mark and push are one atomic step; if the queue is down, nothing is marked, the next loop emits | the mark refuses it |
  | worker ← queue (take with a 10 s lease) | pulled | a dead worker's job goes back in line after 10 s | the primary key (order, stage) writes nothing twice |
  | worker → churn (GET risk, 1 s) | pulled, sync | "risk unknown": the message goes, no voucher | harmless (a read) |
  | worker → db (gesture + message, one transaction) | pushed | both or neither; db down: retried 2, 4, 8... s, 8 tries, then a dead letter | refused by the key |
  | relay ← db outbox (oldest first, row locked) | pulled, every 0.25 s | a dead relay's row stays unsent and is taken again | two relays never get the same row (SKIP LOCKED) |
  | relay → notify (POST /notify with the key, 2 s) | pushed, sync | retried 1, 2, 4... up to 30 s, until the time to live; then dropped | notify answers "duplicate" and sends nothing |
  | notify → her phone | pushed (open stream) or stored ("push") | a closed stream misses it until the app polls | - |
  | churn → redis, db (her profile) | pulled | redis down: churn reads db for 10 s, then tries redis again | harmless |
  | hub → apology /health, /metrics | pulled, every 2 s | the System panel shows "down" | harmless |

## Box by box

**hub, the city** (provided by the course, lab 7, untouched). The Control Room and the simulated city: orders,
couriers, the clock (15 times faster than real time). Nobody calls it to do the job except our watcher (snapshot,
events) and the relay (is this order delivered?). It keeps everything in memory: a restart starts a new evening, a
new run for us. Down: the watcher sees nothing, no new late call; messages already in the outbox are still sent
(the relay trusts their time to live alone).

**route** (S3, lab 7, untouched). `GET /eta/{order}`: map minutes (Dijkstra) and the promise's buffer (map x 1.74,
p90). Called by the watcher, for every live order, every 2 s. Keeps nothing. Down: no ETA, no late call
(`eta_failed` on the dashboard); the orders are looked at again as soon as it answers.

**apology-watch, the late watcher** (ours). Every 2 s: the city's live orders, route's ETA for each, the predicted
lateness (median ride, DECISIONS.md D2); at 5+ min, ONE job "in_flight"; when an order it called late is delivered,
ONE job "delivered" with the real lateness. Also writes every delivery into `apology.deliveries` (the false-late
measurement). Keeps the worst prediction per order in memory and its position in the city's events in the queue
Redis. Down (or restarted): no new late call while it is away; Docker restarts it; it resumes from the last event it
read, and the "emitted once" marks stop it from calling an order twice.

**queue** (S4, a second Redis). The jobs between the watcher and the workers: waiting, taken (with a lease), to
retry, dead letters; the "emitted once" marks; counters and the dashboard's feed. noeviction: when full it refuses
(never drops). Survives a restart (append-only file). Down: the watcher cannot emit (late calls wait for its
return: nothing was marked); workers wait.

**apology-worker x2, the gesture workers** (ours). Take one job; held out or not (sha256 of the order); read her
risk from churn (1 s, or "risk unknown"); decide; write the gesture AND the message to send in ONE Postgres
transaction, keyed (order, stage); then mark the job done. Keep nothing in memory. One down: the other takes the
jobs, and the dead one's job comes back after 10 s. Both down: jobs wait in the queue; late messages may then be
dropped by their time to live.

**churn and redis** (S1 and S6, lab 7; no bucket in this product). `GET /customers/{id}/risk`: risk, segment, the
90-day profile and the model's version (`churn-xgb 1.0`). Profiles cached in redis (1.3 ms p50), else read from db
(3.8 ms). Called by the workers. Down: "risk unknown": the message goes, no voucher.
`voucher_shadow.py` checks a new model in the shadow before it can answer (DECISIONS.md D7).

**db** (S2, Postgres). The truth: the history, and the product's three tables (`gestures`, `outbox`,
`deliveries`). Called by the workers, the relay, the watcher (deliveries) and the dashboard. Down: workers retry
then dead-letter; the relay waits; nothing is decided or sent until it is back: the first box everything suffers
from.

**apology-relay** (ours). Takes the oldest unsent message (row locked), checks its time to live and the city, takes a
token from the rate limiter (20 a second), sends it to notify with its key, marks it sent. Keeps nothing. Down:
messages wait in the outbox (the dashboard's "oldest unsent" grows); Docker restarts it; those past their time to
live are dropped, never sent late.

**notify** (S3, lab 7 plus our idempotency key). `POST /notify`: writes the message into her phone's open stream, or
keeps it as "push" when the app is closed; the same key twice sends once. Keeps messages and keys in memory (a
restart forgets them). Down: the relay retries; nothing is lost while within the time to live.

**apology, the API and dashboard** (ours, http://localhost:8007). The dashboard, `/api/summary`, `/api/report`
(false-late calls per threshold), the drill switches, `/metrics` for the Control Room. Reads the db and the queue;
writes only drill switches. Down: nobody sees the numbers; the product keeps working.

## The contracts: each service's routes and JSON

JSON over HTTP on the compose network, called by name (`http://churn:8001`...). The examples below are real answers,
captured from the running product on 1 Dec 2026. Shared rules, as in S3: **add fields, never rename them**; 2xx done;
404 = unknown order or customer, 422 = a bad request (retrying will not help); 502/503 or no answer = try again later
or use the fallback. Every message and every job carries the order key `<run>:<order>` (for example
`1201-180229:L-0020`): the idempotency key and the trace id.

### apology (ours, :8007: the API and the dashboard)

| Method and route | Body | Answer |
| --- | --- | --- |
| `GET /health` | - | `{"ok": true, "service": "apology", "version": "1.0", "where": "laptop", "trigger_min": 5.0, "voucher_min": 15.0}` |
| `GET /metrics` | - | the course's metrics format (`service, uptime_s, requests, errors, p50_ms, p95_ms`) plus `deps`: one row per process (`watch`, `worker-…`, `relay`), the queue (`"0 waiting, 0 dead letters"`) and the outbox (`"oldest unsent message: 0 s"`) |
| `GET /api/summary?run=<run>` | - | everything the dashboard shows for a run: `run_id, clock, day, processes[], queue {waiting, processing, retry, dead}, counters {}, gestures [{stage, grp, action, n, eur, risk_unknown}], outbox [{kind, sent, dropped, pending, refused_by_notify, by_stream, oldest_pending_s}], sli {n, p50_s, p95_s, within_slo, slo_s}, lead_s, quality {delivered, called, called_late, called_on_time…}, vouchers_today {eur, n, budget_eur}, models [{model, asked, vouchers, mean_risk}], recent [], events []` |
| `GET /api/report?run=all` | - | false "late" calls: `{"orders": {orders, late, late5, late10, late15}, "thresholds": [{"predictor": "p50 (median ride)", "threshold_min": 5, "messages_per_100_orders": 35.1, "precision_late": 1.0, "false_late_share": 0.0, "recall_late5": 1.0, "called": 78, …}]}` |
| `POST /admin/drill` | `{"eta_inflate": 2, "for_s": 30}` (0.1 to 10, 1 to 3,600 s); `{"eta_inflate": 1}` = off | `{"eta_inflate": 2.0, "for_s": 30, "detail": "every ETA x2 for 30 s (8 Popote min)"}`; 422 out of range |
| `POST /admin/crash` | `{"where": "worker_after_commit" \| "relay_after_send", "times": 1}` | `{"armed": "worker_after_commit", "times": 1}`; 422 for any other place |
| `POST /admin/duplicate` | - | `{"pushed_again": "<run>:<order>"}` (the last "turned late" job, pushed again); 404 if none yet |
| `POST /admin/replay_dead` | - | `{"replayed": 3}` |

### The job on the queue (watcher → workers): Redis list `apology:q:jobs`

Pushed **once** per order and stage: the watcher marks `apology:seen:<stage>:<order_key>` (kept 3 days) and pushes
the job in one atomic step. Workers take it with a 10 s lease.

```json
{"id": "in_flight:1130-173419:L-0139", "stage": "in_flight", "order_key": "1130-173419:L-0139", "tries": 0,
 "run_id": "1130-173419", "order_id": "L-0139", "customer_id": "C-0948", "first_name": "Margaux",
 "predicted_late_min": 5.7, "minutes_left": 13.9, "eta_inflate": 1.0, "state": "waiting",
 "detected_ts": 1796056885.87, "clock": "20:18", "sim_day": 0}
```
(A real job of 30 Nov: order L-0139, still waiting for a courier at 20:18, predicted 5.7 min late.)
The `delivered` job has the same identity fields, plus `"actual_late_min": 16, "took_min": 46,
"predicted_late_min": 6.0`. A retried job gains `tries` and `last_error`, a reaped one `reaped`, a dead letter
`why` and `dead_at`.

### The outbox row (workers → relay): Postgres `apology.outbox`, written in the gesture's transaction

| Column | Meaning |
| --- | --- |
| `key` (unique) | `<order_key>:<stage>`: the idempotency key notify sees |
| `order_key, kind, customer_id, order_id, title, body` | what to send (`kind`: `message` or `voucher`) |
| `detected_at, created_at` | when the watcher called it late (the SLI starts here), when the worker wrote it |
| `not_after` | the time to live: her ETA at detection for a message, a day for a voucher |
| `next_try_at, attempts, last_error` | the relay's retries (1, 2, 4… up to 30 s) |
| `sent_at, notify_id, channel, duplicate` | sent: notify's id, `stream` or `push`, and whether notify refused it as a duplicate |
| `dropped_at, drop_reason` | not sent, and why (the time to live, already delivered, an earlier run) |

`apology.gestures` (primary key `order_key, stage`) holds the decision: `grp` (`held_out`/`treated`), `action`
(`nothing`/`message`/`voucher`), `reason`, `churn_risk, segment, spend_90d, model_version, risk_unknown,
voucher_eur, predicted_late_min, actual_late_min, detected_at, decided_at`. `apology.deliveries` holds each delivered
order's real and predicted lateness (the false-late measurement).

### notify (lab 7, plus our idempotency key)

| Method and route | Body | Answer |
| --- | --- | --- |
| `POST /notify` | `{"customer_id": "C-0042", "order_id": "L-0001", "title": "…", "body": "…", "key": "<order_key>:<stage>"}` (`key` optional) | first time **202** `{"id": 9, "duplicate": false, "channel": "push", "queued_at": "18:02:29"}`; the same key again **200** `{"id": 9, "duplicate": true, "channel": "push", …}`, nothing sent. `channel` is `stream` when her app has an open line, else `push` |
| `GET /notifications?customer_id=&since=&limit=` | - | polling: `{"notifications": [{"id", "at", "customer_id", "order_id", "title", "body"}]}` |
| `GET /stream?customer_id=` | - | server-sent events: one `data: {note}` line per message, `: still here` every 15 s |

Messages and keys live in notify's memory (the last 50,000 keys): a restart forgets them.

### churn (lab 7, no bucket here)

`GET /customers/{id}/risk` → 200 (abridged; we read `churn_risk`, `segment`, `model`, and `orders_90d x avg_basket_eur`
as the 90-day spend):
```json
{"customer_id": "C-0042", "churn_risk": 0.928, "segment": "at_risk", "model": "churn-xgb 1.0", "profile_source": "db",
 "action": "send a 20% coupon", "timings_ms": {"profile": 82.8, "model": 6.29, "total": 89.1},
 "profile": {"first_name": "Ines", "orders_90d": 10, "avg_basket_eur": 24.64, "recency_days": 45, "complaints_90d": 1, "late_share_90d": 0.1}}
```
404 `{"detail": "no customer C-9999"}`; 502 if the database does not answer. Our worker waits 1 s at most; anything
but a 200 is "risk unknown". `POST /admin/shadow {"model": "/app/models/challenger.json" | null}` puts a model in
the shadow (`voucher_shadow.py`).

### route (lab 7)

`GET /eta/{order_id}` → 200 (we read `minutes_left`, the p90 ETA shown to customers, and `route_minutes`, x 1.31 for
the median ride):
```json
{"order_id": "L-0020", "minutes_left": 10.7, "route_minutes": 6.15, "correction_min": 4.53, "path": [292, 312, 331],
 "courier_id": "K-12", "state": "on_the_way", "customer_id": "C-0508", "hour": 18,
 "timings_ms": {"world": 0.97, "route": 0.06, "rule": 0.0, "total": 1.04}, "promise": "map x 1.74 (p90 of past rides)"}
```
404 `{"detail": "no live order L-9999"}`; 502 if the hub does not answer.

### hub, the city (lab 7): what the watcher and the relay read

| Route | What we use |
| --- | --- |
| `GET /api/sim/snapshot` | `clock` ("18:31"), `day` ("Fri 06 Nov"), and each order's `id, customer_id, name, state` (`preparing`, `waiting`, `on_the_way`, `delivered`) and `placed` ("18:13") |
| `GET /api/sim/events?since=<seq>&limit=500` | `{"events": [{"seq": 204, "at": "18:31", "order_id": "L-0019", "customer_id": "C-0019", "type": "delivered", "detail": "in 18 min"}]}`: the watcher reads the minutes of each `delivered` event ("in 42 min (12 min late)") |
| `GET /api/sim/orders/{id}` | `state`, `placed_at` ("18:13"), `promised_by` ("18:43"), `sim_eta_min`; 404 once the order has left the city (20 Popote minutes after delivery): the relay treats it as delivered |
| `GET /metrics` | `uptime_s`: smaller than last time = the hub restarted = a new run (new order keys) |

## The five readiness questions, per box (S7)

| Box | Public or private? | Lost, doubled or late: what then? | How fresh, who refreshes it? |
| --- | --- | --- | --- |
| watcher | private | lost loop: the next one in 2 s; doubled: the "emitted once" mark | its view of the city: 2 s old at most; itself |
| queue | private | full: refuses, never drops; doubled job: the key downstream | jobs live seconds; marks 3 days (TTL) |
| workers | private | dead mid-job: back in line after 10 s; doubled: the key (order, stage) | risk read at decision time; the profile up to 24 h (churn's cache) |
| churn + redis | private | no answer in 1 s: "risk unknown" | profiles: 24 h TTL, refreshed by db reads; the model: its version on every gesture |
| db | private | the transaction: both rows or neither | the truth |
| relay | private | dead mid-send: the same key again, notify refuses; late: dropped by the time to live | the outbox is read every 0.25 s |
| notify | private | doubled: the key; down: the relay retries | messages in memory |
| route | private | no ETA: no late call for that loop | the map: static; the p90 ratio: learned once from the history |
| apology API | public (laptop only) | read-only: nothing | the dashboard refreshes every 2 s |
| hub | public (laptop only) | a restart is a new run | its own clock |

Questions 4 and 5 (who sees it at 19:05, what it costs) are in OPERATIONS.md and CLOUD.md.

## How to start it

- `cd packaged_app && docker compose up -d --build --wait` (README: first start 91 s on a fresh clone). It starts
  12 boxes: db, redis, queue, churn, route, notify, hub (8000), apology (8007), apology-watch, apology-worker x2,
  apology-relay; only 8000 and 8007 are published, on 127.0.0.1.
- What does not work yet (packaged_app/README.md): the 30-day effect cannot be seen in the simulated city (the
  generator shows the comparison); "push" to a closed app is pretend; notify forgets its keys on a restart; the
  Control Room's Orders panel says "not built yet" (no checkout in this product).
