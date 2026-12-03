# Operations

Owner: Benjamin Rasson

What breaks when we're ten times bigger, and who fixes it at 19:05 on a Friday. Every number below was measured on
the running product (run 1130-171553, 30 Nov 2026, `docs/evidence/run-1130-171553/`). Clocks: the simulated city
runs 15 times faster than real time; "2 Popote minutes" is 8 real seconds on the laptop, and 2 real minutes in the
real Popote.

## What we watch

| Number | Why it matters | Where we read it | Normal value (measured) | Alert |
| --- | --- | --- | --- | --- |
| Business: customers lost after a late order, treated vs held out | the whole point (BUSINESS.md) | monthly report from `apology.gestures` + 30-day orders | 18.1% before the product (history) | none: a monthly review, not a page |
| Late calls that were really late ("false apologies") | a message to someone whose order is on time looks careless | dashboard "Were they really late?", `/api/report` | 0 false of 78 calls (median predictor, 5 min) | above 5% in a day: ticket; more than 3 times the usual late calls for the hour: page (a broken ETA input, drill 6) |
| Vouchers a day, and by churn model version | the money, and the model as an input | dashboard "Vouchers today", "Vouchers by churn model" | 10 vouchers, 50 EUR in the evening's run (cap 60 EUR a Popote day) | 90% of the daily cap: ticket; vouchers per day +50% vs the 7-day mean, or a new model version appears: page |
| Minutes from "late" to her phone (p95), and the share within 2 Popote min | the promise to the customer (SLO 1) | dashboard "From late to her phone" | p50 0.18 s, p95 9.3 s; 93.4% within 8 real s (the notify outage included) | under 95% over the last hour: page |
| Oldest unsent message in the outbox | notify (or the relay) is down | dashboard "Queue and outbox", `/metrics` outbox row | 0 s; 40.5 s at worst during the notify drill | over 60 real s: page |
| Queue: jobs waiting, dead letters | the worker or the database is down | dashboard, `/metrics` queue row | 0 waiting, 0 dead | dead letters above 0: ticket; waiting above 100 for 5 min: page (S4) |
| Watcher alive, ETAs failing | no late call at all if it is blind | dashboard process chips, `eta_failed` | loop 68 ms every 2 s, 0 failed | heartbeat older than 10 s, or more than 20% of ETAs failing for 2 min: page |
| PSI on yesterday's churn scores | the model drifts before the vouchers do | nightly job (`voucher_shadow.py` logic on logged scores) | - | above 0.25: ticket to the data person |
| Cost per day | vouchers + cloud | vouchers: dashboard; cloud: the billing budget (CLOUD.md) | about 2 EUR of vouchers a day at Popote's volume | budget alerts at 50, 90 and 100% of 300 EUR a month |

## Our promise

- **SLI:** the share of honest messages handed to notify within 2 Popote minutes of the "turned late" call.
  **SLO 1:** 95% over 30 days; error budget: 5 messages in 100. Measured: 93.4% on the evening's run; the 41 s
  notify outage we caused (drill 1) spent the whole budget: one such outage a month is our limit. If we miss it,
  we stop changing the product and fix speed first (S3).
- **SLO 2:** no apology arrives after the delivery: 0 in 100 (the time to live drops it). Measured: 0 of 91.
- **SLO 3:** 99% of vouchers credited within an hour of the delivery, all within a day. Measured: 10 of 10 within
  seconds.
- **SLA** (what customer care may tell a customer, looser on purpose): "if we know your order will be late, we tell
  you once, before it arrives; any voucher is in your account within a day."
- route's own SLO (S3: 95% of `/eta` under 300 ms) is a promise we depend on: the watcher's 1.5 s timeout is far
  above it.
- **Error codes and traces:** every job, gesture, outbox row and notify call carries the order key
  `<run>:<order>` (for example `1130-171553:L-0175`); it is the trace id from the watcher to the phone, and the
  idempotency key notify sees. Codes: churn not answering or 5xx = "risk unknown" (no retry, no voucher); notify 5xx
  or no answer = retry 1, 2, 4... up to 30 s until the time to live; the database down = the job retried 2, 4, 8...
  s, 8 tries, then a dead letter with its reason.

## For each box: what fails first, its fallback, how it comes back (S4)

| Box | What fails first | Fallback | How it comes back | Measured |
| --- | --- | --- | --- | --- |
| notify | stopped, or slow at the peak | messages wait in the outbox, retried with backoff | drains by itself when notify answers; past their time to live, dropped | 41 s down: 0 lost, 0 late, drained 12 s after its return (drill 1) |
| churn | stopped, or slower than 1 s | "risk unknown": message sent, no voucher | the next job reads the risk again | 42 s down: 5 messages sent, 4 vouchers refused (drill 2) |
| a worker | dies mid-job | the other worker; the job comes back after its 10 s lease | Docker restarts it (`restart: unless-stopped`) | 1 gesture, recovered in 12 s (drill 4) |
| the relay | dies after sending, before recording | the next relay sends the same row with the same key | Docker restarts it; notify answers "duplicate" | 1 message (drill 5) |
| the watcher | blind (hub or route down), or dies | none: no late call while it is blind | Docker restarts it; it resumes from the last event it read | not drilled (heartbeat alert) |
| a duplicate event | the same "late" twice | the key (order, stage) | nothing to do | 1 gesture (drill 3) |
| the ETA input | wrong or stale (a whole city "late" at once) | the voucher waits for the real delivery time | the input is fixed; false apologies are counted | 14 of 15 false, 0 vouchers (drill 6) |
| db | down or full | workers retry then dead-letter; the relay waits | replay the dead letters from the dashboard | not drilled: the first box everything suffers from |
| queue (Redis) | full (32 MB, noeviction) or down | the watcher cannot emit, nothing is marked | the next loop emits | not drilled (alert on waiting jobs) |

## The three likeliest failures

| Failure | How we see it (the alert) | What the customer sees | First action, and who does it |
| --- | --- | --- | --- |
| 1. notify is down at 19:05 | oldest unsent message over 60 s; SLO 1 under 95% in the hour | her apology a few minutes later, or none if the courier is there first (never after) | the on-call (Benjamin this week) restarts notify; checks the outbox drains; if longer than a ride: nothing to replay, the dropped messages are counted |
| 2. A broken or stale ETA input calls half the city late | late calls more than 3 times the usual for the hour; false apologies above 5% | an apology for an order that arrives on time; never a voucher | the on-call pauses the messages (`LATE_TRIGGER_MIN` raised, the watcher restarted) and tells the delivery team; the false ones are counted in the monthly report |
| 3. A new churn model doubles tonight's vouchers | vouchers a day +50% vs the 7-day mean; a new model version in the "vouchers by churn model" table | more customers get 5 EUR, until the daily cap stops it | the on-call rolls churn back in one step (`CHURN_MODEL_PATH` unset, `docker compose up -d churn`: 4 s until churn serves the previous model, measured 30 Nov); the data person runs the shadow check (D7) |

## The drills, on the running product

Stopped, seen, brought back, timed: `python3 packaged_app/drills.py <drill>`; the outputs are in
`docs/evidence/run-1130-171553/drills.md`.

| # | Drill | What we saw | Brought back in |
| --- | --- | --- | --- |
| 1 | notify stopped 41 s (10 Popote min) at 20:16 | 6 messages waiting (oldest 40.5 s), 26 retries, 0 lost, 0 sent after a delivery | 12 s after notify returned |
| 2 | churn stopped 42 s at 20:33 | 5 messages sent with "risk unknown", 4 vouchers refused | at once (nothing waits for churn) |
| 3 | the same "turned late" event twice | 1 gesture, `duplicates_blocked: 1` | - |
| 4 | a worker killed after its commit | the job back after its 10 s lease, then blocked by the key: 1 gesture | 12 s |
| 5 | the relay killed after a send | resent with the same key, notify refused it: 1 message | 12 s |
| 6 | every ETA x2 for 30 s | 23 late calls; of 15 delivered, 14 on time (false apologies); 0 vouchers | when the input was fixed |
| 7 | a new churn model (churn-xgb 1.1) in the shadow | PSI 0.524, voucher-eligible customers +22%: fails the bar, blocked | the check takes 11 s |

## What ages over six months

| What ages (model, index, prompt, rules, data) | How we notice | Who refreshes it, and how often |
| --- | --- | --- |
| the churn model (who looks "at risk") | PSI on yesterday's scores every night; vouchers by model version | the data person, monthly retrain behind the bar (below) |
| the median-ride ratio (map x 1.31) that predicts lateness | false apologies and missed late orders, re-measured from `apology.deliveries` | the on-call, weekly job (at x10: per store and hour) |
| the lines (5 min, 15 min) and the voucher rule (risk 0.30, spend 60 EUR) | the held-out comparison, voucher share per segment and district | the customer care lead, quarterly, with the business owner |
| the message's wording | complaints per 100 late orders after a message | the customer care lead, quarterly (two wordings tested on the held-out logic) |
| customers learning the rule | vouchers per customer, customers with 2+ voucher-eligible late orders | the business owner, monthly report |
| the voucher cap against the volume | spend vs cap, kept customers' value | the customer care lead, monthly |

## A new version of the model (or prompt, or rules)

- **The bar, set in advance:** the new churn model, scored in the shadow on all customers, may move the
  voucher-eligible customers by at most 20% and the PSI on the scores must stay under 0.25 (`voucher_shadow.py`);
  and lab 7's gate: better on everyone, no group (new customers, each store) losing more than 0.02 of AUC. Checked
  for new and established customers and for each store. A rule change (the lines, the risk or spend line) is
  checked the same way: last month's deliveries replayed under the new rule, vouchers counted before and after.
- **How it reaches customers:** in the shadow for a week (churn's `SHADOW_MODEL`: it scores, it is logged, it
  decides nothing), then a canary (10% of customers, by a hash of the customer) for a week, watching vouchers a
  day by model version and false apologies, then everyone. The model version is on every gesture, so any voucher
  can be traced to the model that decided it.
- **How we go back:** one step: churn restarted on the previous model (`CHURN_MODEL_PATH` unset): measured 4 s until it served churn-xgb 1.0 again (switching to 1.1 took 3 s); the
  daily voucher cap limits the damage meanwhile. Who signs: the operations owner (Benjamin), with the customer care
  lead for the voucher bill.

## At ×10

- **What breaks first: the watcher.** It asks route for EVERY live order every 2 s: about 30 live orders today, about
  300 at x10, so 150 ETA calls a second, and its 68 ms loop grows toward its 2 s period; the hub's snapshot grows
  too. Change: route publishes "turned late" itself when it recomputes an ETA (an event on Pub/Sub in the cloud,
  the teacher's "route emits"), and the watcher disappears; or, cheaper first, one watcher per store and a 10 s
  period (2.5 Popote min: still far inside the 5 min line).
- **Then notify at the 19:00 peak (x100):** a storm of messages at once; the relay's rate limit (20 a second) holds
  them in the outbox and the time to live drops the ones that would come too late; notify keeps its keys in Redis
  instead of its memory.
- **The workers** scale by copies (`--scale apology-worker=N`): they share nothing but the queue and the db.
- **The database** sees about 3 writes per late order: 2,000 a month today, 20,000 at x10: far from a limit.
- **The vouchers** grow with the orders: the cap is set per order (about 0.06 EUR), and the held-out comparison
  becomes readable in about two months (BUSINESS.md).
