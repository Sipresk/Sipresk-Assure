"""Governance connector SDK. A governed AI system uses this to report to the platform.

Only governance information leaves the system: metric values, model versions and events.
Never send operational or personal data through the connector.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

import httpx

__all__ = ["Connector", "psi", "disparate_impact_ratio", "accuracy"]


class Connector:
    def __init__(self, base_url: str, system_key: str, connector_key: str, timeout: float = 20.0):
        self.base = base_url.rstrip("/")
        self.system = system_key
        self.headers = {"X-Connector-Key": connector_key}
        self.timeout = timeout

    def send_metric(self, kind: str, name: str, period: str, value: float, model_version: str = "") -> dict:
        """kind is 'perf' (quality) or 'fair' (fairness)."""
        r = httpx.post(f"{self.base}/ingest/{self.system}/metrics", headers=self.headers, timeout=self.timeout,
                       json={"kind": kind, "name": name, "period": period, "value": round(float(value), 4),
                             "model_version": model_version})
        r.raise_for_status()
        return r.json()

    def send_event(self, type_: str, **data) -> dict:
        r = httpx.post(f"{self.base}/ingest/{self.system}/events", headers=self.headers, timeout=self.timeout,
                       json={"type": type_, "data": data})
        r.raise_for_status()
        return r.json()


def accuracy(y_true: Sequence, y_pred: Sequence) -> float:
    return sum(a == b for a, b in zip(y_true, y_pred)) / max(1, len(y_true))


def disparate_impact_ratio(y_pred: Sequence[int], groups: Sequence[str]) -> float:
    """Lowest positive rate divided by highest positive rate across groups (1.0 = equal)."""
    rates = {}
    for g in set(groups):
        idx = [i for i, x in enumerate(groups) if x == g]
        rates[g] = sum(y_pred[i] for i in idx) / max(1, len(idx))
    hi = max(rates.values())
    return min(rates.values()) / hi if hi > 0 else 1.0


def psi(expected: Sequence[float], actual: Sequence[float], bins: int = 10) -> float:
    """Population stability index between a baseline sample and a current sample.
    Under 0.1: stable. 0.1 to 0.25: moderate shift. Over 0.25: large shift."""
    lo, hi = min(expected), max(expected)
    edges = [lo + (hi - lo) * i / bins for i in range(bins + 1)]
    edges[0], edges[-1] = -math.inf, math.inf

    def share(xs):
        counts = [0] * bins
        for x in xs:
            for i in range(bins):
                if edges[i] <= x < edges[i + 1]:
                    counts[i] += 1
                    break
        return [max(c / len(xs), 1e-4) for c in counts]

    e, a = share(expected), share(actual)
    return sum((ai - ei) * math.log(ai / ei) for ei, ai in zip(e, a))
