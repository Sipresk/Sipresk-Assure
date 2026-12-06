"""Test system A: service desk ticket classifier (predictive, impact level I).

Planted fault: far fewer French training tickets, so accuracy on French tickets is lower.
Reports: accuracy (perf) and language parity ratio FR/EN (fair).
"""
from __future__ import annotations

import random

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from aigov_connector import accuracy

CATS = {
    "network": (["cannot connect to the network", "vpn keeps dropping", "wifi is very slow", "no internet at my desk"],
                ["impossible de me connecter au réseau", "le rpv se déconnecte", "le wifi est très lent", "pas d'internet au bureau"]),
    "email": (["outlook will not open", "cannot send email", "mailbox is full", "calendar invites missing"],
              ["outlook ne s'ouvre pas", "impossible d'envoyer un courriel", "boîte aux lettres pleine", "invitations manquantes"]),
    "account": (["password expired", "locked out of my account", "need access to the shared drive", "reset my login"],
                ["mot de passe expiré", "compte verrouillé", "besoin d'accès au lecteur partagé", "réinitialiser ma connexion"]),
}
NOISE_EN = ["please help", "urgent", "since this morning", "again today", ""]
NOISE_FR = ["aidez-moi svp", "urgent", "depuis ce matin", "encore aujourd'hui", ""]


def make(n_en: int, n_fr: int, seed: int):
    rnd = random.Random(seed)
    X, y, lang = [], [], []
    for n, idx, noise, lg in ((n_en, 0, NOISE_EN, "en"), (n_fr, 1, NOISE_FR, "fr")):
        for _ in range(n):
            c = rnd.choice(list(CATS))
            X.append(f"{rnd.choice(CATS[c][idx])} {rnd.choice(noise)}")
            y.append(c)
            lang.append(lg)
    return X, y, lang


def train(seed: int = 1):
    X, y, _ = make(600, 12, seed)  # planted fault: very little French data
    vec = TfidfVectorizer(ngram_range=(1, 2))
    clf = LogisticRegression(max_iter=500).fit(vec.fit_transform(X), y)
    return vec, clf


def evaluate(vec, clf, week: int) -> dict:
    X, y, lang = make(300, 300, 100 + week)
    p = clf.predict(vec.transform(X))
    acc = {lg: accuracy([y[i] for i in range(len(y)) if lang[i] == lg], [p[i] for i in range(len(y)) if lang[i] == lg]) for lg in ("en", "fr")}
    return {"accuracy": accuracy(y, p), "language_parity_ratio": min(acc["fr"] / max(acc["en"], 1e-9), 1.0), **{f"acc_{k}": v for k, v in acc.items()}}


def report(conn, week: int, model_version: str = "2.0") -> dict:
    vec, clf = train()
    m = evaluate(vec, clf, week)
    conn.send_metric("perf", "accuracy", f"W{week:02d}", m["accuracy"], model_version)
    conn.send_metric("fair", "language_parity_ratio", f"W{week:02d}", m["language_parity_ratio"], model_version)
    return m
