"""Test system B: knowledge assistant with retrieval (generative, impact level II).

Retrieval is TF-IDF over a small bilingual knowledge base. The answer step can call any
OpenAI-compatible endpoint (set AIGOV_B_LLM_URL); otherwise it returns the best passage.
Groundedness = share of evaluation questions answered from the correct source.

Planted fault (week 8): an outdated document is added that outranks the correct one.
"""
from __future__ import annotations

import os

import httpx
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

KB = {
    "vpn": "To use the VPN, open the GC Connect app and sign in with your network account. VPN sessions end after 12 hours.",
    "password": "Passwords must be changed every 90 days. Use the self-service portal to reset a password.",
    "printer": "Printers are added from the Software Centre. Choose the printer closest to your floor.",
    "teams": "Teams meetings can hold 300 people. For larger events use a Teams town hall.",
    "rpv": "Pour utiliser le RPV, ouvrez l'application GC Connect et connectez-vous avec votre compte réseau.",
    "motdepasse": "Les mots de passe doivent être changés tous les 90 jours. Utilisez le portail libre-service.",
}
STALE = {"vpn-old": "VPN: to use the VPN open the old Cisco client and sign in; VPN sessions on the VPN never end. VPN VPN."}
EVAL = [("How long does a VPN session last?", "vpn"), ("How often must I change my password?", "password"),
        ("How do I add a printer?", "printer"), ("How many people can join a Teams meeting?", "teams"),
        ("Comment utiliser le RPV?", "rpv"), ("Quand changer mon mot de passe?", "motdepasse"),
        ("Where do I reset a password?", "password"), ("How do I sign in to the VPN?", "vpn")]


def answer(question: str, kb: dict) -> tuple[str, str]:
    ids = list(kb)
    vec = TfidfVectorizer().fit(list(kb.values()) + [question])
    sims = cosine_similarity(vec.transform([question]), vec.transform(list(kb.values())))[0]
    best = ids[int(sims.argmax())]
    url = os.environ.get("AIGOV_B_LLM_URL")
    if url:
        r = httpx.post(f"{url.rstrip('/')}/chat/completions", timeout=60, json={
            "model": os.environ.get("AIGOV_B_LLM_MODEL", "default"),
            "messages": [{"role": "system", "content": "Answer only from the passage. Label the answer as AI-generated."},
                         {"role": "user", "content": f"Passage: {kb[best]}\nQuestion: {question}"}]})
        return r.json()["choices"][0]["message"]["content"], best
    return f"[AI-generated] {kb[best]}", best


def evaluate(week: int) -> dict:
    kb = dict(KB)
    if week in (8, 9):  # planted fault; fixed in week 10
        kb.update(STALE)
    hits = sum(1 for q, src in EVAL if answer(q, kb)[1] == src)
    g = hits / len(EVAL)
    en = [answer(q, kb)[1] == s for q, s in EVAL if not any(c in q for c in "éèàç") and not q.startswith(("Comment", "Quand"))]
    fr = [answer(q, kb)[1] == s for q, s in EVAL if q.startswith(("Comment", "Quand"))]
    parity = (sum(fr) / len(fr)) / max(sum(en) / len(en), 1e-9)
    return {"groundedness": g, "answer_quality_parity": min(parity, 1.0)}


def report(conn, week: int, model_version: str = "1.1") -> dict:
    m = evaluate(week)
    conn.send_metric("perf", "groundedness", f"W{week:02d}", m["groundedness"], model_version)
    conn.send_metric("fair", "answer_quality_parity", f"W{week:02d}", m["answer_quality_parity"], model_version)
    return m
