"""Z1-RBAC: role-based access and per-actor identity for management-app's
`/api/telegram/*` routes.

Until now every call was gated by a single shared `X-Api-Key` header
checked against one hardcoded/env constant (see app.py's old
`verify_api_key`), and every row written to `AuditLog` was attributed to
the literal constant `"api-key"` - there was no way to tell which caller
did what, and no way to grant a caller less than full access. This module
replaces that with a small, intentionally simple registry: each API key
maps to an *identity* (an actor name, for the audit log) and a *role*
(one of the roles already described, as a target, in
docs/security_policy.md's Roles table), and each route declares which
permission it needs.

Configuration (see .env.example): `MANAGEMENT_API_KEYS`, a JSON object
mapping key -> {"actor": "...", "role": "..."}, e.g.:

    MANAGEMENT_API_KEYS={"<key>": {"actor": "alice", "role": "analyst"}}

If `MANAGEMENT_API_KEYS` is not set, this falls back to the single
`MANAGEMENT_API_KEY` env var (same one app.py always read) mapped to
actor "api-key" / role "admin" - i.e. exactly today's behaviour - so an
already-deployed stack keeps working unchanged until someone deliberately
configures per-person keys. A malformed `MANAGEMENT_API_KEYS` value (bad
JSON, missing "actor"/"role", or an unknown role) raises at import time,
the same fail-loud philosophy as the Z1-SECRETS change in app.py: better
to refuse to start than to silently run with broken access control.

What this does NOT yet provide: there is still no login/session/rotation
flow, no per-key expiry, and no UI for managing keys - adding or removing
one still means hand-editing `MANAGEMENT_API_KEYS` and restarting
management-app. The two analytics services (ChannelAudience, Detection)
are entirely out of scope here - they still check one shared
ANALYTICS_API_TOKEN with no role distinction (see docs/security_policy.md).
And this is authorization only: there is still no authentication *of a
person* behind a key (anyone holding the key string is that identity).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

from fastapi import Header, HTTPException

# Roles mirror docs/security_policy.md's Roles table. "admin" is a
# superset of every other role's permissions (see ROLE_PERMISSIONS).
VALID_ROLES = {"admin", "collector", "analyst", "auditor"}

# One entry per distinct operation a route can require. Kept as plain
# strings (not an enum) so they line up 1:1 with the `operation` already
# passed to TelegramManagementService.audit() at each call site.
_ANALYST_OPS = {"stats_query", "export_excel", "search", "export_search"}
_COLLECTOR_OPS = {"collect", "qr_manage"}
_AUDITOR_OPS = {"audit_read"}  # forward-looking: no API route exposes the
# audit log for reading yet, but the role and permission exist so adding
# one later (checklist's "Auditor: read-only access to audit log and
# integrity manifests") doesn't need another RBAC redesign.

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "analyst": set(_ANALYST_OPS),
    "collector": set(_COLLECTOR_OPS),
    "auditor": set(_AUDITOR_OPS),
    "admin": _ANALYST_OPS | _COLLECTOR_OPS | _AUDITOR_OPS,
}


class RbacConfigError(Exception):
    """Raised at import time if MANAGEMENT_API_KEYS is present but
    malformed - fail loudly at startup rather than silently granting
    broken/no access."""


@dataclass(frozen=True)
class Identity:
    actor: str
    role: str


def _load_registry() -> dict[str, Identity]:
    raw = os.environ.get("MANAGEMENT_API_KEYS")
    if not raw:
        # Legacy fallback: today's single-key, full-access behaviour.
        # MANAGEMENT_API_KEY is required by app.py already (os.environ[...]
        # there raises if it's missing), so this module doesn't re-check
        # that - it only runs this fallback when app.py would already have
        # failed to start without it.
        legacy_key = os.environ.get("MANAGEMENT_API_KEY")
        if not legacy_key:
            return {}
        return {legacy_key: Identity(actor="api-key", role="admin")}

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RbacConfigError(f"MANAGEMENT_API_KEYS is not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise RbacConfigError("MANAGEMENT_API_KEYS must be a JSON object of {key: {actor, role}}")

    registry: dict[str, Identity] = {}
    for key, entry in parsed.items():
        if not isinstance(entry, dict) or "actor" not in entry or "role" not in entry:
            raise RbacConfigError(
                f'MANAGEMENT_API_KEYS entry for a key is missing "actor"/"role": {entry!r}'
            )
        role = entry["role"]
        if role not in VALID_ROLES:
            raise RbacConfigError(
                f"MANAGEMENT_API_KEYS entry has unknown role {role!r}; must be one of {sorted(VALID_ROLES)}"
            )
        registry[key] = Identity(actor=str(entry["actor"]), role=role)
    return registry


# Built once at import time (same lifecycle as app.py's API_KEY constant) -
# deliberately not reloaded per-request, so a key added to the env var
# requires a restart, same as every other env-sourced config here.
_REGISTRY = _load_registry()


async def get_identity(x_api_key: str = Header(...)) -> Identity:
    identity = _REGISTRY.get(x_api_key)
    if identity is None:
        raise HTTPException(status_code=403, detail="Forbidden")
    return identity


def require_permission(operation: str):
    """Dependency factory: `Depends(require_permission("search"))`.

    Reuses get_identity() as a sub-dependency - FastAPI caches dependency
    results per request, so the X-Api-Key header is only parsed/looked up
    once even though a route typically also wants the Identity itself
    (e.g. to pass identity.actor into service.audit(...))."""
    from fastapi import Depends

    async def _check(identity: Identity = Depends(get_identity)) -> Identity:
        if operation not in ROLE_PERMISSIONS.get(identity.role, set()):
            raise HTTPException(
                status_code=403,
                detail=f"role {identity.role!r} is not permitted to perform {operation!r}",
            )
        return identity

    return _check
