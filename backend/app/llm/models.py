"""Model choice. Presets live in backend/llm-models.yaml; the platform admin picks one at run time."""
from __future__ import annotations

import os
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
        url = s.llm_base_url or ""
        # Anything that is not a server on this network is a hosted API: the text leaves the
        # department. Name it so the AI model page can say so instead of showing a bare URL.
        host = url.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower()
        local = (not host) or host in {"localhost", "127.0.0.1", "::1", "host.docker.internal"} \
            or host.endswith(".local") or host.endswith(".internal")
        vendor = {"api.groq.com": "Groq", "api.openai.com": "OpenAI", "api.anthropic.com": "Anthropic",
                  "api.mistral.ai": "Mistral", "api.together.xyz": "Together AI",
                  "api.cohere.ai": "Cohere", "openrouter.ai": "OpenRouter"}.get(host)
        if local:
            name = s.llm_model
            note = "Set by AIGOV_LLM_MODEL and AIGOV_LLM_BASE_URL."
        else:
            where = vendor or host
            name = f"{s.llm_model} ({where})"
            note = (f"Reached over the internet at {where}, so the text leaves your network. Set by "
                    f"AIGOV_LLM_BASE_URL and AIGOV_LLM_MODEL. The privacy guard still removes "
                    f"personal data first. Confirm your department's policy before using it.")
        return {"key": "custom", "name": name, "model": s.llm_model, "base_url": url, "gpus": None,
                "gated": None, "hosted": not local, "vendor": vendor or (None if local else host),
                "max_classification": s.llm_max_classification if local else "UNCLASSIFIED",
                "note": note}
    p = presets()["models"].get(key)
    if not p:
        raise ValueError(f"Unknown model {key}. Choose one of: {', '.join(keys())}")
    if p.get("base_url"):  # hosted API
        model = os.environ.get(p.get("model_env", ""), "") or p["model"]
        return {"key": key, **p, "model": model, "gpus": None, "gated": None}
    host = s.llm_host.rstrip("/")
    return {"key": key, **p, "base_url": f"{host}:{p['port']}/v1"}


def api_key(m: dict) -> str:
    """Hosted presets read their key from their own environment variable; local ones use AIGOV_LLM_API_KEY."""
    env = m.get("api_key_env")
    return os.environ.get(env, "") if env else get_settings().llm_api_key


def max_classification(settings) -> str:
    """A hosted API may get a lower ceiling than the department's own servers."""
    m = active_info(settings)
    return m.get("max_classification") or settings.llm_max_classification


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
    return status(m, timeout)[0]


def status(m: dict, timeout: float = 1.5) -> tuple[bool, str]:
    """(answers, why). The reason is shown in the AI model page so "no" is not a dead end."""
    if m.get("hosted"):
        # Do not call a paid API just to check; a key must be set.
        if api_key(m):
            return True, "A key is set. The API itself is not called just to check."
        env = m.get("api_key_env")
        return False, (f"No key. Set {env} on the server." if env
                       else "No key. Set AIGOV_LLM_API_KEY on the server.")
    try:
        r = httpx.get(f"{m['base_url']}/models", timeout=timeout)
    except httpx.HTTPError:
        return False, (f"Nothing answers at {m['base_url']}. Start it with: "
                       f"scripts/serve-model.sh {m['key']}")
    if r.status_code != 200:
        return False, f"The server at {m['base_url']} answered {r.status_code}."
    try:
        served = [x.get("id") for x in r.json().get("data", [])]
    except ValueError:
        return False, f"The server at {m['base_url']} did not answer with JSON."
    if m["model"] in served:
        return True, "Answering."
    return False, (f"A server is running there but serves {', '.join(served) or 'nothing'}, "
                   f"not {m['model']}.")


def active(settings) -> tuple[str, str]:
    """(model id, base URL) that a gateway with these settings will call."""
    if settings.llm_preset == "custom":
        return settings.llm_model, settings.llm_base_url
    m = resolve(settings.llm_preset) if settings.llm_preset else current()
    return m["model"], m["base_url"]


def active_info(settings) -> dict:
    """Everything a gateway needs: model, base URL, key, JSON mode, hosted flag."""
    if settings.llm_preset == "custom":
        return {"model": settings.llm_model, "base_url": settings.llm_base_url, "api_key": settings.llm_api_key, "json_mode": True}
    m = resolve(settings.llm_preset) if settings.llm_preset else current()
    return {**m, "api_key": api_key(m), "json_mode": m.get("json_mode", True)}
