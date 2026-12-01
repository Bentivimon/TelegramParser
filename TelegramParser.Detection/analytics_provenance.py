"""Z1-CHAIN-OF-CUSTODY (RAW -> ANALYTICS link) / Z1-AUDIT-ACCESS (analytics
rule log, kept separate from management-app's AuditLog per the checklist's
"Analytics rule logs kept separately").

Until now, an analytics run (POST /analyze) queried the entire live
`Comments` table and wrote CSV/PNG output files with no record of *which*
collected data produced them and no access/operation log of its own -
the chain-of-custody chain documented in docs/chain_of_custody.md ran
RAW -> CollectionRuns -> Comments (CURATED) and stopped there. This
module closes the missing RAW -> ANALYTICS half:

- write_provenance_manifest(): after a run finishes, records which
  CollectionIds (if any - NULL for rows collected before
  sql/migrations/0001_collection_provenance.sql existed, same caveat as
  everywhere else this column is used) contributed to the `Comments`
  snapshot this run analyzed, the row count and date range, and a
  SHA-256 of every output file the run produced - written once
  (O_CREAT|O_EXCL, same WORM-style technique as
  TelegramParser.ServerPy/raw_storage.py and export_catalog.py) into the
  run's own output folder as provenance.json.
- log_access(): appends one line to a local, append-only
  analytics_audit.jsonl (separate file from management-app's
  hash-chained AuditLog - intentionally simpler, since this is a
  same-service access/operation log, not the tamper-evidence-critical
  chain management-app's is) for every /analyze, /results, and
  /results/{filename} call.

What this does NOT give: a hash chain over analytics_audit.jsonl itself
(unlike audit_log.py's AuditLog) - tampering with this file is not
cryptographically detectable the way AuditLog is. That asymmetry is
deliberate: this is an operational access log for an analytics pipeline,
not the system-of-record audit trail the checklist's "захист цілісності
журналу" language is really about (that's management-app's AuditLog).
If this log needs the same guarantee later, audit_log.py's design can be
reused directly - see docs/security_policy.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
PROVENANCE_FILENAME = "provenance.json"
AUDIT_LOG_PATH = Path(os.getenv("ANALYTICS_AUDIT_LOG", "./audit/analytics_audit.jsonl"))


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def collection_ids_from_df(df, column: str = "CollectionId") -> list[str]:
    """Distinct, non-null CollectionIds present in the queried snapshot -
    the actual RAW -> ANALYTICS link. Tolerant of the column being
    absent (older query paths, or a CSV input without it) - returns []
    rather than raising, since provenance being incomplete is better
    recorded than this crashing the whole analysis run."""
    if column not in getattr(df, "columns", []):
        return []
    values = df[column].dropna().astype(str).unique().tolist()
    return sorted(values)


def write_provenance_manifest(out_dir: str, df, actor: str, operation: str = "analyze",
                               run_id: str | None = None,
                               source_mode: str | None = None) -> dict:
    """Call once, after every output file for this run has already been
    written to out_dir. Returns the manifest dict (also written to
    out_dir/provenance.json).

    run_id: pass the same id used elsewhere for this run (e.g.
    ChannelAudience's analytics_topics.write_topic_assignments()
    AnalysisRunId) so provenance.json and any "Topics" rows this run
    wrote can be cross-referenced by one id. Defaults to a fresh
    uuid4() when the caller has no run-scoped id of its own to share.

    source_mode: Z1-OFFLINE-DMZ - "transfer" (decrypted
    analytics_transfer.py file, no DB access), "csv" (a plain local CSV),
    or "postgres" (queried the live database directly - the only option
    before the DMZ network split existed) - whichever load_data()/
    load_data_from_pg() actually used for this run. None for callers that
    don't report it (kept optional so this doesn't force every existing
    caller to change)."""
    if run_id is None:
        run_id = str(uuid.uuid4())
    out_path = Path(out_dir)
    collection_ids = collection_ids_from_df(df)

    date_range = {"min": None, "max": None}
    if "CommentDate" in getattr(df, "columns", []) and len(df) > 0:
        try:
            date_range = {
                "min": str(df["CommentDate"].min()),
                "max": str(df["CommentDate"].max()),
            }
        except Exception:
            pass  # best-effort - a malformed CommentDate column should not block provenance

    output_files = []
    for name in sorted(os.listdir(out_path)):
        file_path = out_path / name
        if file_path.is_file() and name != PROVENANCE_FILENAME:
            output_files.append({"name": name, "sha256": _sha256_file(file_path)})

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "created_utc": _utcnow_iso(),
        "operation": operation,
        "actor": actor,
        "source": {
            "table": "Comments",
            "row_count": int(len(df)) if df is not None else 0,
            "collection_ids": collection_ids,
            "date_range": date_range,
            "mode": source_mode,
        },
        "output_files": output_files,
    }

    manifest_path = out_path / PROVENANCE_FILENAME
    data = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    try:
        fd = os.open(str(manifest_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(manifest_path, 0o444)
    except FileExistsError:
        pass  # a run folder is already unique per timestamp - this should not happen

    return manifest


def log_access(operation: str, resource: str | None, status: str, detail: str | None = None) -> None:
    """Appends one JSON line to AUDIT_LOG_PATH. Best-effort: a logging
    failure (e.g. read-only filesystem) must never take down the actual
    analytics request."""
    try:
        AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "occurred_at_utc": _utcnow_iso(),
            "operation": operation,
            "resource": resource,
            "status": status,
            "detail": detail,
        }
        with open(AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass
