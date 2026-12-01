"""Z2-P2-METADATA / P2-REQUIRED-FIELDS

Required-field registry validation against the field dictionary in
docs/metadata_registry.md's `Comments` table - "full required-field
registry validation; unknown senders, gaps and non-text comments tracked
separately" (checklist Z2/П2).

Pure, DB-free (see tests/test_metadata.py) - this module only validates
plain dicts shaped like the `raw_rows` already built by
telegram_management_service.py's `_collect_comment_entities()` (the same
per-reply dicts raw_storage.write_raw_artifact() receives), so it can run
against both a real collection run and synthetic/sandbox data with no
changes.

Per docs/metadata_registry.md's "Proposed required" column:
- REQUIRED_FIELDS must be present and non-null/non-empty-string:
  ChannelUserName, PostId, CommentId, CommentDate, SenderId, Country.
- CommentText is required to be *present* as a field, but an empty
  string is allowed (media-only comment - sticker/photo/voice/etc. with
  no caption) - that is tracked separately as "non-text", not counted as
  an invalid record.
- SenderId == UNKNOWN_SENDER_SENTINEL (-1, the same sentinel
  telegram_management_service.py already writes when Telethon exposes no
  sender) is tracked separately as "unknown sender", also not counted as
  an invalid record by itself - a resolved-but-missing sender is an
  expected, bounded condition this project already has a convention for,
  not a data-quality failure.
- Language/NormalizedText/ThreadId/SearchVector are "proposed: no" in the
  registry (informational/derived) and are not checked here.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_FIELDS = ("ChannelUserName", "PostId", "CommentId", "CommentDate", "SenderId", "Country")
UNKNOWN_SENDER_SENTINEL = -1
SCHEMA_VERSION = 1
MANIFEST_FILENAME = "metadata_validation.json"


def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


@dataclass
class RowValidation:
    row_key: str  # e.g. "PostId=12/CommentId=34" - for pointing at a specific bad row
    ok: bool
    missing_fields: list[str] = field(default_factory=list)
    is_unknown_sender: bool = False
    is_non_text: bool = False


def _row_key(row: dict) -> str:
    return f"PostId={row.get('PostId')!r}/CommentId={row.get('CommentId')!r}"


def validate_row(row: dict) -> RowValidation:
    missing = [f for f in REQUIRED_FIELDS if _is_missing(row.get(f))]
    # CommentText must be present as a key, but an empty value is not a
    # validation failure (see module docstring) - only its absence is.
    if "CommentText" not in row:
        missing.append("CommentText")

    is_unknown_sender = row.get("SenderId") == UNKNOWN_SENDER_SENTINEL
    comment_text = row.get("CommentText")
    is_non_text = isinstance(comment_text, str) and comment_text.strip() == ""

    return RowValidation(
        row_key=_row_key(row),
        ok=(len(missing) == 0),
        missing_fields=missing,
        is_unknown_sender=is_unknown_sender,
        is_non_text=is_non_text,
    )


@dataclass
class ValidationSummary:
    total: int
    valid_count: int
    invalid_count: int
    unknown_sender_count: int
    non_text_count: int
    violations: list[dict]  # [{row_key, missing_fields}] for invalid rows only

    @property
    def valid_fraction(self) -> float:
        return (self.valid_count / self.total) if self.total else 1.0

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "valid_count": self.valid_count,
            "invalid_count": self.invalid_count,
            "valid_fraction": self.valid_fraction,
            "unknown_sender_count": self.unknown_sender_count,
            "non_text_count": self.non_text_count,
            "violations": self.violations,
        }


def validate_rows(rows: list[dict]) -> ValidationSummary:
    valid_count = 0
    unknown_sender_count = 0
    non_text_count = 0
    violations = []

    for row in rows:
        result = validate_row(row)
        if result.ok:
            valid_count += 1
        else:
            violations.append({"row_key": result.row_key, "missing_fields": result.missing_fields})
        if result.is_unknown_sender:
            unknown_sender_count += 1
        if result.is_non_text:
            non_text_count += 1

    total = len(rows)
    return ValidationSummary(
        total=total,
        valid_count=valid_count,
        invalid_count=total - valid_count,
        unknown_sender_count=unknown_sender_count,
        non_text_count=non_text_count,
        violations=violations,
    )


def write_validation_manifest(out_dir: Path | str, summary: ValidationSummary, actor: str) -> Path:
    """Writes the summary as metadata_validation.json into out_dir
    (the caller - telegram_management_service.py - passes the same
    per-collection raw_storage directory raw_storage.write_raw_artifact()
    just wrote to, so this manifest sits right next to manifest.json and
    raw_comments.jsonl for that collection run). Write-once
    (O_CREAT|O_EXCL + chmod 0o444), same technique as raw_storage.py /
    export_catalog.py / analytics_provenance.py."""
    from datetime import datetime, timezone

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    manifest_path = out_path / MANIFEST_FILENAME

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        **summary.to_dict(),
    }
    data = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    try:
        fd = os.open(str(manifest_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(manifest_path, 0o444)
    except FileExistsError:
        pass  # a collection_id's directory is unique per run - should not happen
    return manifest_path
