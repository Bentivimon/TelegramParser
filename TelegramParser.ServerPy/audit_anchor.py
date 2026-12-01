"""Z1-AUDIT-ANCHOR: external anchor for the AuditLog hash chain.

audit_log.py's hash chain is tamper-evident but self-contained: every row
commits to the previous row's Hash, but all of that data lives in the same
Postgres database. A sufficiently privileged attacker (e.g. anyone with
direct DB access, or root inside the postgres container) could rewrite the
*entire* AuditLog table self-consistently - recomputing every Hash from
scratch so the chain still verifies internally - and nothing inside the
database itself could tell the difference. That gap is called out
explicitly in audit_log.py's docstring and in docs/security_policy.md.

This module closes part of that gap the same way certificate-transparency
logs and most "append-only ledger" designs do: periodically take the
current tip of the AuditLog chain (the latest row's Id + Hash + a row
count) and write it to a *separate* store that an attacker who only has DB
access cannot also silently rewrite - a checkpoint file on the filesystem,
written once (O_CREAT|O_EXCL, same technique raw_storage.py uses for RAW
artifacts) and never overwritten.

What this provides: for any audit-log rewrite that happened *before* the
most recent checkpoint, verify_against_audit_log() below will detect that
the row now stored under a previously-anchored Id no longer has the Hash
that was anchored - proof that history was altered after that checkpoint
was taken. Rows written *after* the last checkpoint are only as safe as
the next checkpoint being taken; this is a periodic anchor, not a
real-time one.

What this does NOT yet provide: a checkpoint file written to the same
filesystem/host as the database is still a *local* anchor - an attacker
with root on that machine could delete or rewrite the checkpoint files
too. Closing that fully needs the checkpoints to leave the machine (e.g.
copied into the offsite/off-host backup described in
docs/backup_recovery.md, or published to an external timestamping
service) - this module produces the checkpoints and verifies against
them, but does not yet ship them anywhere external. See
write_anchor_checkpoint.py's module docstring for how it is meant to be
scheduled, and docs/security_policy.md for this remaining gap.

The checkpoint chain is itself hash-chained (PrevAnchorHash/AnchorHash)
for the same reason AuditLog itself is: so that even the sequence of
checkpoints can be verified as unbroken, not just each checkpoint in
isolation.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ANCHOR_ROOT = Path(os.getenv("AUDIT_ANCHOR_ROOT", "/app/audit_anchor"))
GENESIS_ANCHOR_HASH = "0" * 64


class AuditAnchorError(Exception):
    """Raised on any attempt to violate the write-once guarantee for a
    checkpoint file, or when a checkpoint file is missing/unreadable."""


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_checkpoint(seq: int, audit_log_id: int, audit_log_hash: str,
                          row_count: int, created_utc_iso: str,
                          prev_anchor_hash: str) -> str:
    parts = [str(seq), str(audit_log_id), audit_log_hash, str(row_count),
              created_utc_iso, prev_anchor_hash]
    return "\x00".join(parts)


def compute_anchor_hash(seq: int, audit_log_id: int, audit_log_hash: str,
                         row_count: int, created_utc_iso: str,
                         prev_anchor_hash: str) -> str:
    row = canonical_checkpoint(seq, audit_log_id, audit_log_hash, row_count,
                                created_utc_iso, prev_anchor_hash)
    return hashlib.sha256(row.encode("utf-8")).hexdigest()


@dataclass
class Checkpoint:
    seq: int
    audit_log_id: int
    audit_log_hash: str
    row_count: int
    created_utc: str
    prev_anchor_hash: str
    anchor_hash: str

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "audit_log_id": self.audit_log_id,
            "audit_log_hash": self.audit_log_hash,
            "row_count": self.row_count,
            "created_utc": self.created_utc,
            "prev_anchor_hash": self.prev_anchor_hash,
            "anchor_hash": self.anchor_hash,
        }


def build_checkpoint(seq: int, audit_log_id: int, audit_log_hash: str,
                      row_count: int, prev_anchor_hash: str) -> Checkpoint:
    created_utc = utcnow_iso()
    anchor_hash = compute_anchor_hash(seq, audit_log_id, audit_log_hash,
                                       row_count, created_utc, prev_anchor_hash)
    return Checkpoint(seq, audit_log_id, audit_log_hash, row_count,
                       created_utc, prev_anchor_hash, anchor_hash)


def _checkpoint_filename(seq: int, audit_log_id: int) -> str:
    return f"{seq:08d}_{audit_log_id:020d}.json"


def _exclusive_write_json(path: Path, payload: dict) -> None:
    """Create-only write, same technique as raw_storage.py's
    _exclusive_write_bytes: fails instead of silently overwriting, then
    chmod's to read-only as a secondary deterrent. Duplicated here (rather
    than imported) because raw_storage.py's helper is module-private and
    the two write-once stores are conceptually separate - raw comment
    artifacts vs. audit-chain checkpoints - even though the mechanism is
    identical."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError as exc:
        raise AuditAnchorError(f"refusing to overwrite existing checkpoint at {path}") from exc
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    finally:
        os.chmod(path, 0o444)


def read_all_checkpoints(root: Path = ANCHOR_ROOT) -> list[Checkpoint]:
    if not root.exists():
        return []
    checkpoints = []
    for path in sorted(root.glob("*.json")):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        checkpoints.append(Checkpoint(**data))
    checkpoints.sort(key=lambda c: c.seq)
    return checkpoints


def last_checkpoint(root: Path = ANCHOR_ROOT) -> Checkpoint | None:
    checkpoints = read_all_checkpoints(root)
    return checkpoints[-1] if checkpoints else None


def write_checkpoint(audit_log_id: int, audit_log_hash: str, row_count: int,
                      root: Path = ANCHOR_ROOT) -> Checkpoint:
    """Builds and durably writes the next checkpoint. Not safe to call
    concurrently from multiple processes against the same root (no
    locking) - callers (write_anchor_checkpoint.py) are expected to run as
    a single scheduled job, matching how backup/*.ps1 already assume a
    single scheduled invocation."""
    prev = last_checkpoint(root)
    seq = (prev.seq + 1) if prev else 0
    prev_hash = prev.anchor_hash if prev else GENESIS_ANCHOR_HASH
    checkpoint = build_checkpoint(seq, audit_log_id, audit_log_hash, row_count, prev_hash)
    path = root / _checkpoint_filename(checkpoint.seq, checkpoint.audit_log_id)
    _exclusive_write_json(path, checkpoint.to_dict())
    return checkpoint


@dataclass
class AnchorViolation:
    seq: int
    reason: str
    # "anchor hash mismatch" (a checkpoint file's own content was tampered)
    # "prev anchor hash mismatch" (a checkpoint file was deleted/reordered)
    # "audit log hash mismatch" (the live AuditLog row no longer has the
    #   Hash this checkpoint anchored - the actual tamper signal this
    #   whole module exists to catch)
    # "audit log row missing" (the anchored row no longer exists at all)


def verify_anchor_chain(checkpoints: list[Checkpoint]) -> list[AnchorViolation]:
    """Checks the checkpoint files are themselves an unbroken chain - pure,
    no DB/filesystem access beyond what the caller already loaded."""
    violations: list[AnchorViolation] = []
    expected_prev = GENESIS_ANCHOR_HASH
    for cp in checkpoints:
        recomputed = compute_anchor_hash(cp.seq, cp.audit_log_id, cp.audit_log_hash,
                                          cp.row_count, cp.created_utc, cp.prev_anchor_hash)
        if recomputed != cp.anchor_hash:
            violations.append(AnchorViolation(cp.seq, "anchor hash mismatch"))
        if cp.prev_anchor_hash != expected_prev:
            violations.append(AnchorViolation(cp.seq, "prev anchor hash mismatch"))
        expected_prev = cp.anchor_hash
    return violations


def verify_against_audit_log(checkpoints: list[Checkpoint],
                              audit_rows_by_id: dict[int, str]) -> list[AnchorViolation]:
    """Cross-checks each checkpoint against the *live* AuditLog table.

    audit_rows_by_id: {Id: Hash} for every row currently in AuditLog (the
    caller loads this from the database - kept out of this module so the
    hash-comparison logic stays pure/unit-testable, same split as
    audit_log.verify_chain_rows()). This is the actual tamper check: if
    the row anchored at audit_log_id no longer carries audit_log_hash (or
    is gone entirely), the table was rewritten after this checkpoint was
    taken."""
    violations: list[AnchorViolation] = []
    for cp in checkpoints:
        live_hash = audit_rows_by_id.get(cp.audit_log_id)
        if live_hash is None:
            violations.append(AnchorViolation(cp.seq, "audit log row missing"))
        elif live_hash != cp.audit_log_hash:
            violations.append(AnchorViolation(cp.seq, "audit log hash mismatch"))
    return violations
