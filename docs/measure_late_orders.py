"""The pain numbers of PLAN.md and BUSINESS.md, measured on the course's synthetic customers.

Run from the repository root (needs only Python 3):
    python3 docs/measure_late_orders.py                      # reads packaged_app/world/data/customers.json
    python3 docs/measure_late_orders.py path/to/customers.json

An order is "late" when it was delivered more than 5 minutes after the 30-minute promise.
"Lost" means the customer placed no other order in the 30 days after it. Only orders at least
45 days before the world's "today" (Fri 6 Nov 2026) are used for the rates, so every one has
had its full 30 days to be judged.
"""
import datetime as dt
import json
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "packaged_app/world/data/customers.json"
VOUCHER_EUR = 8          # the coupon of the kickoff example (slide 6): an assumption, not a measure
CUSTOMER_EUR = 100       # future margin of one customer, kickoff example (slide 6): an assumption

data = json.load(open(PATH))
today = dt.date.fromisoformat(data["today"])

orders = []  # one row per order, with what happened next
for c in data["customers"]:
    tickets = {t[1] for t in c["tickets"]}
    history = sorted(c["orders"], key=lambda o: o[1])
    days = [dt.date.fromisoformat(o[1][:10]) for o in history]
    for i, o in enumerate(history):
        nxt = days[i + 1] if i + 1 < len(history) else None
        orders.append({
            "day": days[i], "eur": o[2], "late": o[5] - o[4], "complaint": o[0] in tickets,
            "lost": nxt is None or (nxt - days[i]).days > 30, "customer": c["id"],
        })

judged = [o for o in orders if (today - o["day"]).days >= 45]
recent = [o for o in orders if (today - o["day"]).days <= 91]   # the last 3 months, for volumes


def lost_rate(rows):
    return sum(o["lost"] for o in rows) / len(rows) if rows else 0.0


bands = {
    "on time": lambda o: o["late"] <= 0,
    "1-5 min late": lambda o: 0 < o["late"] <= 5,
    "5-15 min late": lambda o: 5 < o["late"] <= 15,
    "> 15 min late": lambda o: o["late"] > 15,
    "> 5 min late (all)": lambda o: o["late"] > 5,
}
print(f"{len(orders)} orders, {len(data['customers'])} customers, {data['today']} is today\n")
print("Lost (no other order within 30 days), orders at least 45 days old:")
for name, f in bands.items():
    rows = [o for o in judged if f(o)]
    print(f"  {name:20s} {len(rows):6d} orders   lost {100 * lost_rate(rows):5.1f}%")

late = [o for o in judged if o["late"] > 5]
print("\nA late order (> 5 min), with or without a complaint:")
for name, rows in [("with a complaint", [o for o in late if o["complaint"]]),
                   ("without", [o for o in late if not o["complaint"]])]:
    print(f"  {name:20s} {len(rows):6d} orders   lost {100 * lost_rate(rows):5.1f}%")
print(f"  complaints per 100 late orders: {100 * sum(o['complaint'] for o in late) / len(late):.0f}")
tickets = [t for c in data["customers"] for t in c["tickets"]]
late_tickets = sum(t[3] == "late delivery" for t in tickets)
print(f"  support tickets about a late delivery: {late_tickets} of {len(tickets)} "
      f"({100 * late_tickets / len(tickets):.0f}%)")

late_month = sum(o["late"] > 5 for o in recent) / 3
base = lost_rate([o for o in judged if o["late"] <= 0])
extra = late_month * (lost_rate(late) - base)
active = len({o["customer"] for o in recent})
print(f"\nVolumes, last 3 months: {len(recent) / 3:.0f} orders a month, {late_month:.0f} of them late "
      f"({100 * sum(o['late'] > 5 for o in orders) / len(orders):.1f}% over the year), {active} active customers")
print(f"Extra customers lost a month because of late orders: {extra:.1f} "
      f"(= {late_month:.0f} x ({100 * lost_rate(late):.1f}% - {100 * base:.1f}%))")
print(f"  per 1,000 orders: {1000 * extra / (len(recent) / 3):.1f}")
print(f"  at {CUSTOMER_EUR} EUR each (assumed): {extra * CUSTOMER_EUR:,.0f} EUR a month")
print(f"A {VOUCHER_EUR} EUR voucher on every late order, all used: {late_month * VOUCHER_EUR:,.0f} EUR a month")
print("Late orders a month (last 3 months), by line: " + ", ".join(
    f"more than {t} min: {sum(o['late'] > t for o in recent) / 3:.0f}" for t in (5, 10, 15)))
print(f"Average basket: {sum(o['eur'] for o in orders) / len(orders):.1f} EUR")
