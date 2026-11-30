"""Z1-AUDIT-ACCESS / P1-IB-AUDIT

Tamper-evident audit log: operations, access and exports are appended to
`AuditLog` (requires sql/migrations/0002_audit_log.sql) as a hash chain -
each row's Hash commits to its own fields plus the previous row's Hash, the
same technique used by, e.g., certificate transparency logs. This is what
gives "захист цілісності журналу" (log integrity protection) a concrete,
checkable meaning: edit or delete any row and every row's Hash from that
point on stops matching a recomputation.

What this does NOT yet provide: RBAC (see docs/security_policy.md - there
is currently one shared API key, so `actor` below is a constant, not a real
per-user identity), and it does not sign the chain against an external/
offline anchor, so a sufficiently privileged attacker could still rewrite
the *entire* table consistently (recompute every hash from scratch). That
is a known limitation of a self-contained hash chain, not an oversight -
closing it would need an external anchor (e.g. periodically publishing the
latest Hash somewhere outside this database).

The hash-chain math here is pure/DB-free so it can be unit tested directly
(see tests/test_audit.py); TelegramParser.ServerPy/repositories.py's
AuditLogRepository is the thin DB-touching layer on top of it.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone

GENESIS_HASH = "0" * 64  # PrevHash of the very first row in the chain


def canonical_row(occurred_at_utc_iso: str, actor: str, operation: str,
                   resource: str | None, status: str, detail: str | None,
                   prev_hash: str) -> str:
    # NUL-separated, fixed field order - deliberately simple/inspectable
    # rather than JSON, so there is only one way to serialize a given row.
    parts = [occurred_at_utc_iso, actor, operation, resource or "", status, detail or "", prev_hash]
    return "\x00".join(parts)


def compute_hash(occurred_at_utc_iso: str, actor: str, operation: str,
                  resource: str | None, status: str, detail: str | None,
                  prev_hash: str) -> str:
    row = canonical_row(occurred_at_utc_iso, actor, operation, resource, status, detail, prev_hash)
    return hashlib.sha256(row.encode("utf-8")).hexdigest()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    """Convenience for callers (e.g. tests) that only need the string;
    the repository itself uses utcnow() so it can store the same object
    it hashed - see repositories.py's AuditLogRepository.append()."""
    return utcnow().isoformat()


@dataclass
class ChainViolation:
    row_id: int
    reason: str  # "hash mismatch" (fields tampered) | "prev_hash mismatch" (row deleted/reordered)


def verify_chain_rows(rows: list[dict]) -> list[ChainViolation]:
    """rows: dicts with Id, OccurredAtUtc (iso str), Actor, Operation, Resource,
    Status, Detail, PrevHash, Hash - ordered by Id ascending (oldest first).
    Pure function so it is testable without a database."""
    violations: list[ChainViolation] = []
    expected_prev = GENESIS_HASH
    for row in rows:
        recomputed = compute_hash(
            row["OccurredAtUtc"], row["Actor"], row["Operation"],
            row.get("Resource"), row["Status"], row.get("Detail"), row["PrevHash"],
        )
        if recomputed != row["Hash"]:
            violations.append(ChainViolation(row["Id"], "hash mismatch"))
        if row["PrevHash"] != expected_prev:
            violations.append(ChainViolation(row["Id"], "prev_hash mismatch"))
        expected_prev = row["Hash"]
    return violations
