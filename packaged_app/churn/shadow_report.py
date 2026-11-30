"""Shadow mode: did the challenger agree with the champion on real traffic? (step 4)

    docker compose exec churn python shadow_report.py
    docker compose exec churn python shadow_report.py --since 18:02:11   # only the lines from then on

When churn runs with SHADOW_MODEL set, every lookup is scored twice: the champion answers, the challenger
scores the same profile in the shadow, and churn writes one line per lookup to logs/churn.jsonl:
  {"event": "shadow", "customer_id": "C-0042", "new": false, "champion_risk": 0.93,
   "champion_segment": "at_risk", "challenger_risk": 0.88, "challenger_segment": "at_risk", ...}
This script reads those lines (the last lookup of each customer) and counts where they agree. It does not
say who is RIGHT: for that you wait 30 days and see who ordered again (that is what gate.py does on the
past). It says how much would CHANGE for customers if you switched today.
"""
import json
import os
import sys
from collections import Counter
from datetime import datetime

LOG_FILE = os.environ.get("LOG_FILE", "/logs/churn.jsonl")


def since():
    """--since 18:02:11 (today) or --since 2026-11-17T18:02:11: skip the shadow lines written before."""
    if "--since" not in sys.argv:
        return None
    text = sys.argv[sys.argv.index("--since") + 1]
    return text if "T" in text else datetime.now().strftime("%Y-%m-%dT") + text


def main():
    start = since()
    last = {}
    with open(LOG_FILE) as f:
        for line in f:
            if '"shadow"' in line:
                e = json.loads(line)
                if e.get("event") == "shadow" and (start is None or e["ts"] >= start):
                    last[e["customer_id"]] = e   # a customer looked up 3 times counts once
    if not last:
        raise SystemExit(f"no shadow line in {LOG_FILE} yet: start churn with SHADOW_MODEL set "
                         "(s7_lab.ipynb, section 4.7), then look customers up")
    events = list(last.values())
    first = events[0]
    print(f"{len(events)} customers scored by both models ({first['champion']} answers, "
          f"{first['challenger']} in the shadow)\n")
    for name, group in (("everyone", events), ("new customers", [e for e in events if e["new"]]),
                        ("established", [e for e in events if not e["new"]])):
        if not group:
            continue
        same = sum(e["champion_segment"] == e["challenger_segment"] for e in group)
        gap = sum(abs(e["champion_risk"] - e["challenger_risk"]) for e in group) / len(group)
        big = sum(abs(e["champion_risk"] - e["challenger_risk"]) > 0.1 for e in group)
        print(f"{name:<15} {len(group):>5} customers: same segment {same / len(group):>4.0%}, "
              f"mean risk gap {gap:.3f}, gap above 0.1 for {big}")

    flips = Counter((e["champion_segment"], e["challenger_segment"]) for e in events
                    if e["champion_segment"] != e["challenger_segment"])
    if flips:
        print("\nwhere they disagree (champion -> challenger): what marketing would do differently")
        for (a, b), n in flips.most_common():
            print(f"  {a:>8} -> {b:<8} {n}")
    coupons = [sum(e[k] == "at_risk" for e in events) for k in ("champion_segment", "challenger_segment")]
    print(f"\n20% coupons (segment at_risk): {coupons[0]} with the champion, {coupons[1]} with the challenger")
    worst = sorted(events, key=lambda e: -abs(e["champion_risk"] - e["challenger_risk"]))[:5]
    print("biggest gaps: " + ", ".join(f"{e['customer_id']} {e['champion_risk']:.2f} vs {e['challenger_risk']:.2f}"
                                       for e in worst))


if __name__ == "__main__":
    main()
