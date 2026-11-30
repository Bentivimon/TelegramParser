"""Z3-D31-SEARCH ("controlled export to a CSV/JSONL/XLSX catalogue with a
manifest")

Same WORM pattern as raw_storage.py (write-once via O_CREAT|O_EXCL,
chmod 0o444, SHA-256/512 manifest, re-verification) applied to search
*results* instead of RAW ingestion: every export a caller asks for is
written once, under a fresh export_id, to export_catalog/<export_id>/,
alongside a manifest recording the query filters, row count, format,
actor and timestamp - so an export can later be proven to be exactly
what was produced for a given query, not silently edited afterwards.

This intentionally duplicates raw_storage.py's low-level write/hash
helpers rather than importing them - they are small and this keeps the
RAW-ingestion WORM guarantee and the export-catalogue WORM guarantee
independent of each other (a bug in one cannot silently change the
other's behaviour). If raw_storage.py's helpers change, check whether
this module needs the same change, and vice versa.

Serialization (serialize_csv / serialize_jsonl) is pure and unit tested
directly (tests/test_search.py); write_export_artifact/verify_export_manifest
are the same tmp_path-testable pattern as tests/test_worm.py.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook

EXPORT_CATALOG_ROOT = Path(os.getenv("EXPORT_CATALOG_ROOT", "/app/export_catalog"))
SCHEMA_VERSION = 1
MANIFEST_FILENAME = "manifest.json"
SUPPORTED_FORMATS = ("csv", "jsonl", "xlsx")


class ExportCatalogError(Exception):
    """Raised on any attempt to violate the write-once guarantee, an
    unsupported format, or a missing/unreadable manifest/export file."""


def new_export_id() -> str:
    return str(uuid.uuid4())


def _export_dir(export_id: str) -> Path:
    if "/" in export_id or "\\" in export_id or ".." in export_id:
        raise ExportCatalogError(f"invalid export_id: {export_id!r}")
    return EXPORT_CATALOG_ROOT / export_id


def _sha(data: bytes) -> tuple[str, str]:
    return hashlib.sha256(data).hexdigest(), hashlib.sha512(data).hexdigest()


def _exclusive_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError as exc:
        raise ExportCatalogError(
            f"refusing to overwrite existing export artifact at {path}"
        ) from exc
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    finally:
        os.chmod(path, 0o444)


def serialize_csv(rows: list[dict[str, Any]], fieldnames: list[str]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def serialize_jsonl(rows: list[dict[str, Any]]) -> bytes:
    body = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows)
    return (body + ("\n" if rows else "")).encode("utf-8")


def serialize_xlsx(rows: list[dict[str, Any]], fieldnames: list[str]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Export"
    ws.append(fieldnames)
    for row in rows:
        ws.append([row.get(f, "") for f in fieldnames])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_SERIALIZERS = {
    "csv": lambda rows, fieldnames: serialize_csv(rows, fieldnames),
    "jsonl": lambda rows, fieldnames: serialize_jsonl(rows),
    "xlsx": lambda rows, fieldnames: serialize_xlsx(rows, fieldnames),
}

_EXTENSIONS = {"csv": "csv", "jsonl": "jsonl", "xlsx": "xlsx"}


@dataclass
class ExportWriteResult:
    export_id: str
    format: str
    row_count: int
    export_path: str
    manifest_path: str
    sha256: str
    sha512: str
    created_utc: str


def write_export_artifact(
    export_id: str,
    fmt: str,
    rows: list[dict[str, Any]],
    fieldnames: list[str],
    filters: dict[str, Any],
    actor: str = "api-key",
) -> ExportWriteResult:
    if fmt not in SUPPORTED_FORMATS:
        raise ExportCatalogError(f"unsupported export format: {fmt!r}")

    data_bytes = _SERIALIZERS[fmt](rows, fieldnames)
    sha256, sha512 = _sha(data_bytes)
    created_utc = datetime.now(timezone.utc).isoformat()

    export_dir = _export_dir(export_id)
    export_path = export_dir / f"export.{_EXTENSIONS[fmt]}"
    manifest_path = export_dir / MANIFEST_FILENAME

    _exclusive_write_bytes(export_path, data_bytes)

    manifest = {
        "export_id": export_id,
        "schema_version": SCHEMA_VERSION,
        "format": fmt,
        "filters": filters,
        "row_count": len(rows),
        "created_utc": created_utc,
        "operation": "export",
        "actor": actor,
        "export_file": export_path.name,
        "sha256": sha256,
        "sha512": sha512,
    }
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    _exclusive_write_bytes(manifest_path, manifest_bytes)

    return ExportWriteResult(
        export_id=export_id,
        format=fmt,
        row_count=len(rows),
        export_path=str(export_path),
        manifest_path=str(manifest_path),
        sha256=sha256,
        sha512=sha512,
        created_utc=created_utc,
    )


@dataclass
class VerifyResult:
    export_id: str
    ok: bool
    reason: str | None
    expected_sha256: str | None
    actual_sha256: str | None


def verify_export_manifest(export_id: str) -> VerifyResult:
    export_dir = _export_dir(export_id)
    manifest_path = export_dir / MANIFEST_FILENAME

    if not manifest_path.exists():
        return VerifyResult(export_id, False, "manifest missing", None, None)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    export_file = manifest.get("export_file")
    export_path = export_dir / export_file if export_file else None
    if not export_path or not export_path.exists():
        return VerifyResult(export_id, False, "export artifact missing", None, None)

    actual_sha256, actual_sha512 = _sha(export_path.read_bytes())
    expected_sha256 = manifest.get("sha256")
    expected_sha512 = manifest.get("sha512")

    if actual_sha256 != expected_sha256 or actual_sha512 != expected_sha512:
        return VerifyResult(export_id, False, "hash mismatch - possible tampering or corruption",
                             expected_sha256, actual_sha256)
    return VerifyResult(export_id, True, None, expected_sha256, actual_sha256)
