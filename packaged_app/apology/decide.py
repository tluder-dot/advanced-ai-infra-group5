"""The decisions, as plain functions with no network and no database: easy to read, test and defend.
abtest.py (the seeded generator) imports held_out() from here, so the test and the product draw the
held-out group the same way.
"""
import hashlib

import config


def held_out(order_key, pct=None):
    """One late order in five gets nothing: the comparison group. A hash of the order, NOT random():
    the same order always lands in the same group, whichever worker decides and however many retries.
    (Python's hash() would not do: it changes from one process to the next.)"""
    pct = config.HELD_OUT_PCT if pct is None else pct
    return int(hashlib.sha256(order_key.encode()).hexdigest()[:8], 16) % 100 < pct


def message_text(first_name, predicted_late_min):
    """The honest message, sent while the order is on its way. A template: 0 EUR per message, the same
    words every time, nothing a model could invent (no promise of money: the voucher is decided later)."""
    late = max(1, round(predicted_late_min))
    return (f"Sorry {first_name}, your order is running late",
            f"It should reach you about {late} min after the time we promised. "
            f"Your courier is on the way: you don't need to do anything.")


def voucher_text(first_name, actual_late_min, eur):
    return (f"{first_name}, a {eur:.0f} EUR voucher for the wait",
            f"Your order arrived {round(actual_late_min)} min late. We have added a {eur:.0f} EUR voucher "
            f"to your account, for your next order. Sorry again.")


def spend_90d(profile):
    return round(profile.get("orders_90d", 0) * profile.get("avg_basket_eur", 0.0), 2)


def voucher_eligibility(actual_late_min, risk):
    """Does this customer get a voucher, before the caps? Returns (yes, reason).
    risk: churn's answer, or None when churn did not answer in time ("risk unknown")."""
    if actual_late_min < config.VOUCHER_LATE_MIN:
        return False, f"arrived {actual_late_min:.0f} min late: under the {config.VOUCHER_LATE_MIN:.0f}-min voucher line"
    if risk is None:
        return False, "risk unknown (churn did not answer): the message only, no voucher"
    if risk["churn_risk"] < config.VOUCHER_MIN_RISK:
        return False, f"risk {risk['churn_risk']:.2f} under {config.VOUCHER_MIN_RISK:.2f}: the message is enough"
    spend = spend_90d(risk.get("profile", {}))
    if spend < config.VOUCHER_MIN_SPEND_90D:
        return False, f"spent {spend:.0f} EUR in 90 days, under {config.VOUCHER_MIN_SPEND_90D:.0f}: not worth a voucher"
    return True, f"{actual_late_min:.0f} min late, risk {risk['churn_risk']:.2f}, spent {spend:.0f} EUR in 90 days"


def caps_allow(spent_today_eur, customer_vouchers_recent):
    """The hard caps, checked under a lock in the worker: they STOP the spend, they don't only warn."""
    if customer_vouchers_recent > 0:
        return False, f"already had a voucher in the last {config.VOUCHER_COOLDOWN_DAYS} days"
    if spent_today_eur + config.VOUCHER_EUR > config.VOUCHER_BUDGET_EUR_PER_DAY:
        return False, (f"today's voucher budget is used up ({spent_today_eur:.0f} of "
                       f"{config.VOUCHER_BUDGET_EUR_PER_DAY:.0f} EUR)")
    return True, ""
