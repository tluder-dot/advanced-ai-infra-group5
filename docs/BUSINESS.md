# Business case

Owner: Jane Galthie

Steps 1 and 2 of the method: whose problem is it, what does it cost Popote today, what does our product
change, and how will we know. Every number says where it comes from: **history** (`python3
docs/measure_late_orders.py` on the course's 2,000 customers and 33,364 orders over a year), **run** (our product
running on 30 Nov 2026, `docs/evidence/run-1130-171553/`), **generator** (`packaged_app/apology/abtest.py`), or
**assumed** (and why).

## The pain

- **Who has the problem.** Customers whose order arrives late. 9.2% of Popote's orders arrive more than 5 minutes
  after the 30-minute promise: 214 a month over the last three months (history). Today nobody tells them: they
  open the app again and again, call support, or simply stop ordering. Inès is the course's example: a good
  customer until a 28-minute-late delivery and a complaint on 22 Sep; she is now "at risk".
- **What it costs Popote.**
  - Customers: after a late order, 18.1% place no other order within 30 days, against 9.7% after an on-time one
    (history). 14.8% after 5-15 minutes late, 23.8% after more than 15 (history).
  - That is about 18 extra customers lost a month, 7.7 per 1,000 orders (history): **about 1,800 EUR a month at
    100 EUR of future margin each** (assumed, see the value line).
  - Support: 62% of all support tickets (686 of 1,112) are about a late delivery, and a late order with a complaint
    loses 30.2% of customers against 14.6% without one (history): the complaint is where the customer is lost.

## The decision your product changes

- **Which gesture each late order gets, and when**: nothing, an honest message while the order is still on its
  way, and, once it has really arrived 15+ minutes late, a 5 EUR voucher for the customers worth keeping. Made
  automatically, per order, within seconds; the customer care lead owns the rule and sets the monthly voucher
  budget; marketing is not involved (it is about her own order, not a campaign).
- **The baseline today: nothing is sent.** Support reacts after she complains (sometimes with a gesture, by hand).
- **One definition of late** (DECISIONS.md, D1): late = delivered more than 30 minutes after the order. The
  message goes from a predicted 5 minutes late (customers start to leave: 14.8% vs 9.7%); a voucher is only
  considered once the order has REALLY arrived 15+ minutes late (twice the losses: 23.8%), never on a prediction.
  What each line costs, per month at Popote's volume (history; messages are free, see "euros per message"):

  | Line | Late orders a month | Treated (4 in 5) | If every treated order got a 5 EUR voucher |
  | --- | --- | --- | --- |
  | 5 min late | 214 | 171 | 855 EUR (the whole value of the target: no) |
  | 10 min late | 128 | 102 | 510 EUR |
  | 15 min late | 72 | 58 | 290 EUR, and about 67 EUR with our targeting (below) |

## How we'll know it works

| | What | Today | Target |
| --- | --- | --- | --- |
| Business metric | customers lost after a late order (no other order within 30 days), treated vs held out | 18.1% (history) | 14.0%: half the gap with on-time orders (9.7%) closed |
| Early signal (not the proof) | complaints per 100 late orders | 22 (history) | 15 |
| Guardrail: wrong money | vouchers to orders that were not 15+ min late at the door; two gestures for one order | 0 by design | 0 (run and drills: 0 and 0) |
| Guardrail: wrong words | honest messages to orders that arrived on time ("false apologies") | 9% with route's ETA (run) | under 5%; 0 of 78 with the median-ride predictor we chose (run, DECISIONS.md D2) |
| Guardrail: spend | voucher spend a month, against the value of the customers kept | 0 | at most 150 EUR a month (a hard cap in the code), expected about 67 EUR |

- **How we prove it: a held-out group.** One late order in five gets nothing, chosen by a hash of the order (the
  same order always lands in the same group, whatever retries or workers). After 30 days we compare the share of
  customers lost, treated vs held out. The rest of Popote is unchanged, so the difference is the gesture's.
- **The honest problem: it takes a long time at our size** (Thomas's feedback, checked). To see 18.1% fall to 14.0%
  with 95% confidence and 80% power, we need **833 held-out late orders** (generator, the two-proportion formula):
  at 43 a month that is **19.5 months**; at x10 volume (428 a month), **1.9 months**. Holding out half instead of
  a fifth still takes 11.7 months, and leaves half the late customers without a word.
- **So we prove the mechanism now, on a generator with a planted effect**, using the product's own held-out
  function: at x10, the comparison finds the planted 18.1% -> 14.0% in 83% of 300 seeded worlds after 2 months and
  95% after 3; with no effect planted it raises a false alarm in only 1-4% (generator). At today's volume it finds
  it in 64% of worlds after a year, 81% after 18 months. We say plainly: until then, the complaints per late order
  are a faster signal, not a proof.
- **The service recovery paradox** (a well-handled failure can leave a customer more loyal): we measure it with the
  same data, by comparing the treated late customers with the customers whose order was on time. If treated late
  customers come back at least as often as on-time ones (lost 9.7% or less), the apology more than repairs the
  delay. The held-out group tells us if it works at all; this comparison tells us if it pays more than being on
  time would.

## The value line

- **In words:** customers kept x 100 EUR, minus vouchers used x 5 EUR, minus the cloud the product adds. Messages
  cost nothing (a template).
- **At Popote's volume, a month:** 171 treated late orders x (18.1% - 14.0%) = 7.0 customers kept = **700 EUR**,
  minus about 13 vouchers x 5 EUR = **67 EUR** (at most 150 EUR, the cap), minus the cloud (CLOUD.md). The
  vouchers are the product's real bill, as in the reference win-back example (S7: "the coupons are the real bill").
- Your assumptions, each with its source:

| Assumption | Value | Source |
| --- | --- | --- |
| customers lost after a late order, untreated | 18.1% | measured, history (2,745 late orders) |
| late orders a month (more than 5 / 15 min) | 214 / 72 | measured, history, last 3 months |
| the gesture's effect: 18.1% -> 14.0% | -4.1 points | **assumed**: the target, half the gap with on-time orders; not measurable before 19.5 months (above) |
| value of a customer kept | 100 EUR of future margin | **assumed**, the course's figure; consistent with our data: 34.3 EUR average basket x 2.1 orders a month per active customer = 72 EUR of revenue a month (history), so 100 EUR is about 7 months at a 20% margin (the margin is assumed) |
| share of 15+ min late treated orders that pass the voucher rule | 23% | measured, run (10 of 44): most late customers are loyal, low risk |
| voucher amount, and share used | 5 EUR, all used | Popote's own rule (S5); "all used" is the worst case |
| cost of a message | 0 EUR | a template (no model); notify is already paid |

- **Wrong by half:** the effect is the assumption we are least sure of. Halve it (18.1% -> 16.0%): 3.5 customers
  kept = 350 EUR, against 67 EUR of vouchers (150 at the cap) plus the cloud: **it still pays**. It stops paying if
  the gesture keeps fewer than about 0.7 customers a month plus the cloud's share (CLOUD.md), i.e. an effect under
  about half a point. The generator says what we would need to prove first: at x10, three months of data.

## Euros per message (S5: does a language model earn its cost?)

| Way to write the apology | Euros per message | Why we did (not) use it |
| --- | --- | --- |
| **A template** (ours) | **0 EUR** | the same honest words every time; it can never promise money (S5 curveball); 0.18 s median from "late" to notify (run) |
| A hosted LLM | about 0.0012 EUR (S5 slide 29: 1,600 tokens in, 80 out); 0.26 EUR a month for 214 messages | cheap, but it can invent a refund the policy does not make, her order leaves Popote (GDPR), and it adds seconds |
| Our own model on a GPU | about 0.14 EUR (S5 slide 29: 570 EUR a month for one GPU) | 30 times the value of the vouchers |
| A person in support | a few euros | what happens today, after she complains |

The product has **no LLM call**; the cheaper answer is the one we ship.

## Risks

- **Personal data.** The product reads her customer id, first name (in the message), her order, her churn risk,
  segment and 90-day spend; it stores risk, spend and model version with each gesture (`apology.gestures`) and the
  message text in `apology.outbox`, in Popote's database, in the EU (europe-west1 in the cloud plan). No phone
  number: notify owns the device. Who sees it: the customer care lead and operations, on a private dashboard.
  Kept: gestures 13 months (the comparison and the vouchers' accounting), message texts 30 days. A deletion request
  deletes her rows in the `apology` schema with the rest of her data (S2's deletion job).
- **Consent (CNIL).** The honest message is about her own order: a **service message**, no prior consent needed. A
  voucher sits in between: we treat it as **compensation for this order**, credited to her account and announced
  in the same order thread, never as a separate promotional push, and the message promotes nothing else. A
  "come back, here is 5 EUR" campaign would be commercial prospecting and need her prior consent: that is not this
  product. Our reading, to confirm with Popote's data protection officer.
- **Fairness.** The voucher needs a 90-day spend of 60 EUR: new customers and small baskets never get one (they
  still get the message). Late deliveries cluster in the far districts (across the river): everyone there gets the
  message; the dashboard should split vouchers by district and segment. A new churn model that is worse for new
  customers (S6: -0.071 AUC) would move vouchers away from them: the shadow check (DECISIONS.md D7).
- **If the AI or ML piece is wrong.** If lateness is predicted wrong, she gets an apology for an order that arrives
  on time (0 of 78 in the run with our predictor; 14 of 15 when the ETA input was broken on purpose) and never a
  voucher for it. If the churn risk is wrong, a voucher goes to someone who would have stayed (5 EUR, capped) or
  not to someone who needed it (she still gets the message). If churn is down, the message still goes and no
  voucher is given ("risk unknown").
- **Customers learn the rule.** "15 minutes late, 5 EUR" could make customers complain or wait for it: the voucher
  is never promised, depends on her risk and spend, and is limited to one in 30 days; repeat voucher customers are
  watched (OPERATIONS.md).
