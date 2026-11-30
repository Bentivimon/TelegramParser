"""WORM-style RAW artifact storage with SHA-256/512 manifests.

Implements the "З1/WORM" and "З1/П2 Hashing" checklist requirements at the
application level:

- Every collection run writes its raw (pre-dedup, pre-typed) comment rows to
  a brand-new directory named after a fresh collection_id. The file is
  created with O_CREAT|O_EXCL, which makes a second write to the same path
  fail hard instead of silently overwriting it - this is the actual
  overwrite-prevention guarantee (it holds even for a root process, unlike
  a chmod-only scheme, because there is simply no code path here that ever
  opens an existing raw artifact for writing).
- A manifest.json is written alongside it (also O_EXCL) recording the
  SHA-256 and SHA-512 of the raw file plus basic provenance fields (source,
  UTC timestamp, collection_id, operation, actor, schema/app version).
- Both files are chmod'd to 0o444 (read-only) immediately after writing, as
  a secondary deterrent against accidental modification. This does **not**
  stop a root process inside the same container from deliberately chmod'ing
  them back and rewriting - true OS-level immutability would need the raw
  storage volume mounted with a WORM-capable filesystem or the container
  granted CAP_LINUX_IMMUTABLE (`chattr +i`), neither of which is wired up
  yet. That is a deliberate, documented limitation (see docs/security_policy.md
  and docs/chain_of_custody.md), not an oversight.
- verify_manifest()/verify_all() re-hash the raw file and compare against
  the manifest, which is how tampering or silent corruption gets detected
  even though it cannot always be prevented at the OS level yet.

No application code anywhere should ever call os.remove/unlink or re-open
an existing raw artifact path for writing. That invariant - not a
permission bit - is the real WORM guarantee this module provides today.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

RAW_STORAGE_ROOT = Path(os.getenv("RAW_STORAGE_ROOT", "/app/raw_storage"))
SCHEMA_VERSION = 1
RAW_FILENAME = "raw_comments.jsonl"
MANIFEST_FILENAME = "manifest.json"


class RawStorageError(Exception):
    """Raised on any attempt to violate the write-once guarantee, or when
    a manifest/raw file is missing or unreadable where it is expected."""


def new_collection_id() -> str:
    return str(uuid.uuid4())


def _run_dir(collection_id: str) -> Path:
    # reject anything that isn't a plain uuid-shaped segment, so this can
    # never be tricked into writing/reading outside RAW_STORAGE_ROOT
    if "/" in collection_id or "\\" in collection_id or ".." in collection_id:
        raise RawStorageError(f"invalid collection_id: {collection_id!r}")
    return RAW_STORAGE_ROOT / collection_id


def _sha(data: bytes) -> tuple[str, str]:
    return hashlib.sha256(data).hexdigest(), hashlib.sha512(data).hexdigest()


def _exclusive_write_bytes(path: Path, data: bytes) -> None:
    """Create-only write: fails with RawStorageError if path already exists,
    instead of silently overwriting (this is the overwrite-prevention
    guarantee - see module docstring)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError as exc:
        raise RawStorageError(
            f"refusing to overwrite existing RAW artifact at {path}"
        ) from exc
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    finally:
        os.chmod(path, 0o444)  # read-only after the fact (defense in depth)


@dataclass
class RawWriteResult:
    collection_id: str
    row_count: int
    raw_path: str
    manifest_path: str
    sha256: str
    sha512: str
    created_utc: str


def write_raw_artifact(
    collection_id: str,
    channel_username: str,
    country: str,
    posts_requested: int,
    comments_requested: int,
    raw_rows: Iterable[dict[str, Any]],
    actor: str = "management-app",
    app_version: str | None = None,
) -> RawWriteResult:
    """Write every raw reply observed in this collection run (regardless of
    whether it turned out to be a duplicate against Comments) as JSON Lines,
    plus a SHA-256/512 manifest. Each collection_id must be new - this is
    enforced by the O_EXCL create below, not merely assumed."""
    rows = list(raw_rows)
    body = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows)
    body_bytes = (body + ("\n" if rows else "")).encode("utf-8")
    sha256, sha512 = _sha(body_bytes)
    created_utc = datetime.now(timezone.utc).isoformat()

    run_dir = _run_dir(collection_id)
    raw_path = run_dir / RAW_FILENAME
    manifest_path = run_dir / MANIFEST_FILENAME

    _exclusive_write_bytes(raw_path, body_bytes)

    manifest = {
        "collection_id": collection_id,
        "schema_version": SCHEMA_VERSION,
        "source": "telegram",
        "channel": channel_username,
        "country": country,
        "posts_requested": posts_requested,
        "comments_requested": comments_requested,
        "row_count": len(rows),
        "created_utc": created_utc,
        "operation": "ingest",
        "actor": actor,
        "app_version": app_version or os.getenv("APP_VERSION", "unknown"),
        "raw_file": RAW_FILENAME,
        "sha256": sha256,
        "sha512": sha512,
    }
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    _exclusive_write_bytes(manifest_path, manifest_bytes)

    return RawWriteResult(
        collection_id=collection_id,
        row_count=len(rows),
        raw_path=str(raw_path),
        manifest_path=str(manifest_path),
        sha256=sha256,
        sha512=sha512,
        created_utc=created_utc,
    )


@dataclass
class VerifyResult:
    collection_id: str
    ok: bool
    reason: str | None
    expected_sha256: str | None
    actual_sha256: str | None


def verify_manifest(collection_id: str) -> VerifyResult:
    """Re-hash the stored raw file and compare against its manifest. This is
    the detection half of WORM: it catches tampering/corruption that
    occurred after the fact, independent of whether it could have been
    prevented outright."""
    run_dir = _run_dir(collection_id)
    raw_path = run_dir / RAW_FILENAME
    manifest_path = run_dir / MANIFEST_FILENAME

    if not manifest_path.exists():
        return VerifyResult(collection_id, False, "manifest missing", None, None)
    if not raw_path.exists():
        return VerifyResult(collection_id, False, "raw artifact missing", None, None)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual_sha256, actual_sha512 = _sha(raw_path.read_bytes())
    expected_sha256 = manifest.get("sha256")
    expected_sha512 = manifest.get("sha512")

    if actual_sha256 != expected_sha256 or actual_sha512 != expected_sha512:
        return VerifyResult(collection_id, False, "hash mismatch - possible tampering or corruption",
                             expected_sha256, actual_sha256)
    return VerifyResult(collection_id, True, None, expected_sha256, actual_sha256)


def verify_all() -> list[VerifyResult]:
    if not RAW_STORAGE_ROOT.exists():
        return []
    results = []
    for entry in sorted(RAW_STORAGE_ROOT.iterdir()):
        if entry.is_dir():
            results.append(verify_manifest(entry.name))
    return results


if __name__ == "__main__":
    # operational CLI: `python raw_storage.py` re-verifies every stored run
    # and exits non-zero if any manifest fails - this is the "повторна
    # перевірка" the checklist asks for.
    bad = 0
    for r in verify_all():
        status = "OK" if r.ok else f"MISMATCH ({r.reason})"
        print(f"{r.collection_id}: {status}")
        if not r.ok:
            bad += 1
    if bad:
        raise SystemExit(f"{bad} collection run(s) failed verification")
