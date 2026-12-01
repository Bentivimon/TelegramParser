"""Z1-AUDIT-ANCHOR: takes one checkpoint of the current AuditLog chain tip.

Run this periodically (e.g. a scheduled job, the same way backup/*.ps1 are
meant to be registered with Windows Task Scheduler - see backup/README.md)
to give the hash chain in audit_log.py / AuditLogRepository an external
anchor point. See audit_anchor.py's module docstring for what this does
and does not protect against.

Usage (from the host, management-app container not yet given its own
service name constant in docker-compose.yml, so substitute the actual
container name from `docker compose ps`):

    docker exec <management-app container> python write_anchor_checkpoint.py

Exits 0 and prints the new checkpoint on success. Exits 1 if AuditLog is
currently empty (nothing to anchor yet - not an error, just nothing to do).
Writes to AUDIT_ANCHOR_ROOT (see audit_anchor.py; defaults to
/app/audit_anchor inside the container), which should be a mounted volume
the same way raw_storage/, output/, and sessions/ already are, so
checkpoints survive container recreation and get swept up by the regular
backup - see backup/README.md "Known gaps" for why copying this directory
off the primary host as well is still a recommended, not-yet-automated,
next step.
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import func, select

import audit_anchor
from db import async_session
from models import AuditLogEntry


async def _latest_audit_row() -> tuple[int, str, int] | None:
    async with async_session() as session:
        count_stmt = select(func.count()).select_from(AuditLogEntry)
        row_count = (await session.execute(count_stmt)).scalar_one()
        if row_count == 0:
            return None
        latest_stmt = (
            select(AuditLogEntry.Id, AuditLogEntry.Hash)
            .order_by(AuditLogEntry.Id.desc())
            .limit(1)
        )
        latest_id, latest_hash = (await session.execute(latest_stmt)).one()
        return latest_id, latest_hash, row_count


def main() -> int:
    latest = asyncio.run(_latest_audit_row())
    if latest is None:
        print("AuditLog is empty - nothing to anchor yet.")
        return 1
    audit_log_id, audit_log_hash, row_count = latest
    checkpoint = audit_anchor.write_checkpoint(audit_log_id, audit_log_hash, row_count)
    print(f"Wrote checkpoint seq={checkpoint.seq} "
          f"anchoring AuditLog.Id={checkpoint.audit_log_id} "
          f"(Hash={checkpoint.audit_log_hash[:12]}..., row_count={checkpoint.row_count}) "
          f"anchor_hash={checkpoint.anchor_hash[:12]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
