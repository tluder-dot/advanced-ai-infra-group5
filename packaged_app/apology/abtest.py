"""The held-out comparison, tested on a seeded generator with an effect we PLANT, at x1 and x10 volume.

The question (Thomas's feedback): with one late order in five held out, can we ever SEE the gesture work?
Today Popote has about 214 late orders a month: 43 held out. The target (customers lost after a late order
18.1% -> 14%) needs about 830 held-out orders: the arithmetic below, then a simulation that checks it.

    python3 apology/abtest.py              # from packaged_app/ (plain Python 3, no package to install)
    docker compose exec apology python abtest.py

The generator uses the PRODUCT's own held-out draw (decide.held_out: a hash of the order), so the test
checks the real assignment, not a copy of it. Each late order: held out or treated; then lost (no order
within 30 days) with probability 18.1% if held out, and the planted rate if treated. Each month we compare
the two groups (a two-proportion z-test, 95%). Repeated over many seeded worlds, the share of worlds where
the difference is found is the POWER; with no planted effect (null), it is the false-alarm rate (~5%).
"""
import math
import random
import sys

import decide

BASE = 0.181          # lost after a late order, today (docs/measure_late_orders.py, 2,745 late orders)
TARGET = 0.140        # the target: half the gap with on-time orders (9.7%) closed
LATE_PER_MONTH = 214  # late orders (> 5 min) per month, last 3 months (docs/measure_late_orders.py)
HELD = 0.20


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def held_out_needed(p0, p1, share=HELD, alpha=0.05, power=0.80):
    """Held-out orders needed to see p0 -> p1 (two-sided alpha, the given power), with `share` held out:
    n_h = (z_a + z_b)^2 * (p0 q0 + p1 q1 / k) / (p0 - p1)^2, k = treated per held-out order (4)."""
    z_a, z_b = 1.959964, {0.80: 0.841621, 0.90: 1.281552}[power]
    k = (1 - share) / share
    return math.ceil((z_a + z_b) ** 2 * (p0 * (1 - p0) + p1 * (1 - p1) / k) / (p0 - p1) ** 2)


def z_test(lost_h, n_h, lost_t, n_t):
    """Two-proportion z-test: (difference held - treated, its 95% interval, two-sided p-value)."""
    if not n_h or not n_t:
        return 0.0, (0.0, 0.0), 1.0
    p_h, p_t = lost_h / n_h, lost_t / n_t
    pooled = (lost_h + lost_t) / (n_h + n_t)
    se0 = math.sqrt(pooled * (1 - pooled) * (1 / n_h + 1 / n_t)) or 1e-9
    se = math.sqrt(p_h * (1 - p_h) / n_h + p_t * (1 - p_t) / n_t) or 1e-9
    d = p_h - p_t
    return d, (d - 1.96 * se, d + 1.96 * se), 2 * (1 - phi(abs(d) / se0))


def one_world(seed, months, per_month, treated_rate):
    """One seeded world. Returns, month by month, the test on everything collected so far."""
    rng = random.Random(seed)
    lost_h = n_h = lost_t = n_t = 0
    out = []
    for month in range(1, months + 1):
        for i in range(per_month):
            key = f"gen{seed}-{month}-{i}"            # the same shape as a real order key
            if decide.held_out(key):                  # the product's own draw (sha256 of the key)
                n_h += 1
                lost_h += rng.random() < BASE
            else:
                n_t += 1
                lost_t += rng.random() < treated_rate
        out.append((month, n_h, n_t) + z_test(lost_h, n_h, lost_t, n_t))
    return out


def power_table(per_month, treated_rate, months=(1, 2, 3, 6, 12, 18, 24), worlds=300):
    found = {m: 0 for m in months}
    for w in range(worlds):
        for month, n_h, n_t, d, ci, p in one_world(1000 + w, max(months), per_month, treated_rate):
            if month in found and p < 0.05 and d > 0:
                found[month] += 1
    return {m: found[m] / worlds for m in months}


def main():
    worlds = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    need = held_out_needed(BASE, TARGET)
    print(f"Held-out orders needed to see {BASE:.1%} -> {TARGET:.1%} (95%, power 80%, 1 in 5 held out): {need}")
    for scale in (1, 10):
        per_month = LATE_PER_MONTH * scale
        print(f"  x{scale:<3} {per_month:5} late orders a month, {per_month * HELD:5.0f} held out: "
              f"{need / (per_month * HELD):5.1f} months")
    print(f"  (with half held out instead: {held_out_needed(BASE, TARGET, share=0.5)} per group, "
          f"{held_out_needed(BASE, TARGET, share=0.5) / (LATE_PER_MONTH * 0.5):.1f} months at x1)")

    print("\nOne seeded world at x10 with the planted effect (18.1% -> 14.0%): what the monthly report shows")
    print("month  held  treated   lost: held - treated [95% interval]   p")
    for month, n_h, n_t, d, ci, p in one_world(42, 3, LATE_PER_MONTH * 10, TARGET):
        print(f"{month:5} {n_h:5} {n_t:8}   difference {d:+.3f} [{ci[0]:+.3f}, {ci[1]:+.3f}]   p = {p:.3f}")

    print(f"\nPower over {worlds} seeded worlds (share of worlds where the effect is found, p < 0.05)")
    print("months:              " + "  ".join(f"{m:>5}" for m in (1, 2, 3, 6, 12, 18, 24)))
    for label, per_month, rate in (("x1  planted 14.0%", LATE_PER_MONTH, TARGET),
                                   ("x10 planted 14.0%", LATE_PER_MONTH * 10, TARGET),
                                   ("x10 NO effect     ", LATE_PER_MONTH * 10, BASE)):
        table = power_table(per_month, rate, worlds=worlds)
        print(f"{label}    " + "  ".join(f"{table[m]:5.0%}" for m in table))
    print("(NO effect: the share is the false alarms, it should stay near 2.5% one-sided)")


if __name__ == "__main__":
    main()
