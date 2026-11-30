# Business case (one page, send it Mon 16 Nov, before session 3)

Group: Group 5   Members: Jane Galthie, Benjamin Rasson, Till Lüder

Every number below is measured on the course's customers (`world/data/customers.json`, 12 months, 33,364
orders) by `python3 docs/measure_late_orders.py`, unless marked *assumed*.

## The idea and its twist

- **Idea card D, the late-delivery apology, with card J's proactive message as our twist.** When an order runs
  late, Popote says sorry *before* the customer asks or complains, and sizes the gesture to her churn risk and
  value: an honest message for most, a voucher only when keeping her is worth it.
- **What makes it ours:** no fixed public rule ("20 min late = 5 €"). The gesture follows the customer's risk, so
  customers can't learn to farm it, and the vouchers go only where they change behaviour.

## The pain (step 1)

- **Whose problem:** customers like Ines, whose order arrives late. 9.2% of orders arrive more than 5 min late
  (214 a month over the last 3 months).
- **What it costs:** after a late order, 18.1% of customers place no order in the next 30 days, against 9.7%
  after an on-time one (23.8% when more than 15 min late, 30.2% when she also complained). That is about 18 extra
  customers lost a month, 7.7 per 1,000 orders: ~1,800 € a month at 100 € of future margin each (*assumed*:
  the kickoff's example). Late deliveries are also 62% of support tickets (686 of 1,112).
- **The decision that changes:** which gesture each late order gets (nothing, an honest message, or a voucher,
  and how much) and when. Today: nothing is sent; support only reacts once she complains. With our product it
  is decided automatically, per order; the customer care lead sets the monthly voucher budget.

## The KPIs (step 2)

- **Business metric:** customers lost after a late order (no order within 30 days): 18.1% today, target 14%
  (half the gap with on-time orders closed). Also complaints per 100 late orders: 22 today, target 15.
- **Guardrail:** gestures sent twice, or to orders that weren't late: target 0. Voucher spend per customer kept
  stays below what she is worth. An 8 € voucher on every late order would cost ~1,700 € a month to protect
  ~1,800 €: it only pays if we pick who gets one.
- **How we'd show it moved:** a held-out group. One late order in five, picked at random, gets nothing
  (today's behaviour); after 30 days we compare lost customers and complaints, gesture vs held-out. The
  simulation has no reaction to apologies, so the demo shows the mechanism moving (late orders caught, message
  sent before the courier arrives, who got a voucher, cost per day); the effect itself is our main assumption.

## The bricks you think you'll use (step 5)

| Brick (and its session) | Why you need it |
| --- | --- |
| churn model and Redis profiles (S1) | her risk and value, read in milliseconds when her order turns late |
| database and pipeline (S2) | order history, and the monthly "did it pay?": gesture group vs held-out group |
| route and its dashboard (S3) | the promise of each order, and the moment it breaks |
| notify (S3) | the message: by stream if her app is open, by push if it is closed |
| A/B held-out group (S3) | proof that the gesture, not luck, kept her |
| queue (S4) | a gesture waits if notify is down, and none is sent twice at the 19:00 peak |

## Who owns what

| Member | Part owned | At the oral (about 5 minutes each) |
| --- | --- | --- |
| Jane Galthie | `docs/BUSINESS.md` | 1 · Business |
| Till Lüder | `packaged_app/`, `docs/ARCHITECTURE.md` and `docs/CLOUD.md` | 2 · Architecture (with the demo) and 4 · To the cloud |
| Benjamin Rasson | `docs/OPERATIONS.md` | 3 · Operations |

We are three. Rather than merging the business part into the architecture part (kickoff, slide 22), we split the
talk evenly: each of us presents about 5 of the 15 minutes and owns what they present. `docs/DECISIONS.md` is
shared: each of us writes the decisions of their part. Everyone works on every part; the owner answers for it
at the oral.

---

## Session log (three lines after each session)

What you learnt today that's worth bringing into your product · what to watch out for (what could break, cost
or age) · what you change in your plan, if anything.

| Session | Worth bringing in | To watch out for | What we change |
| --- | --- | --- | --- |
| S3 | The promise as a percentile, and the dashboard counting broken promises: that is our trigger. Fix 3 of the curveball, "an honest message before she asks", by stream or by push, is our product. | At 19:00 in the rain a whole zone breaks at once: at ×100, thousands of gestures in the same minute. A stale traffic feed can call an order late wrongly, and a voucher goes to an order that wasn't late. | Trigger per order, not per zone. The message goes out during the delay; the voucher only once the delivered time confirms the order was late. |
| S4 | | | |
| S5 | | | |
| S6 | | | |
| S7 | | | |
| S8 | | | |

**S3, our production plan.** SLI: minutes from "the order turned late" to "message sent". SLO: 95% within 2 min.
SLA to customer care: every order more than 10 min late gets a message before it is delivered. If churn is down,
the message still goes, without a voucher, logged "risk unknown". If notify is down, gestures wait in the queue,
none dropped. Every gesture carries the order id, so one trace shows route → decision → notify.
