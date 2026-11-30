"""The retrain gate: does the challenger replace the champion? (step 4)

    docker compose exec churn python gate.py

Both models score the FRESH test (month/test.csv: January 2027, data retrain.py never saw). gate.py
measures, for each model: the AUC on everyone, the AUC per group (new and established customers, each
dark store), the time to score one customer and the file size. Then it asks YOUR rule (gate_rule.py)
and prints the verdict. Exit code 0 = promote, 1 = keep the champion: a pipeline can stop on it.
    docker compose exec churn python gate.py --split   also: what if new customers kept the champion?
The numbers are also written to churn/models/gate_report.json (you can paste them in DECISIONS.md).
"""
import json
import sys
import time

import numpy as np

import gate_rule
from churn_models import CHALLENGER, CHAMPION, auc, load_examples, load_model

STORES = {"S1": "Batignolles", "S2": "Bastille", "S3": "Montparnasse"}


def ms_per_customer(booster, X):
    one = X[:1]
    for _ in range(50):
        booster.inplace_predict(one)
    start = time.perf_counter()
    for _ in range(1000):
        booster.inplace_predict(one)
    return (time.perf_counter() - start)   # 1000 predictions in s = ms for one


def measure(path, X, y, rows):
    booster, card = load_model(path)
    p = booster.inplace_predict(X)
    groups = {"new": [r["group"] == "new" for r in rows],
              "established": [r["group"] == "established" for r in rows]}
    groups.update({s: [r["store"] == s for r in rows] for s in STORES})
    out = {"label": card["label"], "overall": round(auc(y, p), 3),
           "groups": {g: round(auc(y[np.array(m)], p[np.array(m)]), 3) for g, m in groups.items()},
           "ms": round(ms_per_customer(booster, X), 3), "kb": round(path.stat().st_size / 1024)}
    return out, {g: int(sum(m)) for g, m in groups.items()}


def main():
    if not CHALLENGER.exists():
        sys.exit("no challenger yet: run retrain.py first")
    X, y, rows = load_examples("test")
    champ, sizes = measure(CHAMPION, X, y, rows)
    chall, _ = measure(CHALLENGER, X, y, rows)
    report = {"test": "month/test.csv (customers on 5 Jan 2027, churn = no order by 4 Feb)",
              "examples": len(y), "group_sizes": sizes, "champion": champ, "challenger": chall}

    print(f"fresh test: {len(y)} customers on 5 Jan 2027 ({y.mean():.0%} did not order again within 30 days)\n")
    print(f"{'AUC':<30}{champ['label']:>18}{chall['label']:>18}{'change':>9}")
    lines = [("everyone", champ["overall"], chall["overall"], len(y))]
    lines += [(f"{g} ({STORES.get(g, 'customers')})" if g in STORES else f"{g} customers",
               champ["groups"][g], chall["groups"][g], sizes[g]) for g in champ["groups"]]
    for name, a, b, n in lines:
        print(f"{name + f' [{n}]':<30}{a:>18.3f}{b:>18.3f}{b - a:>+9.3f}")
    print(f"{'ms per customer':<30}{champ['ms']:>18.3f}{chall['ms']:>18.3f}")
    print(f"{'file size (KB)':<30}{champ['kb']:>18}{chall['kb']:>18}")

    if "--split" in sys.argv:   # the "split" option of the defend question: route by segment
        new = np.array([r["group"] == "new" for r in rows])
        p = np.where(new, load_model(CHAMPION)[0].inplace_predict(X), load_model(CHALLENGER)[0].inplace_predict(X))
        report["split"] = {"overall": round(auc(y, p), 3), "new": round(auc(y[new], p[new]), 3)}
        print(f"\nsplit (champion for new customers, challenger for the others): everyone "
              f"{report['split']['overall']:.3f}, new {report['split']['new']:.3f}. Two models to run and watch.")

    promote, reasons = gate_rule.decide(report)
    report["decision"] = {"promote": promote, "reasons": reasons, "rule": gate_rule.RULES}
    (CHALLENGER.parent / "gate_report.json").write_text(json.dumps(report, indent=2))
    print(f"\nyour rule (gate_rule.py): {gate_rule.RULES}")
    for r in reasons:
        print(f"  - {r}")
    print("\nVERDICT: " + ("PROMOTE the challenger (next: shadow it, then move traffic step by step)" if promote
                          else "KEEP the champion (the challenger stays out; tell a human why)"))
    sys.exit(0 if promote else 1)


if __name__ == "__main__":
    main()
