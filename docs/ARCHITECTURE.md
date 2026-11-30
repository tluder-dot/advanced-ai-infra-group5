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
