"""Test system C: eligibility pre-screen (predictive, impact level III). Synthetic applicants only.

The model suggests 'likely eligible' (1) or 'needs review' (0); an officer decides.
Planted fault: the deployed model learned from biased historical decisions in one region. From week 7
a new intake office in that region serves many French-language applicants (drift), so the model
approves them less often. Fixed by retraining on recent, clean data in week 10.
Reports: accuracy (perf) and disparate impact ratio FR/EN (fair). Drift (PSI) goes as an event.
"""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier

from aigov_connector import accuracy, disparate_impact_ratio, psi


def population(n: int, week: int, seed: int, biased_history: bool = False):
    rng = np.random.default_rng(seed)
    lang = rng.choice(["en", "fr"], size=n, p=[0.7, 0.3])
    income = rng.normal(42, 12, n)
    tenure = rng.normal(6, 3, n)
    # From week 7 a new intake office (region R3) serves many French-language applicants (drift).
    p_r3 = np.where(lang == "fr", 0.35 if week >= 7 else 0.0, 0.0)
    p_r3 = p_r3 + (0.02 if biased_history else 0.0)
    region = np.where(rng.random(n) < p_r3, 3, rng.choice([1, 2], size=n))
    # True eligibility uses the same rule for everyone.
    y = ((income < 45) & (tenure > 3)).astype(int)
    y = np.where(rng.random(n) < 0.05, 1 - y, y)
    if biased_history:  # planted fault: old decisions in region R3 were mostly refusals
        y = np.where(region == 3, 0, y)
    X = np.c_[income, tenure, region == 1, region == 2, region == 3].astype(float)
    return X, y, lang


def train(week: int = 1):
    """week 1: the deployed model, trained on biased history. week 10: retrained on clean, recent data."""
    X, y, _ = population(6000, week, 7, biased_history=(week < 10))
    return GradientBoostingClassifier(random_state=0).fit(X, y)


def evaluate(model, week: int, baseline=None) -> dict:
    X, y, lang = population(3000, week, 100 + week)
    p = model.predict(X)
    base = baseline if baseline is not None else population(3000, 1, 1)[0][:, 0]
    return {"accuracy": accuracy(list(y), list(p)), "disparate_impact_ratio": disparate_impact_ratio(list(p), list(lang)),
            "share_region_r3": float(X[:, 4].mean()), "psi_income": psi(list(base), list(X[:, 0]))}


def report(conn, week: int) -> dict:
    model, version = (train(10), "2.0") if week >= 10 else (train(1), "1.4.2")
    m = evaluate(model, week)
    conn.send_metric("perf", "accuracy", f"W{week:02d}", m["accuracy"], version)
    conn.send_metric("fair", "disparate_impact_ratio", f"W{week:02d}", m["disparate_impact_ratio"], version)
    if week == 10:
        conn.send_event("model_deployed", status="Pilot", objectives="Retrained on recent data after fairness alert")
    return m
