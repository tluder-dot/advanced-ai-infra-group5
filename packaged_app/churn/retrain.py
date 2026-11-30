"""Retrain the churn model on the new month: the CHALLENGER. You do not need to edit this file (step 4).

    docker compose exec churn python retrain.py

Same recipe as the champion (world/train_churn.py: the same 11 features, XGBoost, 100 trees of depth 3),
new data: the champion's own examples (month/old.csv) plus the new month (month/train.csv, examples at
6 Dec 2026). The new month counts RECENT_WEIGHT times: it looks more like tomorrow than July does.
Writes churn/models/challenger.json and its card, challenger.meta.json. It does NOT touch the champion:
whether the challenger replaces it is the gate's business (gate.py).
"""
import json
import sys
import time

import numpy as np
import xgboost as xgb

from churn_models import CHALLENGER, FEATURES, PARAMS, ROUNDS, auc, load_examples

RECENT_WEIGHT = 2   # how much one example of the new month counts, compared with one of the old ones


def main():
    weight = float(sys.argv[1]) if len(sys.argv) > 1 else RECENT_WEIGHT
    X_old, y_old, _ = load_examples("old")
    X_new, y_new, rows_new = load_examples("train")
    X, y = np.vstack([X_old, X_new]), np.concatenate([y_old, y_new])
    w = np.concatenate([np.ones(len(y_old)), weight * np.ones(len(y_new))])

    start = time.perf_counter()
    booster = xgb.train(PARAMS, xgb.DMatrix(X, y, weight=w, feature_names=FEATURES), ROUNDS)
    seconds = time.perf_counter() - start

    CHALLENGER.parent.mkdir(exist_ok=True)
    booster.save_model(CHALLENGER)
    new_customers = sum(r["group"] == "new" for r in rows_new)
    card = {"name": "churn-xgb", "version": "1.1", "trained_on": "2027-01-05",
            "predicts": "probability that the customer does NOT order in the next 30 days",
            "features": FEATURES, "recipe": "world/train_churn.py PARAMS and ROUNDS, unchanged",
            "examples": {"old": len(y_old), "new_month": len(y_new), "new_month_weight": weight,
                         "new_month_new_customers": new_customers},
            "auc_on_its_own_training_data": round(auc(y, booster.predict(xgb.DMatrix(X, feature_names=FEATURES))), 3)}
    CHALLENGER.with_suffix(".meta.json").write_text(json.dumps(card, indent=2))

    print(f"trained on {len(y_old)} old examples + {len(y_new)} of the new month (each counts {weight:g}), "
          f"{new_customers} of them new customers, in {seconds:.1f} s")
    print(f"wrote {CHALLENGER.relative_to(CHALLENGER.parent.parent)} ({CHALLENGER.stat().st_size / 1024:.0f} KB) "
          f"and its card: churn-xgb 1.1, the challenger")
    print(f"AUC on its own training data: {card['auc_on_its_own_training_data']} "
          "(says nothing about tomorrow: gate.py tests it on January)")


if __name__ == "__main__":
    main()
