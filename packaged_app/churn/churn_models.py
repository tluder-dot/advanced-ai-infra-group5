"""The churn models of the churn service, and the example files of lab 7. You do not need to edit this file.

A model is two files: the XGBoost trees (model.json) and a small card next to it (name, version, how it
was trained). The champion is the world's model; retrain.py writes the challenger into churn/models/.

    load_model(path)        -> (booster, card)    card["label"] is "churn-xgb 1.0", for example
    risk(booster, profile)  -> the churn risk of one customer profile (0 to 1)
    load_examples("test")   -> (X, y, rows)      month/test.csv as numbers, labels and the raw rows
    auc(labels, scores)     -> the AUC (world/train_churn.py's, the one the model card uses)
"""
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
import xgboost as xgb

WORLD = Path(os.environ.get("WORLD_DIR", "/world"))
sys.path.insert(0, str(WORLD))
from features import FEATURES, to_row  # noqa: E402
from train_churn import PARAMS, ROUNDS, roc_auc_score as auc  # noqa: E402,F401  (the world's recipe)

HERE = Path(__file__).parent
CHAMPION = WORLD / "churn" / "model.json"
CHALLENGER = HERE / "models" / "challenger.json"
MONTH = HERE / "month"


def card_path(model_path):
    """The card that goes with a model file: metadata.json for the world's model, X.meta.json otherwise."""
    model_path = Path(model_path)
    if model_path.name == "model.json" and (model_path.parent / "metadata.json").exists():
        return model_path.parent / "metadata.json"
    return model_path.with_suffix(".meta.json")


def load_model(path):
    booster = xgb.Booster()
    booster.load_model(str(path))
    booster.set_param({"nthread": 1})   # one customer at a time: one CPU core is enough
    p = card_path(path)
    card = json.loads(p.read_text()) if p.exists() else {"name": Path(path).stem, "version": "?"}
    card["label"] = f"{card['name']} {card['version']}"
    return booster, card


def risk(booster, profile):
    return float(booster.inplace_predict(np.array([to_row(profile)]))[0])


def load_examples(name):
    """month/<name>.csv -> X (one row of 11 features per example), y (1 = churned), rows (the dicts)."""
    with open(MONTH / f"{name}.csv") as f:
        rows = list(csv.DictReader(f))
    X = np.array([[float(r[k]) for k in FEATURES] for r in rows])
    y = np.array([int(r["churned"]) for r in rows])
    return X, y, rows
