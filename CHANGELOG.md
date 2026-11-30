# Changelog

All notable changes to this project will be documented in this file.
Format loosely follows [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added
- Repository scaffolding for the GitHub-publication checklist (I етап НДР,
  due 2026-12-31): `LICENSE` (Apache-2.0), `CITATION.cff` (draft - see its
  TODOs), `AUTHORS.md`, `CONTRIBUTING.md`, `SECURITY.md`, this file,
  `STAGE_1_RESULTS.md` template, `docs/` write-ups, `requirements_traceability.csv`,
  skipped `tests/` stubs, `.github/workflows/tests.yml`, and placeholder
  `benchmarks/`, `experiments/`, `sandbox/`, `education/` folders.
- `.gitignore` narrowed so `docs/` and the `testkit/` tooling+README are
  tracked, while `testkit/results/` (raw per-run evidence) stays ignored.

### Added
- WORM-style RAW storage + SHA-256/512 provenance manifests
  (`TelegramParser.ServerPy/raw_storage.py`), a `CollectionRuns` table and
  `Comments.CollectionId` (`models.py`, `repositories.py`, `services.py`,
  wired into `telegram_management_service.py`), and a prepared-but-not-run
  migration (`sql/migrations/0001_collection_provenance.sql`). Real
  (non-skipped) tests in `tests/test_worm.py`. See `docs/chain_of_custody.md`
  for exactly what this does and does not cover yet.

### Added
- Tamper-evident `AuditLog` hash chain (`TelegramParser.ServerPy/audit_log.py`,
  `repositories.py`'s `AuditLogRepository`, `models.py`'s `AuditLogEntry`),
  wired into every `/api/telegram/*` route that reads or writes data
  (`app.py`'s `TelegramManagementService.audit()` calls), and a
  prepared-but-not-run migration (`sql/migrations/0002_audit_log.sql`).
  Real (non-skipped) tests in `tests/test_audit.py` covering a valid
  chain, a tampered field, a deleted row and a reordered pair. RBAC/
  per-user actor identity is still not implemented - see
  `docs/security_policy.md`.

### Added
- Heuristic (dependency-free) language identification for
  `Comments.CommentText` (`TelegramParser.ServerPy/language_id.py`:
  uk/ru/en/other/unknown) and text cleanup
  (`text_normalize.py`: Unicode NFC + whitespace/zero-width normalisation),
  wired into `telegram_management_service.py` to populate new
  `Comments.Language` / `Comments.NormalizedText` columns, plus a
  best-effort `Comments.ThreadId` from Telethon's reply-to-top-id. A
  prepared-but-not-run migration
  (`sql/migrations/0003_language_normalization.sql`). Real (non-skipped)
  tests in `tests/test_lid.py` and `tests/test_normalization.py`. Neither
  LID accuracy nor normalisation correctness has been measured against a
  reference corpus yet - see `docs/metadata_registry.md` and
  `STAGE_1_RESULTS.md`.
- Corrected an overclaiming line in `docs/installation.md` /
  `docs/metadata_registry.md`: unlike `CollectionRuns`/RAW-artifact writes
  (which degrade gracefully if their migration is missing), the `Comments`
  INSERT itself fails outright if `CollectionId`/`Language`/
  `NormalizedText`/`ThreadId` columns don't exist yet - migrations 0001
  and 0003 must both be applied before deploying this code, not after.

### Added
- Full-text search over `Comments` (checklist Z3/D3.1 "пошукові індекси"):
  a generated `Comments.SearchVector` tsvector column + GIN index
  (`sql/migrations/0004_search_index.sql`, prepared but not run), metadata
  filters (country/language/sender/channel/date range) combined with
  `websearch_to_tsquery`/`ts_rank`, exposed as `GET
  /api/telegram/comments/search`. Unlike every other migration-dependent
  path added so far, this one degrades gracefully: a missing
  `SearchVector` column falls back to a plain `ILIKE` scan
  (`CommentsRepository.search()`), so comment collection and this
  endpoint both keep working either way.
- Controlled export with a manifest (`GET
  /api/telegram/comments/search/export`, csv/jsonl/xlsx): writes results
  through `export_catalog.py`, the same write-once + SHA-256/512-manifest
  pattern as `raw_storage.py`, under `export_catalog/` (bind-mounted,
  git-ignored). Both new endpoints are audit-logged.
- Real (non-skipped) tests in `tests/test_search.py` (16 tests: query
  sanitizer, export serialization, export WORM write/verify/tamper
  detection). The ranked full-text query itself was validated by hand
  against a real local Postgres 16 (not part of the automated suite,
  which has no live DB) - see `docs/requirements_traceability.csv`.

### Added
- Sandbox/demo material (checklist "ТЗ · Sandbox"): a deterministic
  synthetic-data generator (`sandbox/synthetic_data/generate.py`, fake
  channels/senders/template text only - never real Telegram data), a
  runnable end-to-end demo (`sandbox/demo_pipeline/run_demo.py`) chaining
  WORM write/verify, LID, normalisation and controlled export/verify on
  that fabricated data (actually run during development - every step and
  verification passed), a hands-on tutorial
  (`sandbox/tutorials/README.md`), a methodological guide with a learning
  objective per Stage 1 requirement
  (`education/methodological_guide.md`), one worked exercise
  (`education/laboratory_examples/README.md`), and honest descriptions of
  the pre-existing NLP/graph-analytics services
  (`TelegramParser.ChannelAudience`, `TelegramParser.Detection`) as Stage
  2 groundwork (`experiments/ACIT_2026/README.md`,
  `experiments/ICTERI_2026/README.md` - which service maps to which
  conference paper is unconfirmed, flagged as such). Real tests in
  `tests/test_sandbox.py`.
- Corrected an earlier underclaim: TF-IDF/NMF keyword/topic extraction
  (named under the Z3-LID-NORMALIZATION checklist line) was recorded as
  "not implemented" - it already exists, in
  `TelegramParser.ChannelAudience`, just not wired to the newer
  `Comments.NormalizedText`/`Language` columns or this project's search
  pipeline. Fixed in `docs/requirements_traceability.csv`,
  `docs/metadata_registry.md`, `STAGE_1_RESULTS.md`.

### Added
- Docker/deployment readiness for everything above: `sql/create_tables.sql`
  (fresh-install path) was missing `Comments.SearchVector` and its GIN
  index/the channel index that migration 0004 adds for an existing
  database - fixed and verified against a real local Postgres (fresh
  install now supports full-text search out of the box, same as an
  existing database with all four migrations applied). Added
  `sql/migrations/apply_all.sh` (review-then-run-yourself convenience
  script - applies 0001-0004 in order against the running
  `telegram_parser_db` container; not executed automatically). Created
  the `raw_storage/` and `export_catalog/` host directories
  `docker-compose.yml` already bind-mounts for `management-app` (they
  didn't exist on disk yet). `docs/installation.md` now has one
  consolidated "Applying the prepared migrations" section with the
  concrete bring-up sequence instead of the guidance being scattered
  across each feature's own section.

### Fixed
- All four prepared migrations (`0001_collection_provenance.sql`,
  `0002_audit_log.sql`, `0003_language_normalization.sql`,
  `0004_search_index.sql`) and `sql/create_tables.sql` referenced
  `Comments`/`CollectionRuns`/`AuditLog` and their columns unquoted. The
  live production database's tables were created with quoted,
  case-preserved identifiers (e.g. `"Comments"`, `"ChannelUserName"`) -
  Postgres folds an unquoted reference to lowercase, so every unquoted
  statement against the real database failed with
  `relation "comments" does not exist`. Fixed by quoting every table/column
  reference in all five files; verified by actually applying all four
  migrations to the production database.

### Verified (2026-11-30, against the real production stack)
- Backed up the production database (`pg_dump`), then applied all four
  migrations in order against it (after fixing the quoting bug above) -
  schema confirmed via `\d "Comments"`, row count confirmed unchanged
  (250129) before and after.
- Brought up the full 5-container Docker Compose stack against the
  migrated database; all containers started cleanly.
- `GET /comments/search` and `GET /comments/search/export` returned
  correct, real matches (`mode: indexed`) against the live 250k+-row
  table; an apparent encoding issue turned out to be a PowerShell
  console/`Get-Content` display artifact, not a real bug (confirmed by
  reading the exported file directly).
- A real (small) Telegram collection run end-to-end confirmed the whole
  new pipeline against live data: a `CollectionRuns` row
  (`status=success`), `Comments.CollectionId`/`Language`/`NormalizedText`
  populated on the new rows (`Language` correctly detected as `uk`), a
  WORM `raw_storage/<collection_id>/` artifact with a matching
  independently-recomputed SHA-256 and `0o444` permissions (confirmed
  inside the container), and `AuditLog` rows appended for `collect`,
  `search`, `export_search`, and `stats_query`.
- 59 passed / 5 skipped via real `pytest` (previously only verified
  manually without pytest, due to no network access in the dev sandbox).
- Updated `docs/requirements_traceability.csv`, `docs/chain_of_custody.md`,
  `docs/security_policy.md`, and `STAGE_1_RESULTS.md` to reflect that these
  migrations are now applied and verified against production, rather than
  "not yet applied" - the formal П1-П3 metrics (reference corpora,
  100k-message benchmark, signed ІБ-audit protocol) are still not measured
  and the table in `STAGE_1_RESULTS.md` is left blank, consistent with
  that file's "do not invent numbers" rule.
- Confirmed `CITATION.cff`/`AUTHORS.md` co-author given name: "Пойдич"
  is Владислав Пойдич (affiliation still TODO). Забчук Вадим's
  given name/affiliation/role remain unconfirmed.

### Known not yet implemented
See [`STAGE_1_RESULTS.md`](STAGE_1_RESULTS.md) and [`SECURITY.md`](SECURITY.md)
for the current gap list (RBAC/per-user audit identity, an external anchor
for the audit hash chain, true OS-level WORM immutability, offline-first
split, backup/recovery, message "typing"/content-type classification (TF-IDF/NMF keyword-topic extraction already exists separately in TelegramParser.ChannelAudience - see experiments/ACIT_2026/README.md - just not wired to this new pipeline), the 100k-message search-latency benchmark, reproducible П1-П3/D3.1 test runs).

## Recommended first tag

`v1.0.0-stage1-2026` - once the Stage 1 acceptance criteria in
`STAGE_1_RESULTS.md` have real measured values, per checklist §6.
