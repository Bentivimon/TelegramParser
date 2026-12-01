"""Z1-AUDIT-ANCHOR: verifies stored checkpoints against the live AuditLog
table - this is the actual tamper check, not just a syntax check of the
checkpoint files themselves.

Usage (same container as write_anchor_checkpoint.py):

    docker exec <management-app container> python verify_anchor_chain.py

Checks, in order:
1. The checkpoint files on disk form an unbroken hash chain among
   themselves (audit_anchor.verify_anchor_chain) - catches a deleted,
   reordered, or edited checkpoint file.
2. Every checkpoint's anchored (AuditLog.Id, Hash) pair still matches what
   is currently in the live AuditLog table (audit_anchor.verify_against_
   audit_log) - catches the AuditLog table itself being rewritten after a
   checkpoint was taken, which is the scenario this whole module exists
   to detect (see audit_anchor.py's module docstring).

Exits 0 with "OK" and no violations listed if both checks pass (including
the trivial case of zero checkpoints existing yet). Exits 1 and lists
every violation otherwise.
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select

import audit_anchor
from db import async_session
from models import AuditLogEntry


async def _all_audit_hashes() -> dict[int, str]:
    async with async_session() as session:
        stmt = select(AuditLogEntry.Id, AuditLogEntry.Hash)
        rows = (await session.execute(stmt)).all()
        return {row.Id: row.Hash for row in rows}


def main() -> int:
    checkpoints = audit_anchor.read_all_checkpoints()
    if not checkpoints:
        print("No checkpoints written yet (see write_anchor_checkpoint.py). OK.")
        return 0

    violations = audit_anchor.verify_anchor_chain(checkpoints)

    audit_hashes = asyncio.run(_all_audit_hashes())
    violations += audit_anchor.verify_against_audit_log(checkpoints, audit_hashes)

    if not violations:
        print(f"OK - {len(checkpoints)} checkpoint(s) verified, no violations.")
        return 0

    print(f"FOUND {len(violations)} violation(s):")
    for v in violations:
        print(f"  checkpoint seq={v.seq}: {v.reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
