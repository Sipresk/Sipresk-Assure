"""Authentication and role-based access control (FR-16, NFR-03)."""
from __future__ import annotations

import secrets
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_session
from .models import Tenant, User

ROLE_NAMES = {
    "owner": "System owner",
    "reviewer": "Compliance reviewer",
    "admin": "Framework admin",
    "approver": "Approver",
    "auditor": "Auditor",
    "platform_admin": "Platform admin",
}

# action -> roles allowed
PERMISSIONS = {
    "system.register": {"owner", "platform_admin"},
    "system.edit": {"owner", "platform_admin"},
    "evidence.submit": {"owner"},
    "finding.review": {"reviewer"},
    "exception.grant": {"reviewer", "approver"},
    "framework.manage": {"admin"},
    "parameter.set": {"approver"},
    "reassess.run": {"admin", "reviewer"},
    "ticket.resolve": {"owner"},
    "audit.read": {"auditor", "reviewer", "admin", "platform_admin"},
    "privacy.preview": {"admin", "platform_admin"},
    "settings.manage": {"platform_admin"},
}


@dataclass
class CurrentUser:
    id: int
    username: str
    display_name: str
    role: str
    tenant_id: int
    tenant_key: str
    language: str = "en"

    @property
    def role_name(self) -> str:
        return ROLE_NAMES.get(self.role, self.role)

    def can(self, action: str) -> bool:
        return self.role in PERMISSIONS.get(action, set())

    def require(self, action: str) -> None:
        if not self.can(action):
            raise HTTPException(403, f"Your role ({self.role_name}) cannot do this: {action}.")


_jwk_client = None


def _decode_oidc(token: str) -> dict:
    global _jwk_client
    s = get_settings()
    if _jwk_client is None:
        _jwk_client = jwt.PyJWKClient(s.oidc_jwks_url)
    key = _jwk_client.get_signing_key_from_jwt(token).key
    return jwt.decode(token, key, algorithms=["RS256", "ES256"], audience=s.oidc_audience, issuer=s.oidc_issuer)


def get_user(
    db: Session = Depends(get_session),
    x_user: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    x_demo_password: str | None = Header(default=None),
) -> CurrentUser:
    s = get_settings()
    if s.auth_mode == "oidc":
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "Sign in required.")
        try:
            claims = _decode_oidc(authorization.split(" ", 1)[1])
        except Exception as e:  # noqa: BLE001
            raise HTTPException(401, f"Token rejected: {e}") from e
        username = claims.get("preferred_username") or claims["sub"]
        roles = claims.get(s.oidc_role_claim) or []
        role = next((r for r in (roles if isinstance(roles, list) else [roles]) if r in ROLE_NAMES), None)
        if not role:
            raise HTTPException(403, "Your account has no platform role.")
        tenant = db.scalar(select(Tenant).where(Tenant.key == claims.get(s.oidc_tenant_claim)))
        if not tenant:
            raise HTTPException(403, "Your account is not linked to a tenant.")
        u = db.scalar(select(User).where(User.username == username))
        if not u:
            u = User(tenant_id=tenant.id, username=username, display_name=claims.get("name", username), role=role)
            db.add(u)
            db.commit()
        u.role = role  # the identity provider is the source of truth for roles
        return CurrentUser(u.id, u.username, u.display_name, u.role, tenant.id, tenant.key, u.language)

    if not x_user:
        raise HTTPException(401, "Development mode: send the X-User header with a username.")
    u = db.scalar(select(User).where(User.username == x_user))
    if not u:
        raise HTTPException(401, f"Unknown user {x_user}.")
    # Public demo: the read-only role is open; every other role needs the password. The check is
    # here, not only in the web app, because the browser chooses which role it claims.
    if s.demo_write_password and u.role != s.demo_readonly_role:
        if not x_demo_password or not secrets.compare_digest(x_demo_password, s.demo_write_password):
            raise HTTPException(401, f"A password is required to use the {ROLE_NAMES.get(u.role, u.role)} role. "
                                     f"Write access to the demo is given on request: {s.demo_contact_email}.")
    t = db.get(Tenant, u.tenant_id)
    return CurrentUser(u.id, u.username, u.display_name, u.role, t.id, t.key, u.language)
