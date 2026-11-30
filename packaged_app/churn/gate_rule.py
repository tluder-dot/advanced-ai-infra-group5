"""churn/gate_rule.py: the gate rule. Does the challenger replace the champion?

gate.py measures both models on the fresh test (January) and calls decide(report). The bar (RULES) was set
BEFORE looking at the numbers: change a value after seeing the result and every model passes. The notebook
never touches it: its knob is how the challenger is trained (retrain.py's RECENT_WEIGHT).
"""

RULES = {
    "min_gain": 0.0,     # the challenger must beat the champion on everyone by MORE than this (AUC)
    "max_drop": 0.02,    # no group may lose more than this (AUC): "not worse for anyone who matters"
    "groups": ["new", "established", "S1", "S2", "S3"],
    "max_ms": 1.0,       # fast enough to serve: at most this many ms per customer
}


def decide(report):
    """Return (promote, reasons): True to replace the champion, and one line per check, for the human."""
    champ, chall = report["champion"], report["challenger"]
    reasons = []
    promote = True

    gain = chall["overall"] - champ["overall"]
    ok = gain > RULES["min_gain"]
    promote = promote and ok
    reasons.append(f"everyone: {gain:+.3f} (needs more than {RULES['min_gain']:+.3f}) {'ok' if ok else 'FAIL'}")

    for g in RULES["groups"]:
        drop = champ["groups"][g] - chall["groups"][g]
        ok = drop <= RULES["max_drop"]
        promote = promote and ok
        reasons.append(f"{g} ({report['group_sizes'][g]} customers): {-drop:+.3f} "
                       f"(may lose at most {RULES['max_drop']:.3f}) {'ok' if ok else 'FAIL'}")

    ok = chall["ms"] <= RULES["max_ms"]
    promote = promote and ok
    reasons.append(f"speed: {chall['ms']:.3f} ms per customer (at most {RULES['max_ms']}) {'ok' if ok else 'FAIL'}")
    return promote, reasons
