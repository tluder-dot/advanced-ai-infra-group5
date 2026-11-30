"""Has the world moved since the champion learned it? The drift report (step 4).

    docker compose exec churn python drift.py

1. DATA DRIFT: for each feature, the PSI (population stability index) between the data the champion was
   trained on (month/old.csv) and a newer month. Cut the old values into 10 bins of the same size (10% of
   the customers each); count the share of the new month in each bin; PSI adds up, over the bins,
   (new share - old share) x ln(new share / old share). 0 = the same shape. The usual rule of thumb (a
   habit of credit-risk teams, not a law): under 0.1 stable, 0.1 to 0.25 moving, above 0.25 a big shift.
2. IS THE CHAMPION STILL RIGHT? Its AUC on each month, and the churn it predicts on average against the
   churn that really happened. A model can rank well and still be wrong about the level.
"""
import numpy as np

from churn_models import CHAMPION, FEATURES, auc, load_examples, load_model

BINS = 10
EPS = 1e-4   # an empty bin would make ln(0): count it as 0.01%


def psi(old, new):
    edges = np.unique(np.quantile(old, np.linspace(0, 1, BINS + 1)[1:-1]))   # 9 cuts -> up to 10 bins
    o = np.bincount(np.searchsorted(edges, old, side="right"), minlength=len(edges) + 1) / len(old)
    n = np.bincount(np.searchsorted(edges, new, side="right"), minlength=len(edges) + 1) / len(new)
    o, n = np.maximum(o, EPS), np.maximum(n, EPS)
    return float(np.sum((n - o) * np.log(n / o)))


def word(value):
    return "BIG SHIFT" if value > 0.25 else "moving" if value > 0.1 else "stable"


def main():
    X_old, y_old, rows_old = load_examples("old")
    X_dec, y_dec, rows_dec = load_examples("train")
    X_jan, y_jan, rows_jan = load_examples("test")

    print("1. DATA DRIFT: PSI of each feature against the champion's training data (month/old.csv)\n")
    print(f"{'feature':<22}{'Dec 2026 (new month)':>24}{'Jan 2027 (fresh test)':>26}")
    for i, f in enumerate(FEATURES):
        a, b = psi(X_old[:, i], X_dec[:, i]), psi(X_old[:, i], X_jan[:, i])
        print(f"{f:<22}{a:>12.3f}  {word(a):<10}{b:>14.3f}  {word(b):<10}")
    for name, rows in (("old", rows_old), ("Dec", rows_dec), ("Jan", rows_jan)):
        new = sum(r["group"] == "new" for r in rows)
        promo = sum(r["cohort"] == "promo" for r in rows)
        print(f"  {name}: {len(rows)} customers, {new / len(rows):.0%} new (signed up less than 30 days before), "
              f"{promo} from the November promo")

    booster, card = load_model(CHAMPION)
    print(f"\n2. IS THE CHAMPION ({card['label']}, trained on {card['trained_on']}) STILL RIGHT?\n")
    print(f"{'month':<34}{'AUC':>7}{'predicted churn':>18}{'real churn':>13}")
    for name, X, y in (("its own test (Jul-Oct 2026)", X_old, y_old), ("Dec 2026 (new month)", X_dec, y_dec),
                       ("Jan 2027 (fresh test)", X_jan, y_jan)):
        p = booster.inplace_predict(X)
        print(f"{name:<34}{auc(y, p):>7.3f}{p.mean():>17.0%}{y.mean():>13.0%}")
    print(f"\n(its own test: all of old.csv here, so a bit above the model card's {card['auc']['test']}, "
          "which keeps a quarter of the customers aside)")


if __name__ == "__main__":
    main()
