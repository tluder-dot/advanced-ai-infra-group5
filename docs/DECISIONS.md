# Decisions

Owner: shared, each member writes the decisions of their part (Jane Galthie, Benjamin Rasson, Till Lüder)

Two parts: **our numbers** first (what we measured), then **one entry per decision** (why we chose it). The
decisions point at the numbers instead of repeating them.

Where the numbers come from:
- **History**: `python3 docs/measure_late_orders.py` on the course's customers (`world/data/customers.json`:
  2,000 customers, 33,364 orders over 12 months, the world's "today" is 6 Nov 2026).
- **Run 1130-171553**: `packaged_app` running on a MacBook (8 GB, Docker Desktop) on Mon 30 Nov 2026, from
  Popote 17:45 to 22:00 (about 17 real minutes); every table of that run is exported in
  `docs/evidence/run-1130-171553/` (`deliveries.csv`, `gestures.csv`, `outbox.csv`, `report.json`, `summary.json`,
  `drills.md`). The simulated city is busier than the history (about 570 orders a day instead of 78) and its
  dinner rush is harsher: a third of its deliveries were late.
- **Generator**: `python3 packaged_app/apology/abtest.py` (seeded, 300 worlds).

---

## Our numbers

### Module 1: churn and its profile store (S1), and the model check (S6)

| What we measured | Before | After | Where and how | Date |
| --- | --- | --- | --- | --- |
| churn risk lookup, 200 customers (p50 / p95) | 3.8 / 5.4 ms (profile from db, Redis empty) | 1.3 / 2.3 ms (profile from Redis) | 200 GET /customers/{id}/risk from the apology container | 30 Nov |
| a late order's message with churn down | (would wait for churn) | sent anyway, 5 of 5, logged "risk unknown"; 4 deliveries got "no voucher: risk unknown" | `drills.py churn-down 40`, drills.md #2 | 30 Nov |
| new model churn-xgb 1.1 vs churn-xgb 1.0, PSI on the scores of 2,000 customers | - | 0.524 (a big shift) | `voucher_shadow.py` in the shadow, drills.md #7 | 30 Nov |
| voucher-eligible customers (risk >= 0.30 and 90-day spend >= 60 EUR) | 338 with churn-xgb 1.0 | 414 with churn-xgb 1.1 (+22%) | same | 30 Nov |

What surprised us: the new model moves the voucher bill by a fifth **while its AUC on its own training data
looks fine (0.85)**: nothing in its card warns that it would pay 76 more customers.

### Module 2: route and notify (S3): calling an order late, and telling her

False "late" calls, measured on the run (222 orders seen before their delivery, 70 of them 5+ min late). A
threshold "fires" for an order when the worst prediction made for it while on its way reached it; the
predictions are the real ones of the run, without any drill factor (`report.json`).

| Predictor, trigger | Messages per 100 orders | Really late among those called | Late orders (5+ min) caught |
| --- | --- | --- | --- |
| route's ETA (map x 1.74, p90), 5 min | 40.1 | 91% (8 of 89 on time: false apologies) | 100% |
| route's ETA (p90), 8 min | 35.1 | 99% (1 false) | 100% |
| **median ride (map x 1.31, p50), 5 min** | **35.1** | **100% (0 of 78 false)** | **100%** |
| median ride (p50), 10 min | 29.7 | 100% | 94% |
| median ride (p50), 15 min | 26.6 | 100% | 84% |

| What we measured | Value | Where and how | Date |
| --- | --- | --- | --- |
| minutes from "late" to the message sent to notify (91 messages) | p50 0.18 s, p95 9.3 s, max 41 s (during the notify outage); 93.4% within 8 real s = 2 Popote min (SLO: 95%) | `outbox.csv`: sent_at - detected_at | 30 Nov |
| how long before the courier the message arrived (p50) | 110 real s = 27 Popote min | dashboard "lead", deliveries joined to outbox | 30 Nov |
| messages sent after the order was delivered | 0 of 91 (tightest: 20 real s = 5 Popote min before) | SQL on outbox and deliveries, drills.md #1 | 30 Nov |

What surprised us: **route's ETA is the right number to SHOW** (it promises what 9 rides in 10 achieve) **but the
wrong one to DECIDE an apology**: it calls 9% of orders late that arrive on time. The median ride does better
here (D2).

### Module 3: the queue, the outbox and the workers (S4)

| What we measured | Before (what could go wrong) | After | Where and how | Date |
| --- | --- | --- | --- | --- |
| notify stopped 41 s (10 Popote min) at the peak | messages lost or sent late | 0 lost, 26 retries, 6 waiting at most (oldest 40.5 s), drained 12 s after notify came back, 0 sent after the courier | `drills.py notify-down 40`, drills.md #1 | 30 Nov |
| the same "turned late" event pushed twice | two messages | 1 gesture (`duplicates_blocked: 1`) | `drills.py duplicate`, #3 | 30 Nov |
| a worker killed after its commit, before "done" | two gestures, or none | 1 gesture: back in line after its 10 s lease, blocked by the key; recovered in 12 s | `drills.py worker-crash`, #4 | 30 Nov |
| the relay killed after sending, before recording | two messages | 1 message: sent again with the same key, notify answered "duplicate" | `drills.py relay-crash`, #5 | 30 Nov |
| every ETA x2 for 30 s (8 Popote min): a broken input | wrong vouchers | 23 orders called late; of the 15 delivered: 14 on time (false apologies), **0 vouchers** | `drills.py broken-eta 2 30`, #6 | 30 Nov |

What surprised us: the **relay's own backoff** (up to 30 s between tries) is what made notify's return take 12
s to drain, not the queue: the backoff protects notify, and costs 3 Popote minutes after an outage.

### The whole product

| What we measured | Value | Where and how | Date |
| --- | --- | --- | --- |
| memory of all boxes at rest (`docker stats`) | 677 MiB for 12 boxes (db 250, churn 82, hub 52, route 50, notify 41, apology API 45, watcher 36, 2 workers 33 each, relay 33, 2 Redis 11 each) | `docker_stats.csv` | 30 Nov |
| one request end to end ("turned late" to the message given to notify) | p50 0.18 s, p95 9.3 s (the outage included) | `outbox.csv` | 30 Nov |
| the watcher's loop, every 2 s, about 20 to 40 live orders | 68 ms per loop | `summary.json` (watch.loop_ms) | 30 Nov |
| first start on a fresh clone (no build cache) | 91 s (83 s build, 8 s until all healthy); `down -v` left nothing | `packaged_app/README.md` | 30 Nov |
| under a surge | not measured with the Traffic panel: its fake orders go to `orders`, a box this product leaves out; the closest storm is the broken-ETA drill (23 late calls in 30 s, all handled, the 20 messages/s rate limit never reached) | drills.md #6 | 30 Nov |

Which box is the first to suffer, and how did you see it? **notify**: when it stops, the outbox's oldest
unsent message ages (40.5 s at worst, on the dashboard) while everything upstream keeps working. At x10, the
**watcher** comes first (it asks route for every live order every 2 s): OPERATIONS.md, "At x10".

### The business numbers (history and generator)

| What we measured | Value | Where and how |
| --- | --- | --- |
| customers lost (no order within 30 days) after a late order (> 5 min) / after an on-time one | 18.1% / 9.7% | measure_late_orders.py |
| ... after 5-15 min late / after more than 15 min late | 14.8% / 23.8% | same |
| ... after a late order with a complaint / without | 30.2% / 14.6% (22 complaints per 100 late orders) | same |
| late orders a month (last 3 months): more than 5 / 10 / 15 min late | 214 / 128 / 72 | same (its last lines) |
| held-out orders needed to see 18.1% -> 14.0% (95%, power 80%, 1 in 5 held out) | 833: 19.5 months at today's volume, 1.9 months at x10 | abtest.py |
| power of the comparison after 2 / 3 months at x10, with the planted effect | 83% / 95% (no effect planted: 1 to 4% false alarms) | abtest.py, 300 seeded worlds |

---

## The decisions

One entry per decision, grouped by owner (the business, then the architecture, then the operations, the
order of the oral); each says its date. The numbers are the IDs the other documents point at.

<!-- Jane Galthie's decisions: D1, D4, D5, D6 -->
### D1 · One definition of late: past the 30-minute promise; a message from 5 min, a voucher from 15 min, measured at the door (Jane Galthie)

Date and session: 17 Nov (S3 plan), settled 30 Nov after the run.

**The decision.** Late means delivered more than 30 minutes after the order (the promise every customer sees);
the honest message goes when an order is predicted 5+ min late, a voucher is only considered once the order has
REALLY arrived 15+ min late.

**The options we dropped.** One threshold for both (5 min: a voucher on 214 orders a month, 855 EUR at 5 EUR to
treat 171, the whole value of the target; 15 min: the 14.8% who leave after 5-15 min get nothing). A voucher on
the prediction (the broken-ETA drill: 14 of 15 calls arrived on time: every one would have been paid). The 10-min
line of our first plan (S3 log): it misses 6% of the orders that end 5+ min late (table above).

**Our number.** Customers start to leave from 5 min late (14.8% vs 9.7% on time) and twice as many after 15
(23.8%). Messages are 0 EUR each; the voucher line at 15 min puts at most 58 treated orders a month in front of
the voucher rule (72 x 80%).

**What breaks first.** Customers learn the rule ("15 min late = maybe 5 EUR") and complain to get it: watched as
vouchers per customer and repeat voucher customers (OPERATIONS.md, what ages).

**With ten times more customers.** Same lines; at x10 the held-out comparison can re-test them (an A/B on the
voucher line itself, 15 vs 20 min) in about two months.

---

### D4 · A 5 EUR voucher, only for customers worth it, under a hard cap (Jane Galthie)

Date and session: 19 Nov (S5 curveball), settled 30 Nov.

**The decision.** Popote's own amount (5 EUR, never more), for an order 15+ min late at the door, if her churn
risk is 0.30 or more AND she spent 60 EUR or more in 90 days; never twice in 30 days; and a hard daily budget that
STOPS the spend.

**The options we dropped.** A voucher for every late order (D1: 855 EUR a month, the whole value). A voucher sized
by risk, 5 to 20 EUR (the S5 curveball: money set by a model; and harder to cap). No voucher at all (we lose the
customers who need more than words; the held-out comparison will tell if the message alone is enough).

**Our number.** In the run, 10 vouchers (50 EUR) for 44 treated orders 15+ min late (23%): 26 refused on low risk,
4 on low spend, 4 on "risk unknown" (the churn drill). Expected at Popote's real volume: 23% of 58 = about 13 a
month, 67 EUR, under a 150 EUR monthly cap (BUSINESS.md).

**What breaks first.** A new churn model moves who passes the risk line (+22% eligible in the shadow test): the
cap holds the bill, the shadow check stops the model (D7).

**With ten times more customers.** The same rule; the cap scales with orders (about 0.06 EUR per order), and the
risk line is re-tuned on the held-out results.

---

### D5 · The message is a template, not a language model (Jane Galthie)

Date and session: 19 Nov (S5).

**The decision.** One fixed, honest sentence filled with her first name and the predicted minutes; no money is
ever promised in it (the voucher has its own message, after the delivery).

**The options we dropped.** A hosted LLM writing each apology (about 0.0012 EUR a message, S5 slide 29: 0.26 EUR a
month for 214 messages, cheap, but it can invent a refund, and her data leaves Popote). Our own model (about 570
EUR a month for a GPU, S5: 0.14 EUR per message at our volume).

**Our number.** 0 EUR per message; 0.18 s median from "late" to notify (Module 2): a model would add about 4 s
(S5 slide 16).

**What breaks first.** The wording ages: if complaints after a message do not fall, we test a second wording
against the first (the held-out comparison, again).

**With ten times more customers.** Still a template (one per language when Popote leaves Paris).

---

### D6 · One late order in five held out, by a hash of the order; the effect proved on a generator first (Jane Galthie)

Date and session: 17 Nov (S3), sized 30 Nov after Thomas's feedback.

**The decision.** 20% of late orders get nothing, chosen by sha256 of the order key (a retry or another worker never
changes the group); the comparison mechanism is proved now on a seeded generator with a planted effect, and the
real effect is read when enough held-out orders exist.

**The options we dropped.** Half held out (1,255 per group: still 11.7 months at today's volume, and half of the
late customers left without a word). No held-out group, "before and after" (the lateness itself changes month to
month: nothing could be proved). random() at decision time (a retry could move an order from one group to the
other).

**Our number.** 833 held-out orders needed: 19.5 months at today's 43 a month, 1.9 at x10; the generator finds the
planted effect in 83% of worlds at 2 months, 95% at 3, and stays at 1-4% false alarms with no effect.

**What breaks first.** Patience: 19 months is longer than anyone will wait at today's volume. We read a faster
signal on the way (complaints per 100 late orders, 22 today) and say plainly it is not the proof.

**With ten times more customers.** The real comparison is read in about two months.
<!-- end of Jane Galthie's decisions -->

---

### D2 · Decide "late" with the median ride, not route's p90 ETA (Till Lüder)

Date and session: 30 Nov (S3 bricks, measured on the run).

**The decision.** The watcher predicts lateness with the median ride (map x 1.31) and fires at 5 min; route keeps
its p90 ETA for what the customer is shown.

**The options we dropped.** Route's p90 ETA at 5 min (9% false apologies). Route's p90 at 8 min (1 false, and 5
more messages per 100 orders than the median at 5). The city's own ETA (the simulation's truth: no real system
has it).

**Our number.** Module 2's table: median at 5 min: 35.1 messages per 100 orders, 0 false of 78, every 5+ min late
order caught.

**What breaks first.** The 1.31 ratio ages with the city (new couriers, road works): a rising share of false
apologies is the alarm (dashboard "Were they really late?"). On only 222 orders, 0 false is not "never": the
monthly report re-measures it.

**With ten times more customers.** Learn the ratio per store and hour from the deliveries table each week (the S3
"factors" step), instead of one number for the city.

---

### D3 · A queue, a transactional outbox and one key per order and stage, rather than direct calls (Till Lüder)

Date and session: 18 Nov (S4), built and drilled 30 Nov.

**The decision.** The watcher puts one job per order and stage on a Redis queue (emit once, atomically); a worker
writes the gesture AND the message to send in one Postgres transaction, keyed (order, stage); a relay sends the
outbox to notify with that key, and notify refuses a key it has already sent.

**The options we dropped.** Direct calls watcher -> notify (one slow or down notify blocks the watcher, and a
retry sends twice). A log (Kafka: about 220 EUR a month managed, S7 slide 27, for 214 events a month). Pub/Sub on
the laptop (no local twin; it is our cloud choice, CLOUD.md).

**Our number.** Module 3: duplicate event, worker killed, relay killed: one gesture and one message each time;
notify down 41 s: nothing lost, nothing late.

**What breaks first.** notify restarted (not stopped) forgets its keys (in memory): a message re-sent right after
a notify restart could arrive twice. The queue Redis full (32 MB, noeviction): the watcher cannot emit, late
orders go without a message (alert: queue depth, OPERATIONS.md).

**With ten times more customers.** Same pattern; notify keeps its keys in Redis with a TTL, and the watcher gives
way to route emitting "turned late" itself (OPERATIONS.md, At x10).

---

<!-- Benjamin Rasson's decisions: D7, D8, D9 -->
### D7 · A new churn model passes a bar set in advance, in the shadow, before it can move a voucher (Benjamin Rasson)

Date and session: 20 Nov (S6), drilled 30 Nov.

**The decision.** Before a new churn model answers, it scores every customer in the shadow; it may go to a canary
only if the voucher-eligible customers move by 20% or less AND the PSI on the scores stays under 0.25, the bar
written before the test. The model version is stored on every gesture, and the daily voucher cap stays on.

**The options we dropped.** Trust the gate on AUC alone (churn-xgb 1.1 looks fine on AUC and moves the bill by
+22%). Ship and watch the bill (a month of vouchers to the wrong people first, S6 slide 24). Freeze the model
forever (it ages: S6 slide 20).

**Our number.** churn-xgb 1.1: PSI 0.524, eligible 338 -> 414 (+22%): FAIL, it does not go live without a person
signing (drills.md #7); the check takes 11 s.

**What breaks first.** A model that passes the bar but shifts the vouchers inside one group (new customers): the
dashboard's "vouchers by churn model" table, per segment.

**With ten times more customers.** The same check per store and per segment, nightly, on yesterday's real lookups.

---

### D8 · A message that would arrive after the courier is dropped, never sent late (Benjamin Rasson)

Date and session: 18 Nov (S4), drilled 30 Nov.

**The decision.** Each message carries a time to live (her ETA at the moment we called it late); the relay also
asks the city whether she is already delivered; past either, the message is dropped and counted.

**The options we dropped.** Send it anyway (an apology after the doorbell rings: worse than nothing). Hold all
messages while notify is down and send none after (we lose the useful ones that are still in time).

**Our number.** notify down 41 s at the peak: 9 messages sent after it came back, 0 dropped, **0 sent after a
delivery** (drills.md #1).

**What breaks first.** An outage longer than her remaining ride: those messages are dropped (counted on the
dashboard): the customer gets nothing, exactly like the held-out group.

**With ten times more customers.** The same rule; a longer outage at x10 means more drops, the alert fires on the
outbox's oldest message (OPERATIONS.md).

---

### D9 · When churn does not answer, the message still goes, without a voucher ("risk unknown") (Benjamin Rasson)

Date and session: 18 Nov (S4 degraded modes), drilled 30 Nov.

**The decision.** The worker asks churn with a 1 s timeout; no answer means "risk unknown": the honest message goes
as usual, the voucher is refused and the reason is logged.

**The options we dropped.** Wait for churn (late orders pile up while churn is down; the message is late). A
voucher for everyone while churn is down (the curveball of S5: money nobody decided). The last known score
(another copy to keep fresh, for a few minutes a year).

**Our number.** churn down 42 s: 5 messages sent with "risk unknown", 4 vouchers refused for that reason (drills.md
#2); churn normally answers in 1.3 to 3.8 ms (Module 1), far under the 1 s timeout.

**What breaks first.** A customer who should have had a voucher during the outage gets none: rare (minutes a
year) and logged; she still got the message.

**With ten times more customers.** Two copies of churn behind the load balancer (S3) before any fallback.
<!-- end of Benjamin Rasson's decisions -->
