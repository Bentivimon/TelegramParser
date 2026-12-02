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

### Added
- Z1-BACKUP: continuous WAL archiving (`docker-compose.yml`'s `postgres`
  service: `archive_mode`/`archive_command`, `./backups/wal_archive`
  volume - requires `docker compose up -d --force-recreate postgres` to
  take effect), `backup/full_backup.ps1` (weekly `pg_basebackup` physical
  full backup + `sessions/` copy + retention pruning),
  `backup/daily_check.ps1` (WAL-archiving health check + daily
  `sessions/` copy), and `backup/restore_drill.ps1` (restores the latest
  full backup into a throwaway, isolated container - never touches the
  real database - verifies it is queryable, and times the run). See
  `backup/README.md` for setup/scheduling and the honest scope of what
  this does and does not give you yet (nothing is scheduled unattended,
  no timed restore-drill result has been recorded, point-in-time-to-latest
  recovery past a base backup is not scripted).

### Added
- Z1-SECRETS: `MANAGEMENT_API_KEY`, `ANALYTICS_API_TOKEN`, and
  `POSTGRES_PASSWORD` moved out of source (`TelegramParser.ServerPy/app.py`,
  `TelegramParser.ChannelAudience/app.py`, `TelegramParser.Detection/app.py`)
  and out of `docker-compose.yml`, into environment variables read via
  `os.environ[...]` (fails loudly at startup if unset) and
  `${VAR}`-substituted from a gitignored root `.env`. Added `.env.example`
  (root) and `telegramparser.client/.env.example` as committed placeholder
  templates, and added an `.env` pattern to `.gitignore`. While doing this,
  found that `telegramparser.client/.env` (real admin password) was
  already tracked in git with no `.gitignore` coverage at all - added the
  `.env.example` template for it and the gitignore fix, but removing it
  from git history and rotating the exposed values (both this one and the
  ones moved above) are separate, still-open steps - see
  `docs/security_policy.md`.

### Added
- Z1-AUDIT-ANCHOR: periodic external anchor for the `AuditLog` hash chain
  (`TelegramParser.ServerPy/audit_anchor.py`), checkpointing the current
  chain tip write-once (`O_CREAT|O_EXCL`, same technique as
  `raw_storage.py`) to a new `./audit_anchor` volume, with the
  checkpoints themselves hash-chained too. `write_anchor_checkpoint.py`
  takes a new checkpoint; `verify_anchor_chain.py` cross-checks every
  checkpoint against the live `AuditLog` table (the actual
  tamper-detection step). `tests/test_audit_anchor.py` added for the
  pure hash-chain math. Still local/host-only and not yet scheduled -
  see `docs/security_policy.md`'s "Audit logging" section.

### Added
- Z1-RBAC: role-based access and per-actor audit identity for
  management-app (`TelegramParser.ServerPy/rbac.py`). Four roles
  (admin/collector/analyst/auditor, matching the Roles table in
  docs/security_policy.md) over an optional `MANAGEMENT_API_KEYS` JSON
  registry mapping each API key to a named actor + role; every
  `/api/telegram/*` route now requires a specific permission via
  `rbac.require_permission(...)`, and the real actor name flows into
  `AuditLog.Actor` (replacing the old constant `"api-key"`). When
  `MANAGEMENT_API_KEYS` is unset, the single `MANAGEMENT_API_KEY` is
  still treated as actor `"api-key"` / role `"admin"` - today's exact
  behaviour, unchanged, until named keys are configured. Added
  `tests/test_rbac.py` for the registry-parsing and permission logic.
  Scope: `management-app` only - the two analytics services are
  unaffected.

### Added
- D31-INTEGRATION: `tests/test_end_to_end.py` automates the full
  pipeline (synthetic ingest -> RAW/WORM -> hash/provenance -> normalise
  -> index -> query -> controlled export) against a live Postgres,
  skipping itself with a clear reason if none is reachable. Read-only
  verifies the live `AuditLog` chain rather than appending to it
  (append-only - a test writing to it every run would permanently grow
  the real audit trail). Cleans up its own `Comments`/`CollectionRuns`
  rows afterwards. Does not drive a real Telegram collection - inserts
  already-fetched (fabricated) rows instead, same scope as
  `tests/test_collection.py`'s skip-stub. Not yet actually run against
  the live stack - deferred to the next joint testing pass.

### Added
- Z2-P2-METADATA: required-field registry validation
  (`TelegramParser.ServerPy/metadata_validation.py`) against
  docs/metadata_registry.md's field dictionary, run at collection time
  and written as a `metadata_validation.json` summary into each
  collection's `raw_storage/<id>/` directory (total/valid/invalid
  counts; separate unknown-sender and non-text counters, per the
  checklist's wording). Observational only - never drops or blocks a
  row. Added `tests/test_metadata.py` (real test, replacing the
  skip-stub) for the pure validation logic.
- Z1-CHAIN-OF-CUSTODY (RAW -> ANALYTICS): `analytics_provenance.py`
  (duplicated into both TelegramParser.ChannelAudience and
  TelegramParser.Detection) writes a `provenance.json` into each
  analytics run's output folder, write-once, recording the distinct
  `CollectionId`s and row count/date range of the `Comments` snapshot
  that run analyzed plus a SHA-256 of every output file it produced -
  the missing link between RAW/CollectionRuns and an analytics run's
  output. `ChannelAudience`'s `load_data_from_pg()` now also selects
  `CollectionId` (previously omitted).
- Z1-AUDIT-ACCESS (analytics rule log, kept separate from
  management-app's `AuditLog`): both analytics services now log every
  `/analyze`, `/results`, and `/results/{filename}` call to a local
  append-only `analytics_audit.jsonl` (not hash-chained - see
  `analytics_provenance.py`'s module docstring for why that is a
  deliberate, documented scope choice, not an oversight).
- Fixed: `check_token()` in both `TelegramParser.ChannelAudience/app.py`
  and `TelegramParser.Detection/app.py` existed but was never actually
  applied to any route (flagged in `SECURITY.md`'s known-gaps list) -
  now a real FastAPI dependency on all three routes in each service.
  Also fixed: `allow_origins=["*"]` + `allow_credentials=True` (invalid
  per the CORS spec, and unnecessarily permissive for a server-to-server
  API) - now `ANALYTICS_CORS_ORIGINS` (empty by default).
- Z1-SECRETS: found a second hardcoded `ANALYTICS_API_TOKEN` value, in
  `TelegramParser.ServerPy/telegram_management_service.py`'s
  `run_data_analysis_async()` - missed by the original app.py-only
  sweep. Now reads `os.environ["ANALYTICS_API_TOKEN"]`; added that
  env var to `management-app`'s `docker-compose.yml` environment (it
  did not have it before).

### Added
- Z3 (TF-IDF/NMF "keywords/topics" half of the combined
  "LID/normalisation/thread_id/TF-IDF+NMF" checklist line - thread_id
  was already wired into the live pipeline, confirmed by reading
  `TelegramManagementService._thread_id_for()`, no change needed there):
  `TelegramParser.ChannelAudience/analytics_topics.py`'s
  `write_topic_assignments()` now persists that service's existing
  TF-IDF+NMF topic model (`topic_model_nmf_better()`) onto
  `Comments.TopicId` after every `/analyze` run - one new `Topics` row
  per (run, channel in the snapshot, topic index), each comment pointed
  at the row matching its own channel and assigned topic index. Added
  `sql/migrations/0005_topics.sql` (new `Topics` table,
  `Comments.TopicId` FK - prepared, NOT run) and the matching `Topic`
  model / `Comment.TopicId` column in `models.py`, also folded into
  `sql/create_tables.sql` for a from-scratch install.
  `analytics_provenance.write_provenance_manifest()` now accepts an
  optional `run_id` so a run's `provenance.json` and its `Topics` rows
  share one `AnalysisRunId`. Degrades gracefully (logs a warning,
  no-op) if migration 0005 is not applied. Added
  `tests/test_analytics_topics.py` for the two pre-DB-access guard
  clauses; the real write path needs a live database and is deferred to
  the next joint testing pass.

### Added
- Z1-OFFLINE-FIRST (DMZ collection tier separated from an isolated
  analytics tier, secured transfer, encryption, separate key
  management, test: analytics with no network): `docker-compose.yml`
  now splits `collection_net` (`postgres`, `management-app`) from
  `analytics_net` (`channel-audience-app`, `detection-app`, plus
  `management-app` and `client-app`, which need both) - the two
  analytics services have no network route to `postgres` by default any
  more. `TelegramParser.ServerPy/analytics_transfer.py` (new) queries
  `Comments` from `management-app` and writes a write-once,
  `cryptography`/Fernet-encrypted snapshot into a bind-mounted
  `./analytics_transfer` directory instead; the matching read/decrypt
  side is duplicated into `TelegramParser.ChannelAudience` and
  `TelegramParser.Detection` (same convention as
  `analytics_provenance.py`). Both analytics services' existing
  `/analyze?input_path=` parameter now accepts this transfer file
  (`ChannelAudience`'s `load_data()` is new; `Detection`'s existing
  `read_csv_robust()` now transparently decrypts a `.csv.enc` path).
  `run_data_analysis_async()` builds one snapshot per trigger and hands
  the same `input_path` to both services, requiring a new
  `ANALYTICS_TRANSFER_KEY` secret (deliberately separate from every
  other credential in this project - see `.env.example`); this is
  treated as a hard requirement, not something to degrade gracefully
  from, since silently falling back to direct DB access would just fail
  anyway under the new network topology. `analytics_provenance.
  write_provenance_manifest()` gained an optional `source_mode` field
  ("transfer"/"csv"/"postgres") recording which path was actually used.
  Added `tests/test_analytics_transfer.py` (encrypt/decrypt round trip,
  write-once enforcement, wrong-key/missing-key failure modes - all
  DB-free). See `docs/security_policy.md`'s "Offline-first / DMZ
  separation" section for exactly what this does and does not satisfy
  (notably: `client-app` still proxies directly to both analytics
  services for the UI, and this is a single-host bind-mount transfer,
  not validated for a genuinely separate multi-host deployment) and
  `docs/installation.md` for the required upgrade step.

### Added
- Repository published publicly on GitHub (`Bentivimon/TelegramParser`),
  per the project ТЗ's open-science requirement that source code be
  released under Apache-2.0 (`LICENSE` was already in place). Before
  publishing: ran `gitleaks` over the full history, found the old
  hardcoded `API_TOKEN`/`API_KEY` values (`TelegramParser.*/app.py`,
  `telegram_management_service.py`, `telegramparser.client/.env` and
  `.../Analytics.jsx`, plus the ancestor .NET `appsettings.json`) still
  present as far back as the original .NET-to-Python migration commit -
  confirmed both values are dead/unused (the live stack has run on
  separately-generated `.env` secrets since the Z1-SECRETS hardening
  work above), then used `git filter-repo --replace-text` to scrub both
  values from every commit/branch (not just delete the one `.env` path,
  since the same values were hardcoded in several *currently-tracked*
  files too) and `--path telegramparser.client/.env --invert-paths` to
  drop that file from history entirely, force-pushed the rewritten
  history, and re-ran `gitleaks` to confirm only known-fake test
  fixtures (`docs/manual_test_plan.md`'s example RBAC keys) remained.
  The repo was briefly public before this cleanup was verified (caught
  and reverted to private same-day) - treat the two scrubbed values as
  permanently compromised regardless (not re-added anywhere; they were
  already unused).
- Confirmed GitHub handles for the two co-authors named in
  `AUTHORS.md`/`CITATION.cff`: Забчук Вадим ([@Flikmrx](https://github.com/Flikmrx))
  and Пойдич Владислав ([@Apobbot](https://github.com/Apobbot)) - added
  to `AUTHORS.md`, `CITATION.cff` (as `alias`/`website`), and
  `README.md`'s Authors section. Role/affiliation for both still TODO.

### Known not yet implemented
See [`STAGE_1_RESULTS.md`](STAGE_1_RESULTS.md) and [`SECURITY.md`](SECURITY.md)
for the current gap list (RBAC for the two analytics services, scheduling
and off-host copying of the audit-anchor checkpoints, true OS-level WORM
immutability, a genuinely multi-host/air-gapped offline-first deployment
(today's split is single-host, see docs/security_policy.md),
ANALYTICS_TRANSFER_KEY rotation/distribution, message "typing"/content-type classification, the 100k-message search-latency benchmark, reproducible П1-П3/D3.1 test runs).

## Recommended first tag

`v1.0.0-stage1-2026` - once the Stage 1 acceptance criteria in
`STAGE_1_RESULTS.md` have real measured values, per checklist §6.
