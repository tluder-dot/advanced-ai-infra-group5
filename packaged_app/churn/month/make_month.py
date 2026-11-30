"""Make the "models that age" data of lab 7: the Popote world, three months later.

You do not need to run it: its output (the three CSV files next to it) is in the repository. It is here
so you can read how the drift was made. Run it (inside churn, about 10 seconds, the same files every time):
    docker compose exec churn python month/make_month.py

The churn model of world/churn (the CHAMPION) was trained on 6 Nov 2026. Here the world goes on for three
more months, seeded, with the rules of world/make_customers.py, plus two things that happen after that day:

  1. THE PROMO (data drift: new kinds of customers). From 7 to 20 Nov, Popote's "BIENVENUE" campaign:
     free delivery until 5 Dec for everyone who signs up. 300 people join, many of them far from a dark
     store, near the ring road. Three in four are promo hunters: they order twice a week while delivery is
     free, a late delivery doesn't put them off (it's free), and on 6 Dec nine in ten of them stop.
  2. THE RIVAL (concept drift: the same profile now means something else). From 10 Nov a rival app
     delivers for free. Customers with small baskets (under 30 EUR, where our delivery fee hurts most)
     drift away to it, without a complaint, without a late order: the champion never saw that happen.
  And, as every month, ordinary new customers: about 10 a day.

From that longer history, labelled examples exactly like world/train_churn.py makes them: at a date D, the
profile from what was known before D; the label is 1 if the customer did NOT order in the 30 days after D
(churn), 0 if they did.

  month/old.csv     the champion's own training examples (4 dates before 6 Nov): the drift report's baseline
  month/train.csv   "the new month": examples at 6 Dec 2026 (labels known on 5 Jan): what retrain.py learns
  month/test.csv    "the fresh test": examples at 5 Jan 2027 (labels known on 4 Feb), after everything
                    retrain.py saw. The promo is over: January's new customers are ordinary ones.
Columns: customer_id, cutoff, the 11 features (world/features.py), churned (1 = did not order again),
group ("new": signed up less than 30 days before the date, else "established"), store, cohort ("before":
already a customer on 6 Nov, "promo", "after": an ordinary new customer).
"""
import csv
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

WORLD = Path("/world")
sys.path.insert(0, str(WORLD))
from data_access import legacy_customer, legacy_deliveries, legacy_orders, legacy_tickets, load, load_customers  # noqa: E402
from features import FEATURES, build_profile, to_row  # noqa: E402
from make_customers import FIRST, LAST, Counter, nearest_store, one_order  # noqa: E402

SEED = 2027
HERE = Path(__file__).parent
T0 = date(2026, 11, 6)                       # the champion was trained on this day
PROMO_START, PROMO_END = date(2026, 11, 7), date(2026, 11, 21)   # sign-ups from 7 to 20 Nov
PROMO_SIGNUPS = 300
FREE_UNTIL = date(2026, 12, 5)               # the campaign ends: free delivery until 5 Dec included
HUNT_RATE = 8                                # a promo hunter's orders a month while delivery is free
HUNT_LEAVE = 0.9                             # share of the hunters who stop when the promo ends
RIVAL_FROM = date(2026, 11, 10)              # the rival's launch
RIVAL_PULL = 0.25                            # chance a day of leaving for the rival, for a 20 EUR basket
RIVAL_BASKET = 30                            # from 30 EUR a basket up, the rival's free delivery doesn't pull
NEW_PER_DAY = 10                             # ordinary sign-ups, every day, before and after the promo
TRAIN_AT = date(2026, 12, 6)                 # "the new month"
TEST_AT = date(2027, 1, 5)                   # "the fresh test" (30 days later: no overlap)
END = TEST_AT + timedelta(days=30)           # simulate until the last label is known
OLD_AT = [T0 - timedelta(days=d) for d in (30, 60, 90, 120)]   # as in world/train_churn.py


def hazard(c, day, late, ticket):
    """The chance of leaving after an order: world/make_customers.py's rule, unchanged."""
    h = 0.015 + 0.004 * max(0, late) + 0.12 * bool(ticket) + 0.003 * max(0, c["delivery_min"] - 12)
    return h * math.exp(-0.5 * c["patience"])


def drift_away(c, day):
    """The chance of just going away on a day without an order. The rival takes the small baskets:
    with free delivery next door, a 20 EUR basket no longer pays our delivery fee."""
    if day >= RIVAL_FROM and not (c["cohort"] == "promo" and c["hunter"]):
        return 0.001 + RIVAL_PULL * min(1.0, max(0.0, (RIVAL_BASKET - c["basket_eur"]) / 10))
    return 0.001


def live(rng, ids, c, start, end, rain):
    """Day by day from `start` to the day before `end`: order (or not), maybe leave, maybe come back."""
    day = start
    while day < end:
        if not c["active"] and c["comeback"] and day >= c["comeback"]:
            c["active"], c["comeback"] = True, None
        if c["active"]:
            hunting = c["cohort"] == "promo" and c["hunter"]
            in_promo = c["cohort"] == "promo" and day <= FREE_UNTIL
            rate = HUNT_RATE if hunting and in_promo else c["rate"]
            weekend = 1.35 if day.weekday() >= 4 else 0.85
            leaving = False
            if rng.random() < rate / 30 * weekend:
                order, ticket, late = one_order(rng, ids, c, day, day in rain)
                c["orders"].append(order)
                if ticket:
                    c["tickets"].append(ticket)
                if not in_promo:   # during the promo nobody leaves over a late (free) delivery
                    leaving = rng.random() < hazard(c, day, late, ticket)
            else:
                leaving = rng.random() < drift_away(c, day)
            if hunting and not in_promo and not c.get("hunt_over"):
                c["hunt_over"] = True             # the day the promo ends: most hunters are gone
                leaving = leaving or rng.random() < HUNT_LEAVE
            if leaving:
                c["active"] = False
                c["comeback"] = day + timedelta(days=rng.randint(40, 200)) if rng.random() < 0.2 else None
        day += timedelta(days=1)


def build_world():
    rng = random.Random(SEED)
    customers, today = load_customers()
    assert today == T0
    city, trees = load("city.json"), load("sim_routes.json")["trees"]
    nodes, districts = city["nodes"], [d["name"] for d in city["districts"]]
    ids = Counter()
    ids.orders = max(int(o[0][2:]) for c in customers.values() for o in c["orders"])
    ids.tickets = max([int(t[0][2:]) for c in customers.values() for t in c["tickets"]] or [0])
    rain = {T0 + timedelta(days=d) for d in rng.sample(range(1, (END - T0).days), 14)}   # a wet winter

    # 1. The 2,000 customers of the world go on. Their hidden habits are not in customers.json: we guess
    #    them from the history (how often they ordered lately; gone if nothing for 60 days).
    for c in customers.values():
        p = build_profile(legacy_customer(c), legacy_orders(c), legacy_deliveries(c), legacy_tickets(c), T0)
        c.update(cohort="before", basket_eur=p["avg_basket_eur"] or 30.0, rate=min(20.0, max(0.3, p["orders_90d"] / 3)), patience=rng.gauss(0, 1),
                 basket_mu=math.log(max(p["avg_basket_eur"], 10.0)), active=p["recency_days"] <= 60,
                 comeback=T0 + timedelta(days=rng.randint(20, 200)) if rng.random() < 0.1 else None)
        live(rng, ids, c, T0, END, rain)

    # 2. New customers: ordinary ones every day, and the 300 of the promo, mostly far from the centre.
    central = [math.exp(-1.3 * (((x - 500) / 470) ** 2 + ((y - 350) / 320) ** 2)) for x, y, _ in nodes]
    outer = [1.05 - w for w in central]
    signups = []
    for d in range((END - T0).days - 1):
        day = T0 + timedelta(days=d + 1)
        signups += [(day, "after")] * (int(NEW_PER_DAY) + (rng.random() < NEW_PER_DAY % 1))
    promo_days = (PROMO_END - PROMO_START).days
    signups += [(PROMO_START + timedelta(days=rng.randrange(promo_days)), "promo") for _ in range(PROMO_SIGNUPS)]
    n = len(customers)
    for day, cohort in sorted(signups):
        n += 1
        node = rng.choices(range(len(nodes)), weights=outer if cohort == "promo" else central)[0]
        store = nearest_store(trees, node)
        c = {"id": f"C-{n:04d}", "first_name": rng.choice(FIRST), "last_name": rng.choice(LAST),
             "district": districts[nodes[node][2]], "home_node": node, "store": store,
             "delivery_min": round(trees[store]["dist"][node], 1), "signup": day.isoformat(),
             "orders": [], "tickets": [], "cohort": cohort, "hunter": rng.random() < 0.75,   # 3 in 4 promo sign-ups
             "rate": min(20, max(0.3, math.exp(rng.gauss(0.8, 0.7)))), "patience": rng.gauss(0, 1),
             "basket_mu": rng.gauss(3.45, 0.25), "active": True, "comeback": None}
        c["basket_eur"] = math.exp(c["basket_mu"])
        live(rng, ids, c, day, END, rain)
        customers[c["id"]] = c
    for c in customers.values():
        c["orders"].sort(key=lambda o: o[1])

    return customers


def main():
    customers = build_world()
    for name, dates in (("old", OLD_AT), ("train", [TRAIN_AT]), ("test", [TEST_AT])):
        rows = examples(customers, dates)
        with open(HERE / f"{name}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["customer_id", "cutoff", *FEATURES, "churned", "group", "store", "cohort"])
            w.writerows(rows)
        churn = sum(r[2 + len(FEATURES)] for r in rows) / len(rows)
        new = sum(r[3 + len(FEATURES)] == "new" for r in rows)
        print(f"{name}.csv: {len(rows)} examples at {', '.join(d.isoformat() for d in dates)}, "
              f"{churn:.0%} churn, {new} new customers")


def examples(customers, dates):
    """The same examples as world/train_churn.py, at the given dates."""
    rows = []
    for cutoff in dates:
        before, window_end = cutoff.isoformat(), (cutoff + timedelta(days=30)).isoformat()
        for c in customers.values():
            if c["signup"] >= before:
                continue
            orders = legacy_orders(c, before)
            if not orders:
                continue
            p = build_profile(legacy_customer(c), orders, legacy_deliveries(c, before),
                              legacy_tickets(c, before), cutoff)
            if p["recency_days"] > 120:
                continue
            again = any(before <= o[1][:10] < window_end for o in c["orders"])
            rows.append([c["id"], before, *to_row(p), 0 if again else 1,
                         "new" if p["tenure_days"] < 30 else "established", c["store"], c.get("cohort", "before")])
    return rows


if __name__ == "__main__":
    main()
