"""Z1-RBAC

Role-based access / per-actor identity for management-app (see
TelegramParser.ServerPy/rbac.py's module docstring for the full design -
the MANAGEMENT_API_KEYS registry format, the legacy single-key fallback,
and what is deliberately out of scope).

Exercises the registry-loading and permission-check logic directly - no
FastAPI TestClient/HTTP layer, no Docker/Postgres dependency, same spirit
as tests/test_audit.py testing audit_log's pure hash-chain math directly.
_load_registry()/require_permission() are ordinary functions underneath
FastAPI's Depends() wiring, so they are called directly here, including
passing an `identity=` keyword straight into the dependency-returning
closure require_permission() builds - that bypasses FastAPI's own header
parsing/injection, which is exactly the point: this suite is about the
role-permission logic, not about FastAPI itself.
"""
import asyncio

import pytest
from fastapi import HTTPException

import rbac


def _run(coro):
    return asyncio.run(coro)


# ---- registry loading -------------------------------------------------

def test_legacy_fallback_when_only_single_key_set(monkeypatch):
    monkeypatch.delenv("MANAGEMENT_API_KEYS", raising=False)
    monkeypatch.setenv("MANAGEMENT_API_KEY", "legacy-key-123")
    registry = rbac._load_registry()
    assert registry == {"legacy-key-123": rbac.Identity(actor="api-key", role="admin")}


def test_legacy_fallback_empty_string_treated_as_unset(monkeypatch):
    """docker-compose.yml passes MANAGEMENT_API_KEYS: ${MANAGEMENT_API_KEYS:-}
    so an unconfigured .env still comes through as an empty string, not an
    absent variable - that must behave exactly like "unset"."""
    monkeypatch.setenv("MANAGEMENT_API_KEYS", "")
    monkeypatch.setenv("MANAGEMENT_API_KEY", "legacy-key-123")
    registry = rbac._load_registry()
    assert registry == {"legacy-key-123": rbac.Identity(actor="api-key", role="admin")}


def test_no_keys_configured_at_all_gives_empty_registry(monkeypatch):
    monkeypatch.delenv("MANAGEMENT_API_KEYS", raising=False)
    monkeypatch.delenv("MANAGEMENT_API_KEY", raising=False)
    assert rbac._load_registry() == {}


def test_multi_key_registry_parsed_correctly(monkeypatch):
    monkeypatch.setenv(
        "MANAGEMENT_API_KEYS",
        '{"key-a": {"actor": "alice", "role": "admin"}, '
        '"key-b": {"actor": "oksana", "role": "analyst"}}',
    )
    registry = rbac._load_registry()
    assert registry == {
        "key-a": rbac.Identity(actor="alice", role="admin"),
        "key-b": rbac.Identity(actor="oksana", role="analyst"),
    }


def test_malformed_json_raises_config_error(monkeypatch):
    monkeypatch.setenv("MANAGEMENT_API_KEYS", "{not valid json")
    with pytest.raises(rbac.RbacConfigError):
        rbac._load_registry()


def test_missing_actor_or_role_raises_config_error(monkeypatch):
    monkeypatch.setenv("MANAGEMENT_API_KEYS", '{"key-a": {"role": "admin"}}')
    with pytest.raises(rbac.RbacConfigError):
        rbac._load_registry()


def test_unknown_role_raises_config_error(monkeypatch):
    monkeypatch.setenv("MANAGEMENT_API_KEYS", '{"key-a": {"actor": "alice", "role": "superuser"}}')
    with pytest.raises(rbac.RbacConfigError):
        rbac._load_registry()


def test_not_a_json_object_raises_config_error(monkeypatch):
    monkeypatch.setenv("MANAGEMENT_API_KEYS", '["key-a"]')
    with pytest.raises(rbac.RbacConfigError):
        rbac._load_registry()


# ---- role permissions ---------------------------------------------------

def test_admin_can_do_everything_every_other_role_can():
    everything = set()
    for role, ops in rbac.ROLE_PERMISSIONS.items():
        if role != "admin":
            everything |= ops
    assert everything <= rbac.ROLE_PERMISSIONS["admin"]


def test_analyst_cannot_collect_or_manage_qr():
    assert "collect" not in rbac.ROLE_PERMISSIONS["analyst"]
    assert "qr_manage" not in rbac.ROLE_PERMISSIONS["analyst"]


def test_collector_cannot_search_or_export():
    assert "search" not in rbac.ROLE_PERMISSIONS["collector"]
    assert "export_excel" not in rbac.ROLE_PERMISSIONS["collector"]
    assert "export_search" not in rbac.ROLE_PERMISSIONS["collector"]


def test_auditor_has_only_audit_read():
    assert rbac.ROLE_PERMISSIONS["auditor"] == {"audit_read"}


# ---- get_identity / require_permission dependency logic -----------------

def test_get_identity_rejects_unknown_key(monkeypatch):
    monkeypatch.setattr(rbac, "_REGISTRY", {"good-key": rbac.Identity("alice", "admin")})
    with pytest.raises(HTTPException) as exc_info:
        _run(rbac.get_identity(x_api_key="bad-key"))
    assert exc_info.value.status_code == 403


def test_get_identity_accepts_known_key(monkeypatch):
    monkeypatch.setattr(rbac, "_REGISTRY", {"good-key": rbac.Identity("alice", "admin")})
    identity = _run(rbac.get_identity(x_api_key="good-key"))
    assert identity == rbac.Identity("alice", "admin")


def test_require_permission_allows_role_with_permission():
    check = rbac.require_permission("search")
    identity = rbac.Identity(actor="oksana", role="analyst")
    result = _run(check(identity=identity))
    assert result is identity


def test_require_permission_rejects_role_without_permission():
    check = rbac.require_permission("collect")
    identity = rbac.Identity(actor="oksana", role="analyst")
    with pytest.raises(HTTPException) as exc_info:
        _run(check(identity=identity))
    assert exc_info.value.status_code == 403
