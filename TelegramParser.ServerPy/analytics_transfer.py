"""Z1-OFFLINE-DMZ ("DMZ collection tier separated from isolated analytics
tier, secured transfer, encryption, separate key management. Test:
analytics with no network.")

Until now, TelegramParser.ChannelAudience and TelegramParser.Detection
each queried the live `Comments` table directly over the network
(`load_data_from_pg()` in each service) - there was no DMZ/analytics
network split at all (see docs/security_policy.md's "Offline-first / DMZ
separation" section, previously "target - not yet implemented"), and
nothing closing the "secured transfer, encryption, separate key
management" wording even if there had been.

This module is the WRITE side of a one-way, filesystem-level handoff
from the collection tier to the analytics tier: management-app (the only
writer) queries `Comments`, serializes it to CSV, encrypts the whole
file with a symmetric key (`ANALYTICS_TRANSFER_KEY` - see
_fernet() below) that is deliberately NOT any of this project's other
credentials (POSTGRES_PASSWORD, MANAGEMENT_API_KEY, ANALYTICS_API_TOKEN),
and writes the ciphertext write-once (same O_CREAT|O_EXCL + chmod 0o444
technique as raw_storage.py/export_catalog.py/audit_anchor.py -
duplicated rather than imported, per this repo's established convention
of keeping independent WORM stores independent - see
export_catalog.py's module docstring) into ANALYTICS_TRANSFER_ROOT, a
directory bind-mounted read-write here and read-only into both analytics
services (see docker-compose.yml). A SHA-256/512 manifest of the
ciphertext is written alongside it, same pattern as every other
manifest in this project.

The READ side (decrypt + parse) is duplicated into
TelegramParser.ChannelAudience/analytics_transfer.py and
TelegramParser.Detection/analytics_transfer.py - each service ships its
own independent Docker image, same convention as analytics_provenance.py.

What this does and does not satisfy, honestly: with
docker-compose.yml's network split (collection_net vs. analytics_net -
see that file), the analytics services are no longer on the same Docker
network as `postgres` at all, so they cannot reach it even if they
wanted to - this is what makes "Test: analytics with no network" a real
property of the default topology, not just a code path that happens to
exist. The transfer itself is encrypted at rest with a key distinct from
every other credential in this project ("separate key management" in the
narrow sense of "a separate key", not a full PKI/key-exchange/rotation
scheme - the same ANALYTICS_TRANSFER_KEY still has to be copied to both
sides' `.env` files by whoever deploys this, which is a manual step, not
automated). "Secured transfer" here means a local bind-mount handoff
(no network hop for the data itself, encrypted at rest) rather than a
network transfer secured in flight (e.g. TLS) - see
docs/security_policy.md for the honest limitation this leaves for a
genuinely separate multi-host deployment, where the transfer would need
to cross an actual network and this encryption-at-rest alone would not
be sufficient on its own.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

TRANSFER_ROOT = Path(os.getenv("ANALYTICS_TRANSFER_ROOT", "/app/transfer"))
SCHEMA_VERSION = 1
MANIFEST_SUFFIX = ".manifest.json"
DATA_SUFFIX = ".csv.enc"

FIELDNAMES = [
    "Id", "ChannelUserName", "PostId", "CommentId", "CommentDate",
    "CommentText", "SenderId", "Country", "CollectionId",
]  # same columns TelegramParser.ChannelAudience/app.py's load_data_from_pg()
   # already selects - Id so analytics_topics.write_topic_assignments() can
   # still target exact rows, CollectionId so analytics_provenance.py's
   # RAW -> ANALYTICS link keeps working from a transfer file too.


class AnalyticsTransferError(Exception):
    """Raised if ANALYTICS_TRANSFER_KEY is not set, or on any attempt to
    overwrite an existing (write-once) transfer artifact."""


def _fernet() -> Fernet:
    key = os.getenv("ANALYTICS_TRANSFER_KEY")
    if not key:
        raise AnalyticsTransferError(
            "ANALYTICS_TRANSFER_KEY is not set - see .env.example. This key "
            "is deliberately separate from POSTGRES_PASSWORD / "
            "MANAGEMENT_API_KEY / ANALYTICS_API_TOKEN - see "
            "docs/security_policy.md's Offline-first / DMZ section. "
            "Generate one with: python3 -c "
            "\"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\""
        )
    return Fernet(key.encode("utf-8"))


def _sha(data: bytes) -> tuple[str, str]:
    return hashlib.sha256(data).hexdigest(), hashlib.sha512(data).hexdigest()


def _exclusive_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError as exc:
        raise AnalyticsTransferError(f"refusing to overwrite existing transfer artifact at {path}") from exc
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    finally:
        os.chmod(path, 0o444)


def serialize_csv(rows: list[dict[str, Any]], fieldnames: list[str] = FIELDNAMES) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def _row_dict(comment) -> dict[str, Any]:
    """comment: a models.Comment ORM instance (duck-typed here, not
    imported, to avoid coupling this module to models.py - any object
    with these attributes works)."""
    comment_date = getattr(comment, "CommentDate", None)
    collection_id = getattr(comment, "CollectionId", None)
    return {
        "Id": comment.Id,
        "ChannelUserName": comment.ChannelUserName,
        "PostId": comment.PostId,
        "CommentId": comment.CommentId,
        "CommentDate": comment_date.isoformat() if comment_date is not None else "",
        "CommentText": comment.CommentText,
        "SenderId": comment.SenderId,
        "Country": comment.Country,
        "CollectionId": str(collection_id) if collection_id is not None else "",
    }


def write_snapshot(comments: list, actor: str) -> dict:
    """Serializes `comments` (a list of models.Comment ORM instances, e.g.
    from CommentsRepository.get_all()) to CSV, encrypts it, and writes the
    ciphertext + a SHA-256/512 manifest write-once into TRANSFER_ROOT.
    Returns the manifest dict (also written as
    <transfer_id><MANIFEST_SUFFIX> next to <transfer_id><DATA_SUFFIX>).

    Raises AnalyticsTransferError if ANALYTICS_TRANSFER_KEY is not set -
    this is treated as a hard configuration error, not something to
    degrade gracefully from, the same way a missing MANAGEMENT_API_KEY or
    ANALYTICS_API_TOKEN already is elsewhere in this project: unlike a
    not-yet-applied migration, there's no safe partial behaviour to fall
    back to for "the transfer key isn't configured".
    """
    rows = [_row_dict(c) for c in comments]
    plaintext = serialize_csv(rows)
    ciphertext = _fernet().encrypt(plaintext)
    sha256, sha512 = _sha(ciphertext)
    created_utc = datetime.now(timezone.utc).isoformat()
    transfer_id = str(uuid.uuid4())

    data_path = TRANSFER_ROOT / f"{transfer_id}{DATA_SUFFIX}"
    manifest_path = TRANSFER_ROOT / f"{transfer_id}{MANIFEST_SUFFIX}"

    _exclusive_write_bytes(data_path, ciphertext)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "transfer_id": transfer_id,
        "created_utc": created_utc,
        "operation": "analytics-transfer-export",
        "actor": actor,
        "row_count": len(rows),
        "data_file": data_path.name,
        "encryption": "fernet",
        "sha256_ciphertext": sha256,
        "sha512_ciphertext": sha512,
    }
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    _exclusive_write_bytes(manifest_path, manifest_bytes)
    return manifest
