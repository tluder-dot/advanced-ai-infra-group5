# Cloud plan

Owner: Till Lüder   Cloud provider: Google Cloud, region europe-west1 (Belgium)

A plan on paper: we deploy nothing. The question: "Your CTO wants Popote in the cloud next month with 300 EUR a
month. What runs where, what stays off, what is public and what is private?", answered for **our** product. Every
price is from Google Cloud's own pricing pages, read on **30 Nov 2026** (`docs/evidence/prices-2026-11-30.md`);
Google lists USD, and we count 1 USD as 1 EUR (a cautious upper bound). Volumes are Popote's real ones (history:
2,329 orders, 214 late orders a month), not the simulated city's.

## Which provider, and why this one rather than another

- **Google Cloud, against AWS.** Our product does very little work (about 8 late orders a day, a few database
  writes each) but must be there at 19:00: Cloud Run bills per request with a free tier (180,000 vCPU-seconds,
  360,000 GiB-seconds and 2 million requests a month) and can still keep one instance on when we ask; Cloud SQL
  runs the Postgres we already use; the course's labs and Terraform (lab 7: churn on Cloud Run in europe-west1) are
  on Google Cloud, so the team knows the tools. AWS has the same shapes (App Runner or Fargate, RDS, SQS); we did
  not price it (no dated price, no claim), and the exit stays cheap: our boxes are containers and our data is
  standard Postgres (S7: lower the exit bill with containers and standard SQL).
- **europe-west1 (Belgium), against europe-west9 (Paris).** Both are in Cloud Run's cheapest tier (Tier 1) and in
  the EU: personal data (first names, risk, spend) never leaves the EU. Belgium is where the course's Terraform
  points and has every service we need; Paris would be fine too (a decision written down, not a default).

## What moves, what stays on premise

- **Moves:** the apology's own boxes (the watcher, the workers, the relay, the dashboard), churn, and the database
  they share. route and notify are Popote's delivery and messaging services: they move with the rest of Popote, and
  we only count what our product adds to them.
- **Stays on premise (the laptop):** the hub (it is the course's SIMULATED city; in the real Popote the orders come
  from Popote's own systems), `drills.py` and `abtest.py` (our test bench), and the whole compose stack as the
  team's test environment: every change is drilled there before it reaches the cloud.
- **Changes on the way:** the queue moves from Redis into a table of the same Postgres (no Memorystore, below);
  churn reads profiles straight from Postgres (3.8 ms p50 measured without a cache: at a few lookups an hour, a
  cache buys nothing); the watcher looks every **30 real seconds** (it looks every 2 s on the laptop because the
  simulated city runs 15 times faster: 2 real s there = 30 Popote s; same freshness).

## Box by box

| Box | Managed or run by you | Which service | Scale to zero or always on | Public or private | Cost per month |
| --- | --- | --- | --- | --- | --- |
| apology core: watcher + worker + relay (3 processes, 1 container) | our container on a managed platform | Cloud Run service, instance-based billing, 1 vCPU, 512 MiB, min = max = 1 instance | **on during opening hours** (11:00-24:00, 13 h), zero at night: two Cloud Scheduler jobs set min instances to 1 and back to 0 | private (no ingress) | 13 h x 30 days = 1,404,000 s x ($0.000018 CPU + 0.5 GiB x $0.000002 memory) = **$26.68** |
| apology dashboard and API | our container, managed platform | Cloud Run, request-based billing, max 1 | scale to zero | private: Popote staff only (a Google group with the invoker role) | a few thousand requests: inside the free tier, **$0** |
| churn | our container, managed platform | Cloud Run, request-based billing, max 2 | scale to zero (a cold start: 0.4 to 1.2 s, S6 slide 43) | private: invoker = the apology core's service account only | about 250 lookups a month: inside the free tier, **$0** |
| route (Popote's), what we add | Popote's | Cloud Run | as Popote runs it | private | the watcher's ETA calls: about 3 live orders on average x one call per 30 s x 13 h x 30 days = 140,000 requests: inside the free tier, **$0** |
| notify (Popote's), what we add | Popote's | Cloud Run + Apple/Google push | as Popote runs it | private | about 240 messages a month: **$0** |
| database: the history, the apology's tables AND its job queue | managed | Cloud SQL for PostgreSQL, Enterprise, db-g1-small (shared core, 1.7 GiB; ours used 250 MiB), 10 GiB SSD, private IP | always on (a database cannot scale to zero) | private (no public IP) | db-g1-small: $0.035 x 730 h = **$25.55** (europe-west1, read 30 Nov); + 10 GiB SSD and about 2 GiB of backups: **[to read]** (about $1.90 at the default region's rates) |
| nightly and monthly jobs (PSI on yesterday's scores, the "did it pay?" report) + the two opening-hours switches | managed | Cloud Run jobs + Cloud Scheduler (4 jobs) | run, then stop | private | seconds of compute: $0; Scheduler: 3 jobs free + 1 x $0.10 = **$0.10** |
| secrets (database password, push key) | managed | Secret Manager | - | private | 2 active versions of the 6 free, accesses under the 10,000 free: **$0** |
| logs | managed | Cloud Logging | - | private | a few MiB a month, under the 50 GiB free per project: **$0** |
| alerts (7, OPERATIONS.md) | managed | Cloud Monitoring alerting policies | - | private | 7 metric references x $0.35 = **$2.45** |
| container images | managed | Artifact Registry, europe | - | private | about 0.7 GiB, 0.5 GiB free, then about $0.10 per GiB-month: **about $0.02** |
| **vouchers** (not cloud: the product's real bill) | - | - | - | - | expected 13 x 5 EUR = **67 EUR**; hard cap **150 EUR** (BUSINESS.md) |

**Why managed, or not.** We run no machine ourselves: a VM running Postgres and Redis would be cheaper on paper but
we would patch it, back it up and restore it ourselves (S4: "a backup nobody has restored is not a backup"), and wake
up at 19:05 for it. What we lose: control of the machine and the Postgres version's timing; Cloud SQL's
shared-core types (db-f1-micro, db-g1-small) are not covered by its SLA (page note), which we accept at 2,000
customers (99%, S4: about 7 hours a month) and change at x10 (a dedicated core, below).

## The network

- **The front door:** our product has none of its own: customers never call it, they receive a message through
  notify. The only page is the staff dashboard, reached through Google sign-in (a Google group holding Cloud Run's
  invoker role); Popote's own front door (its load balancer, S3) stays Popote's.
- **Private:** every box. Cloud Run services take no public traffic (ingress "internal"); Cloud SQL has a private
  IP only. Each box has its own service account with the least rights (S6 slide 38):

  | Service account | May call / may read |
  | --- | --- |
  | apology-core | Cloud SQL client (the apology schema, read-write); invoke churn, route, notify; read the two secrets |
  | churn | Cloud SQL client (customers and orders, read-only role) |
  | apology-dashboard | Cloud SQL client (the apology schema, read-only role) |
  | staff (a Google group) | invoke the dashboard only |
  | nightly jobs | Cloud SQL client (read-only), write their report |

```
   PUBLIC                          |  PRIVATE (europe-west1, no public address)
                                   |
   Popote staff -- Google sign-in -+-> apology dashboard --read--> Cloud SQL (private IP)
                                   |                                  ^      ^
   her phone <-- Apple/Google push <-- notify <-- apology core -------+      |
                                   |              |   \--> churn ------------+
                                   |              \--> route (ETA)
```

## Scale to zero, cold starts

- **May sleep:** the dashboard (the first page after a sleep waits about a second); churn (the first lookup after a
  sleep may take 0.4 to 1.2 s, S6, against our 1 s timeout: at worst that one voucher decision says "risk unknown",
  the message still goes, and customer care can grant it by hand); the nightly jobs.
- **Must stay on: the apology core during opening hours**: the watcher must look at every order every 30 s from the
  first order to the last; nobody waits at night, so it sleeps from midnight to 11:00 (a clock caps how long, S6).
  Keeping churn warm instead (min 1 instance, idle rates $0.0000025 per vCPU-second and per GiB-second) would cost
  2,592,000 s x ($0.0000025 + 0.5 x $0.0000025) = $9.72 a month: dropped, the fallback is good enough at our size.
- The database is always on: 730 hours a month, the line we cannot put to sleep.

## The cost

| Line | Per month |
| --- | --- |
| Cloud SQL, db-g1-small | $25.55 |
| Cloud SQL storage (10 GiB SSD) and backups (about 2 GiB) | **[to read in europe-west1]** (about $1.90 at the page's default-region rates) |
| apology core, Cloud Run, opening hours | $26.68 |
| alerts | $2.45 |
| Cloud Scheduler (4 jobs) | $0.10 |
| Artifact Registry | $0.02 |
| dashboard, churn, route and notify calls, logs, secrets | $0 (free tiers) |
| **cloud total** | **$54.80 + Cloud SQL storage (about $57)** |
| vouchers | 67 EUR expected, 150 EUR at most (hard cap) |
| **everything** | **about 124 EUR a month expected; about 207 EUR at the voucher cap** |

- **Does it fit in 300 EUR?** Yes: about 124 EUR expected, about 207 EUR even when the vouchers hit their cap; the
  ~90 EUR left is the margin for a bad month (a second churn copy, more logs).
- **The biggest line:** the vouchers (the business), then the database and the apology core (the cloud). What would
  halve the cloud: route publishing "turned late" itself (S6 events, the x10 plan): the core then scales to zero
  and costs cents; or db-f1-micro (0.6 GiB, shared core) for the database.
- **What stops the bill, rather than only warning:** the voucher cap in the code (a daily budget, under a lock: it
  refuses the voucher, D4); max instances on every Cloud Run service (core 1, churn 2, dashboard 1: a bug cannot start
  a hundred copies, S3); a fixed Cloud SQL size (it does not grow on its own); the opening-hours clock on the core.
  **What only warns:** budget alerts at 50%, 90% and 100% of 300 EUR, read by the operations owner (Benjamin).

## Each decision, its three prices (technical, financial, business)

| Decision | Technical price | Financial price | Business price |
| --- | --- | --- | --- |
| Cloud Run for our containers, not GKE or a VM | less control over the machine; a cold start on boxes that sleep | $26.68 for the core, the rest in the free tier (GKE's control plane alone is about $73 a month, S4 slide 48) | none: the product behaves as on the laptop |
| The queue in Postgres, not Memorystore or Pub/Sub | a code change (the queue functions on a table, FOR UPDATE SKIP LOCKED); one store to watch instead of two | 0 more (Postgres is paid, S7 slide 27); Memorystore would bill every hour, all month (its smallest Valkey node: [europe-west1 price to read]) | none at 8 late orders a day; at x10 the queue becomes Pub/Sub (route emits) |
| Cloud SQL, not Postgres on our own VM | its version and maintenance windows are Google's; no SLA on shared core | $25.55 a month (db-g1-small): the largest fixed cloud line | backups and restores are tested by Google, not by a team of three |
| The core on during opening hours only | two scheduled switches to keep right (an alert if the watcher's heartbeat is missing at 11:05) | $26.68 instead of $49.25 always on | none: no orders at night |
| churn may sleep | the first lookup after a sleep may be "risk unknown" | $0 instead of $9.72 | rarely a voucher not given automatically (customer care can) |
| europe-west1, not a US region | none | Tier 1, the same as us-central1 for Cloud Run | personal data stays in the EU (GDPR) |

## What we would watch

- **The first three numbers on the day we go live, and their alert:** (1) minutes from "late" to her phone, p95
  (alert: under 95% within 2 minutes in the hour); (2) the outbox's oldest unsent message (alert: over 60 s);
  (3) vouchers a day by churn model version (alert: +50% vs the 7-day mean, or a new version appears).
- **If the bill doubled, first:** read the billing report by service (Cloud Run instance time, Cloud SQL, logs); the
  likeliest culprits are the core left on at night (the clock job failed), a Cloud Run service whose max instances
  was raised, or logs over the free 50 GiB (a loop logging every order); then the voucher spend against its cap.
