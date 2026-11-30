# Popote · the late-delivery apology

Group: Group 5   Owner of `packaged_app/`: Till Lüder   Modules: churn (S1), route and notify (S3), the queue,
the outbox and the workers (S4), with the model check of S6

When a Popote order is going to be late, the customer gets an honest message before she asks; once it has
really arrived 15 minutes late or more, the customers worth keeping also get a 5 € voucher; one late order in
five is held out, so we can prove the gesture works.

## Start it (one command)

```bash
cd packaged_app
docker compose up -d --build --wait
```

Nothing to download by hand, no model file. It takes about a minute and a half the first time (measured on a
fresh clone, 30 Nov 2026, MacBook with 8 GB and Docker Desktop: 83 s to build every image with no cache, then
8 s until every box is healthy), plus, on a laptop that has never pulled them, the download of the base images
(Python, Postgres, Redis: about 700 MB). 12 boxes, about 680 MB of memory once running.
`docker compose down -v` leaves no container, volume or network behind (checked on the same fresh clone).

## Open

- http://localhost:8007: **the apology dashboard** (the late calls, the messages, the vouchers and their cap,
  the minutes from "late" to her phone, the safety nets, the drill buttons)
- http://localhost:8000: the Popote Control Room (the city: map, orders, couriers; the Phone panel; the
  System panel, where `apology` has its row)

The city starts at 17:45 (Popote time runs 15 times faster: one real minute is 15 Popote minutes). It is
calm until about 19:00, five real minutes after the start: the first late orders come with the dinner rush.

## Three things to try

1. **Watch an apology happen.** On the dashboard, wait for the dinner rush (about 5 real minutes): orders are
   called late while still on their way ("Latest decisions"): about 4 in 5 get an honest message (sent in
   under a second), 1 in 5 is held out (the comparison group). When a called order reaches the door 15+ minutes
   late, a voucher follows, or not, and the table says why (low risk, low spend, the daily cap...).
2. **Stop notify at the peak, and watch nothing get lost.**
   ```bash
   python3 drills.py notify-down 40      # or by hand: docker compose stop notify ... docker compose start notify
   ```
   The messages wait in the outbox ("waiting" grows), the relay retries; when notify is back they go out
   in seconds, and a message that would arrive after the courier is dropped, never sent late.
3. **Break it on purpose, from the dashboard's Drills buttons:** kill a worker after its commit, kill the
   relay after a send, send a "late" event twice: each time she gets ONE message ("Safety nets" counts what
   was blocked). "Broken ETA ×2 for 30 s": a wave of false apologies, and not one voucher.

More: `python3 drills.py churn-down 40` (the message still goes, "risk unknown", no voucher),
`python3 apology/abtest.py` (the held-out comparison on a generator with a planted effect, x1 and x10),
the new-model check (below). Every drill and its numbers: `docs/OPERATIONS.md`.

The new churn model, checked in the shadow before it answers (about 15 s):

```bash
docker compose exec churn python retrain.py                                   # the challenger, churn-xgb 1.1
docker compose exec churn python voucher_shadow.py /app/models/challenger.json  # PSI + vouchers it would change
```

## What doesn't work yet

- **The effect on customers cannot be seen here**: the simulated city has no customers who leave, so the
  30-day comparison (held out vs treated) runs on a generator instead (`apology/abtest.py`).
- **"Push" is pretend**: notify writes the message into the phone's open stream (the Phone panel); for a
  closed app it stores it and says `channel: push` (Apple and Google are not part of the lab).
- **notify keeps its messages and its idempotency keys in memory**: a notify RESTART forgets them, so a message
  re-sent right after a notify restart could arrive twice (stopping and starting it, as in the drill, is fine).
- **The Orders panel of the Control Room says "not built yet"**: this product has no checkout (shop, orders and
  the dispatch workers of lab 7 were left out); the city's own orders are what we watch.
- **No voucher for the first ~10 real minutes**: a voucher needs a delivery 15+ minutes late, at the dinner peak.
- **Ports 8000 and 8007 must be free**; otherwise `HUB_PORT=8100 APOLOGY_PORT=8107 docker compose up -d --build --wait`.
- **The new model is not in git**: run `retrain.py` (above) before `voucher_shadow.py`.

## Stop it

```bash
docker compose down        # docker compose down -v also deletes the volumes (database, queues): a fresh start
```
