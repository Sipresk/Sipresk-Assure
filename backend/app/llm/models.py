"""Model choice. Presets live in backend/llm-models.yaml; the platform admin picks one at run time."""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import httpx
import yaml

from ..config import get_settings

FILE = Path(__file__).resolve().parents[2] / "llm-models.yaml"
_cache: dict = {"key": None, "at": 0.0}
TTL = 10.0  # seconds; every API worker picks up an admin's change within this time


@lru_cache
def presets() -> dict:
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))


def keys() -> list[str]:
    return list(presets()["models"]) + ["custom"]


def resolve(key: str) -> dict:
    s = get_settings()
    if key == "custom":
        return {"key": "custom", "name": s.llm_model, "model": s.llm_model, "base_url": s.llm_base_url, "gpus": None,
                "gated": None, "note": "Set by AIGOV_LLM_MODEL and AIGOV_LLM_BASE_URL."}
    p = presets()["models"].get(key)
    if not p:
        raise ValueError(f"Unknown model {key}. Choose one of: {', '.join(keys())}")
    host = s.llm_host.rstrip("/")
    return {"key": key, **p, "base_url": f"{host}:{p['port']}/v1"}


def _stored() -> str | None:
    """The admin's choice, kept in the platform_settings table (shared by all workers)."""
    now = time.monotonic()
    if now - _cache["at"] < TTL:
        return _cache["key"]
    key = None
    try:
        from ..db import new_session
        from ..models import PlatformSetting
        with new_session() as db:
            row = db.get(PlatformSetting, "llm_preset")
            key = row.value if row and row.value in keys() else None
    except Exception:  # no database yet (scripts, tests without a DB)
        key = None
    _cache.update(key=key, at=now)
    return key


def current_key() -> str:
    """Environment variable first (for scripts and evaluation runs), then the admin's choice, then the default."""
    return get_settings().llm_preset or _stored() or presets()["default"]


def current() -> dict:
    return resolve(current_key())


def select(db, key: str, who: str) -> dict:
    from datetime import UTC, datetime

    from ..models import PlatformSetting
    m = resolve(key)
    row = db.get(PlatformSetting, "llm_preset") or PlatformSetting(key="llm_preset")
    row.value, row.changed_by, row.changed_at = key, who, datetime.now(UTC)
    db.add(row)
    _cache.update(key=key, at=time.monotonic())
    return m


def reachable(m: dict, timeout: float = 1.5) -> bool:
    try:
        r = httpx.get(f"{m['base_url']}/models", timeout=timeout)
        return r.status_code == 200 and any(x.get("id") == m["model"] for x in r.json().get("data", []))
    except (httpx.HTTPError, ValueError):
        return False


def active(settings) -> tuple[str, str]:
    """(model id, base URL) that a gateway with these settings will call."""
    if settings.llm_preset == "custom":
        return settings.llm_model, settings.llm_base_url
    m = resolve(settings.llm_preset) if settings.llm_preset else current()
    return m["model"], m["base_url"]
