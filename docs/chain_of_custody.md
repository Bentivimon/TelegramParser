# Chain of custody / provenance

**Status: implemented and applied.** `sql/migrations/0001_collection_provenance.sql`
was applied to the production database and verified end-to-end against a real
collection run on 2026-11-30 (new `CollectionRuns` row, `Comments.CollectionId`
populated on the new rows, RAW artifact written and hash-verified - see
`STAGE_1_RESULTS.md`'s "WORM / hashing / provenance implementation" section).
Code: `TelegramParser.ServerPy/raw_storage.py` + the `CollectionRuns` table +
`Comments.CollectionId` (see `docs/metadata_registry.md`).

## What now exists

Each collection attempt gets a fresh `collection_id` (UUID), recorded in
`CollectionRuns` with: channel, country, requested posts/comments, start/finish
time (UTC), status (`running`/`success`/`error`), and - on success - the row
count, SHA-256 and SHA-512 of the RAW artifact. Every newly-inserted `Comments`
row records which `collection_id` first ingested it. The RAW artifact itself
(every reply observed this run, before dedup) is written to
`raw_storage/<collection_id>/raw_comments.jsonl` with a `manifest.json`
alongside recording source, UTC timestamp, operation (`ingest`), actor, and
the two hashes - see `raw_storage.py`'s module docstring for exactly what is
and isn't enforced (overwrite-prevention is a hard guarantee; deletion and
true OS-level immutability are not yet).

This satisfies most of the RAW → CURATED link (a `Comments` row's
`CollectionId` points at the `CollectionRuns`/raw-artifact it came from).
It does **not** yet give RAW → ANALYTICS traceability (nothing records which
`CollectionRuns`/rows a given `/analyze` run actually used).

## Still missing

- **version** of the collector/schema at insert time - not recorded (would
  need `APP_VERSION` wired into the Docker build; see `raw_storage.py`).
- **operation** is always `"ingest"` today - there is no tracked "export" or
  "correction" operation yet (exports via `/comments/export_excel` are not
  logged anywhere).
- **actor/role** is a constant (`"management-app"`) - there is no per-user/
  per-API-key identity to attribute a run to (ties into the RBAC gap in
  `docs/security_policy.md`). The separate `AuditLog` hash chain (see
  `docs/security_policy.md`'s "Audit logging" section) has the exact same
  limitation today: its actor is the constant `"api-key"`.
- RAW → ANALYTICS linkage (see above).
- Pre-migration rows (~249k+ as of 2026-09-22) have `CollectionId = NULL` by
  design - they predate provenance tracking and are not backfilled or guessed.

## Before this becomes a certified capability

The migration has been applied against a backed-up database, and a real
collection run on 2026-11-30 confirmed the whole path end-to-end against the
live `raw_storage/` volume (RAW write, hash re-verification,
`CollectionRuns`/`Comments.CollectionId` population - see
`STAGE_1_RESULTS.md`). Unit tests (`tests/test_worm.py`) still only cover a
temp directory, not this real volume specifically, and the formal
negative/tamper-test methodology has not been re-run against it. Do not copy
the targets in `STAGE_1_RESULTS.md`'s table from this description - that
table still needs the formal П1-П3 methodology (reference corpora, confusion
matrices, 100k-message benchmark, etc.), which is separate from "does the
implementation work".
