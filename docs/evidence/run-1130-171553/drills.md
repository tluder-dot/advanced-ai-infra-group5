# Drills on the running product, run 1130-171553 (Mon 30 Nov 2026, MacBook, 8 GB, Docker Desktop)

Each drill was run with `python3 drills.py <drill>` from `packaged_app/`, during the city's evening peak
(Popote 20:16 to 21:00). 1 real second = 15 Popote seconds. The SUMMARY lines are copied as printed.

## 1. notify down for 41 real s (10 Popote min), Popote 20:16 to 20:26

```
   7.0s  Popote 20:18  sent   45  waiting   1  oldest   1.5s  dropped   0  retried   2
  39.5s  Popote 20:26  sent   45  waiting   6  oldest  34.0s  dropped   0  retried  25
== notify back after 41 s; watching until the outbox is empty
  54.1s  Popote 20:30  sent   54  waiting   0  oldest   0.0s  dropped   0  retried  26
== back to normal 12 s after notify returned; Popote 20:30
SUMMARY {"service": "notify", "down_s": 41, "worst_oldest_unsent_s": 40.5, "messages_sent": 9,
         "messages_dropped_ttl": 0, "counters": {"send_failed": 26, "sent_message": 9, ...}}
```
Then, on every message of the run: 54 sent, **0 sent after the delivery**, the tightest one 20.1 real s
(5 Popote min) before the courier (SQL on apology.outbox joined to apology.deliveries).

## 2. churn down for 42 real s (10 Popote min), Popote 20:33 to 20:44

```
SUMMARY {"service": "churn", "down_s": 42, "worst_oldest_unsent_s": 0, "messages_sent": 5,
         "messages_dropped_ttl": 0, "counters": {"risk_unknown": 9, "sent_message": 5, ...}}
```
5 honest messages still sent, logged `risk_unknown = true`; 4 deliveries decided "no voucher: risk unknown".

## 3. The same "turned late" event twice (Popote 20:46)

```
{'pushed_again': '1130-171553:L-0175'}
SUMMARY {"drill": "duplicate", "counters": {"duplicates_blocked": 1, "duplicates_injected": 1, ...},
         "messages_sent_meanwhile": 0}
```

## 4. A worker dies after its commit, before "done" (Popote 20:46)

```
== the process died at 6 s; watching recovery (lease 10 s)
SUMMARY {"drill": "worker_after_commit", "recovered_after_s": 12, "counters": {"crashed_worker_after_commit": 1,
         "reaped": 1, "duplicates_blocked": 1, ...}}
```
The job came back after its 10 s lease; the second try hit the primary key (order, stage): one gesture.

## 5. The relay dies after sending, before recording (Popote 20:51)

```
== the process died at 4 s; watching recovery (lease 10 s)
SUMMARY {"drill": "relay_after_send", "recovered_after_s": 12, "counters": {"crashed_relay_after_send": 1,
         "sent_duplicate_refused": 1, "sent_message": 3, ...}}
```
The next relay sent the same row again with the same key; notify answered "duplicate": she got it once.

## 6. Every ETA x2 for 30 real s (8 Popote min): a broken or stale input (Popote 20:58)

```
SUMMARY {"drill": "eta x2.0 for 30s", "late_calls_during_drill": 23, "called_in_drill_delivered": 15, ...}
```
| Called late during the drill, delivered | on time (false apologies) | late under 5 min | late 5 min or more |
| --- | --- | --- | --- |
| 15 | 14 | 1 | 0 |

Vouchers given to those 15 orders: **0** (the voucher waits for the real delivery time).

## 7. A new churn model (churn-xgb 1.1, retrained by lab 7's retrain.py), in the shadow on 2,000 customers

```
$ docker compose exec churn python voucher_shadow.py /app/models/challenger.json
2000 customers scored by both: champion churn-xgb 1.0, challenger churn-xgb 1.1
mean risk 0.587 -> 0.630; risk >= 0.3: 1392 -> 1487
PSI on the scores: 0.524 (BIG SHIFT)
voucher-eligible customers (risk >= 0.3, 90-day spend >= 60 EUR): 338 -> 414 (+22%; 88 in, 12 out)
THE BAR (set before): move <= 20% and PSI < 0.25: FAIL: it does not go live without a person signing
```
(10.9 s for the whole check.)

## 8. Rolling churn to the new model and back (the rollback of drill 7)

```
$ CHURN_MODEL_PATH=/app/models/challenger.json docker compose up -d --wait churn   # 3 s, serving churn-xgb 1.1
$ docker compose up -d --wait churn                                                # 4 s, serving churn-xgb 1.0 again
```
