# Stage 1 results (І етап НДР)

Template from checklist §5. **Do not fill "Фактичний результат" with
invented or estimated numbers** - only values from an actual, reproducible
test run, with the test/artifact referenced. Leave a row blank until that
test genuinely exists and has been run.

| Завдання / індикатор | Ціль | Фактичний результат | Тест / артефакт |
|---|---|---|---|
| З1 / П1. Трасування | 100% | | |
| З1 / П1. Реєстр і політики | Затверджені | | |
| З1 / П1. Аудит ІБ | 0 критичних | | |
| З2 / П2. Повні пости | ≥95% | | |
| З2 / П2. Поля | ≥99% | | |
| З2 / П2. Цілісність | 100% | | |
| З3 / П3. LID | ≥95% | | |
| З3 / П3. Нормалізація | ≥98% | | |
| З3 / П3. Пошук | p95 ≤2 с | | |
| D3.1. Інтегрований прототип | Збір + WORM + індекси | | |

## Related preliminary measurements (2026-09-22 testkit run) - not yet
## certifying values for the table above

These come from `testkit/run_tests.py` runs against channel `gruntmedia`
(see the per-date `testkit/results/<date>/summary.md`, kept locally /
shared separately - not in this public repo). They are **adjacent to**, not
equal to, the formal П2/П3 methodology above:

- Required-field completeness measured: 5 key fields 100% filled
  (9899 records); `CommentText` 98.60% non-empty (139 empty-string rows,
  likely media-only comments) - but there is no approved metadata registry
  yet defining which fields are formally "обов'язкові", so this cannot be
  mapped onto "З2/П2. Поля ≥99%" as an official value.
- Zero duplicate (ChannelUserName, PostId, CommentId) groups across every
  collection run observed so far (dedup is enforced at the application
  layer only, not a DB constraint).
- External SHA-256 of two successive Excel exports of the same query
  matched byte-for-byte on re-hash, and differed between fresh exports only
  in `docProps/core.xml` (export timestamp) - i.e. consistent hashing of
  identical data. This is *not* the same as the internal RAW-hash /
  manifest / tamper-detection control required for "З1/П2. Цілісність" or
  "З1/П1. Аудит ІБ" (neither exists yet - see `SECURITY.md`).
- "З2/П2. Повні пости ≥95%" has not been measured at all yet: the existing
  completeness check measures field-fullness, not the fraction of posts
  collected with their *entire* available comment set against a fixed
  reference snapshot.

None of the above should be copied into the table until re-derived under
the actual П1-П3 methodology (reference corpora, confusion matrices,
negative tamper tests, 100k-message search benchmark, etc.).

## WORM / hashing / provenance implementation (not yet certifying any value above)

`raw_storage.py` + `CollectionRuns` + `Comments.CollectionId` now exist in
code (see `docs/chain_of_custody.md`) with passing unit tests
(`tests/test_worm.py`) against a temp directory - overwrite-prevention,
read-only permissions, and tamper detection via hash re-verification are
all exercised there. The migration
(`sql/migrations/0001_collection_provenance.sql`) was applied to the
production database on 2026-11-30, and a real collection run that same day
confirmed the whole path end-to-end against the live `raw_storage/` volume:
a new `CollectionRuns` row (`status=success`, `RawRowCount=29`), a
`Comments.CollectionId` populated on the new rows, a `raw_comments.jsonl` +
`manifest.json` written under `raw_storage/<collection_id>/`, file
permissions confirmed `0o444` inside the container, and the manifest's
SHA-256 independently re-verified against the file on disk (matched). This
is still **not** the same as a certified "З1/П2. Цілісність 100%" or "П1.
Аудит ІБ 0 критичних" result: that needs the formal negative/tamper-test
methodology and a signed audit protocol, neither of which has been run yet
(this was one successful real run, not a statistical claim). True OS-level
immutability (vs. the current application-level overwrite-prevention) is
still an open item - see `raw_storage.py`'s module docstring.

## LID / normalisation implementation (not yet certifying "З3/П3. LID" or "Нормалізація")

`language_id.py` (heuristic uk/ru/en/other/unknown detection) and
`text_normalize.py` (Unicode NFC + whitespace/zero-width cleanup) now
exist in code, wired into comment ingestion to populate new
`Comments.Language`/`NormalizedText` columns (plus a best-effort
`ThreadId`), with passing unit tests (`tests/test_lid.py`,
`tests/test_normalization.py`) on hand-picked clear-cut examples. This is
**not** the same as a certified "П3. LID >=95%" or "Нормалізація >=98%"
result: no reference labelled corpus or reference input/expected-output
pair set exists yet to measure against (that is a separate, not-yet-run
activity - see `docs/requirements.md`'s acceptance-test table). The
migration (`sql/migrations/0003_language_normalization.sql`) was applied to
the production database on 2026-11-30 and verified against real
newly-collected comments that same day (see the WORM section above - same
collection run: `Language` correctly detected as `uk`, `NormalizedText`
populated). The language detector remains a rule-based
heuristic, not a trained/certified classifier (see `language_id.py`'s
module docstring for exactly what it can and cannot distinguish). Message
"typing" (media content-type) is not implemented. TF-IDF/NMF keyword/
topic extraction - also named under this same checklist line - already
exists, but in `TelegramParser.ChannelAudience` (see
`experiments/ACIT_2026/README.md`), predating this pass and not wired to
`Comments.NormalizedText`/`Language`.

## Search implementation (not yet certifying "З3/П3. Пошук" or "D3.1")

A generated `Comments.SearchVector` tsvector column + GIN index
(`sql/migrations/0004_search_index.sql`), metadata filters, and a
`websearch_to_tsquery`/`ts_rank`-based search (`CommentsRepository.search()`,
`GET /comments/search`) now exist in code, with a graceful ILIKE fallback
if the migration is missing - validated by hand against a real local
Postgres 16 (matching queries returned the expected rows for uk/ru/en
sample text; the missing-column fallback path was triggered and confirmed
to roll back cleanly), and the migration
(`sql/migrations/0004_search_index.sql`) was applied to the production
database on 2026-11-30: that day's full-stack test confirmed
`GET /comments/search` returning `mode: indexed` results against the real
250k+-row production table, and `GET /comments/search/export` producing a
correctly-hashed CSV export. Controlled export with a manifest
(`export_catalog.py`, `GET /comments/search/export`) has passing unit
tests (`tests/test_search.py`). This is **not** the same as a certified
"П3. Пошук p95 <=2s at N<=100k messages" result: no 100k-message corpus
or benchmark run exists yet (the 2026-11-30 verification above confirmed
correctness, not latency under load), and TF-IDF/NMF keyword/topic
extraction (also named under
this checklist line) is not implemented *in this new search pipeline* -
it does already exist in `TelegramParser.ChannelAudience`, see
`experiments/ACIT_2026/README.md`.

## Sandbox / demo implementation (ТЗ "Sandbox" - descriptive, not a П1-П3 metric)

`sandbox/demo_pipeline/run_demo.py` runs end-to-end (RAW write/verify,
LID, normalisation, controlled export/write/verify) against fabricated
data from `sandbox/synthetic_data/generate.py` - actually run during
development with 30 and 10 synthetic rows; every step completed and every
verification reported `OK`. This checklist item is descriptive
("demo runnable", "training scenario", "methodological materials") rather
than a numeric П1-П3 target, so there is no percentage to under/overstate
here - what is claimed is exactly what was run (see
`sandbox/demo_pipeline/README.md`). The pre-existing
`TelegramParser.ChannelAudience`/`TelegramParser.Detection` NLP/graph
analytics are documented as Stage 2 groundwork
(`experiments/ACIT_2026/README.md`, `experiments/ICTERI_2026/README.md`),
with the specific ACIT/ICTERI paper-to-service mapping left as an
explicit open item rather than guessed at.

## Backup / recovery implementation (not yet certifying "З1/П1. Аудит ІБ" or an RTO/RPO value)

`backup/full_backup.ps1` (weekly physical base backup via `pg_basebackup`
+ `sessions/` copy + retention pruning), `backup/daily_check.ps1` (WAL-
archiving health check + daily `sessions/` copy), and
`backup/restore_drill.ps1` (restores the latest base backup into a
throwaway container and verifies it is queryable, timing the run) now
exist, with continuous WAL archiving configured in `docker-compose.yml`'s
`postgres` service - see `docs/backup_recovery.md` and
`backup/README.md`. This is **not** the same as a certified RPO/RTO
result: nothing is scheduled to run unattended yet (that needs a manual
Task Scheduler registration step), and `restore_drill.ps1` has not yet
been run for an actual timed measurement - do not fill an RTO value into
the table above until it has, with the real elapsed time from that run.
Point-in-time-to-latest recovery (base backup + replaying the
separately-archived WAL past it, rather than just restoring the base
backup on its own) is also not yet scripted.

## Audit log implementation (not yet certifying "З1/П1. Аудит ІБ")

A tamper-evident `AuditLog` hash chain (`audit_log.py`, `repositories.py`'s
`AuditLogRepository`) now exists in code, wired into every
`/api/telegram/*` route that reads or writes data, with passing unit tests
(`tests/test_audit.py`) covering a valid chain, a tampered field, a deleted
row and a reordered pair - see `docs/security_policy.md`'s "Audit logging"
section. This is **not** the same as a certified "0 критичних" ІБ-audit
result: the migration (`sql/migrations/0002_audit_log.sql`) was applied to
the production database on 2026-11-30, and that day's full-stack test
confirmed `stats_query`, `search`, `export_search`, and `collect` operations
were all appended to the live `AuditLog` table correctly. There is still no
signed audit protocol or finding count.

As of 2026-11-30, per-actor identity also exists (Z1-RBAC, see the
dedicated section below) - `AuditLog.Actor` is now the real actor name
for any caller using a `MANAGEMENT_API_KEYS`-configured key, rather than
unconditionally the constant `"api-key"`.

As of 2026-11-30 the chain also has a periodic external anchor on top of
it (Z1-AUDIT-ANCHOR): `audit_anchor.py` builds and write-once-writes a
checkpoint of the current chain tip (latest `AuditLog.Id`+`Hash`+row
count) to a separate volume, chaining the checkpoints themselves the same
way `AuditLog` chains its own rows; `write_anchor_checkpoint.py` takes a
new checkpoint and `verify_anchor_chain.py` cross-checks every checkpoint
against the live table - the actual tamper check, since it is what would
catch a privileged attacker recomputing the whole `AuditLog` table
self-consistently after a checkpoint was already taken.
`tests/test_audit_anchor.py` covers the pure hash-chain math (valid
chain, tampered/deleted checkpoint, rewritten/deleted anchored row) the
same way `tests/test_audit.py` does for `AuditLog` - not yet run against
a live container, deferred to the next joint testing pass along with
everything else in this update. This is still a **local, periodic**
anchor: nothing is scheduled to take checkpoints unattended yet, and the
checkpoint files have not been copied off the primary host, so a
privileged attacker with root on that host could still defeat it by also
deleting/rewriting the checkpoint files themselves - see
`docs/security_policy.md`'s "Audit logging" section.

## RBAC implementation (not a П1-П3 metric - descriptive; management-app only)

`TelegramParser.ServerPy/rbac.py` implements the four roles from
docs/security_policy.md's Roles table (admin, collector, analyst,
auditor) over an optional `MANAGEMENT_API_KEYS` JSON registry (see
`.env.example`): each API key maps to a named actor and a role, and
every `/api/telegram/*` route now requires a specific permission
(`stats_query`, `export_excel`, `search`, `export_search`, `collect`,
`qr_manage`) via `rbac.require_permission(...)` instead of the old
single blanket `verify_api_key` check. The real actor name now flows
into `AuditLogRepository.append()` (via `identity.actor`), closing the
"every row's Actor is the constant `api-key`" gap called out everywhere
else in this document and in `docs/security_policy.md` - for any caller
using a configured, named key. When `MANAGEMENT_API_KEYS` is not set at
all, the single `MANAGEMENT_API_KEY` is still treated as actor
`"api-key"` / role `"admin"`, i.e. exactly today's deployed behaviour,
unchanged, until named per-person keys are actually configured.

`tests/test_rbac.py` covers the registry-parsing (legacy fallback, the
empty-string-from-docker-compose case, malformed JSON, missing
actor/role, unknown role) and permission-check logic directly, the same
DB-free style as `tests/test_audit.py` / `tests/test_audit_anchor.py` -
not yet run against a live container, deferred to the next joint
testing pass along with the rest of this update.

Explicitly out of scope: the two analytics services (ChannelAudience,
Detection) are untouched - they still check one shared
`ANALYTICS_API_TOKEN` with no role distinction and no per-user identity.
"Auditor" is defined with its `audit_read` permission exactly as the
Roles table specifies, but no API route currently exposes reading the
audit log, so an auditor-role key would currently have no routes it can
actually call - a placeholder for a future read endpoint, not an
oversight.

## Key / secret management implementation (not a П1-П3 metric - descriptive)

`MANAGEMENT_API_KEY` (management-app), `ANALYTICS_API_TOKEN` (shared by
channel-audience-app and detection-app), and `POSTGRES_PASSWORD` are no
longer hardcoded in `app.py` / `docker-compose.yml`: they are read via
`os.environ[...]` (raises `KeyError` loudly at startup if unset) and
Docker Compose `${VAR}` substitution, sourced from a gitignored root
`.env`. `.env.example` (root) and `telegramparser.client/.env.example`
are the committed placeholder templates.

This is **not** a rotation: the values now living in `.env` are the same
ones that were previously hardcoded and have been visible in this
repository's git history. While doing this work, a second, pre-existing
leak was found - `telegramparser.client/.env` (the real client-UI admin
password) was already tracked in git, with no `.gitignore` entry for any
`.env` file at all before this pass. That file now has an `.env.example`
counterpart and `.gitignore` coverage, but it has not yet been removed
from git history, and none of the exposed values (API key, analytics
token, Postgres password, admin password) have been rotated to fresh
ones - see `docs/security_policy.md`'s "Key / secret management" section
for the full remaining gap list.

## D31-INTEGRATION implementation (not yet certifying "D3.1. Інтегрований прототип")

`tests/test_end_to_end.py` now automates the manual end-to-end
verification run against the production database on 2026-11-30
described above: generate synthetic comments -> write + verify a
RAW/WORM artifact -> record `CollectionRuns` provenance -> normalise
(language detection + text normalisation) -> ingest into the live
`Comments` table -> run an indexed search (asserting the GIN-indexed
path, not the ILIKE fallback, is what actually ran) -> read-only-verify
the live `AuditLog` hash chain -> write and verify a controlled export
-> clean up its own `Comments`/`CollectionRuns` rows. It does **not**
drive a real Telegram collection (QR login/Telethon) - "ingest" means
inserting already-fetched, fabricated rows, the same scope limitation
`tests/test_collection.py`'s skip-stub already documents - and it does
**not** write to `AuditLog` itself, specifically because that table is
an append-only hash chain and a test that appended to the real one on
every run would permanently grow production's audit trail.

This test skips itself with a clear reason if no live Postgres is
reachable, so `pytest tests/` still stays green without the Docker
stack up - but it has **not yet actually been run** against the live
stack (deferred, like `tests/test_audit_anchor.py` and
`tests/test_rbac.py`, to the next joint testing pass). Every repository/
model call it makes was checked by hand against the real signatures in
`raw_storage.py`, `repositories.py`, `export_catalog.py`,
`language_id.py`, `text_normalize.py`, and
`sandbox/synthetic_data/generate.py`, but that is not a substitute for
actually executing it.

## Metadata validation implementation (not yet certifying "P2. Обов'язкові поля >=99%")

`metadata_validation.py` validates every raw reply observed during a
collection run against the required-field list in
`docs/metadata_registry.md` and writes a `metadata_validation.json`
summary (total/valid/invalid, separate unknown-sender and non-text
counts) into that run's `raw_storage/<collection_id>/` directory.
Purely observational - a record failing validation is still collected
and stored, just counted. `tests/test_metadata.py` covers the logic
directly (not yet run - deferred). The actual >=99% figure needs a real
control sample run through this and has not been measured.

## Chain-of-custody RAW->ANALYTICS + analytics audit/RBAC (2026-11-30)

Closed the gap `docs/chain_of_custody.md` and `SECURITY.md` previously
flagged: an analytics run (`POST /analyze` on either
`TelegramParser.ChannelAudience` or `TelegramParser.Detection`) now
writes a `provenance.json` (via `analytics_provenance.py`, duplicated
into both services) alongside its output, recording which
`CollectionId`s contributed to the `Comments` snapshot it analyzed, the
row count/date range, and a SHA-256 of every output file - the missing
RAW -> ANALYTICS link. Both services also now actually enforce
`check_token()` on every route (it existed but was dead code before
this), log every `/analyze`/`/results`/`/results/{filename}` call to a
local `analytics_audit.jsonl` (a separate, simpler log from
management-app's hash-chained `AuditLog` - deliberately, per the
checklist's "Analytics rule logs kept separately" wording), and no
longer advertise `allow_origins=["*"]` with credentials on. While doing
this, found and fixed a second hardcoded `ANALYTICS_API_TOKEN` value (in
`telegram_management_service.py`, missed by the original Z1-SECRETS
pass).

None of this has been run against the live stack yet - deferred to the
next joint testing pass, same as the rest of this update.

## TF-IDF/NMF topic persistence (Z3 "keywords/topics")

`thread_id` was already wired into the live collection pipeline
(`TelegramManagementService._thread_id_for()` -> `Comments.ThreadId`)
before this pass - confirmed by reading that code, no change needed.
What was actually missing was the other half of checklist Z3's combined
line: `TelegramParser.ChannelAudience`'s existing TF-IDF+NMF topic model
(`topic_model_nmf_better()`) computed topics on every `/analyze` run but
never wrote them anywhere durable.

Added `sql/migrations/0005_topics.sql` (new `Topics` table,
`Comments.TopicId` FK column - also folded into `sql/create_tables.sql`
for a from-scratch install, and the `Topic`/`Comment.TopicId` SQLAlchemy
model in `models.py`) and
`TelegramParser.ChannelAudience/analytics_topics.py`, which
`run_analysis()` now calls after fitting the topic model: writes one
`Topics` row per (this run, channel in the snapshot, topic index) and
points each comment's `TopicId` at the row matching its own channel and
assigned topic index. Shares one `AnalysisRunId` with that same run's
`provenance.json` (`analytics_provenance.write_provenance_manifest()`
now accepts an optional `run_id` so the two can be cross-referenced).
Degrades gracefully - logs a warning and returns without raising - if
migration 0005 is not applied; the rest of the run's output is
unaffected either way, same convention as every other migration-gated
column in this project.

`tests/test_analytics_topics.py` covers the two guard clauses that run
before any DB access (missing `Id` column, a `topic_labels` length
mismatch) against a stub engine whose `.begin()` raises if reached -
proving those guards actually short-circuit rather than coincidentally
returning 0. The real INSERT/UPDATE path, and whether per-channel topic
scoping behaves as intended against a live Postgres database, has not
been run - deferred to the next joint testing pass, same as everything
else in this update. Migration 0005 itself has NOT been applied to the
production database.

## Offline-first / DMZ network separation (Z1-OFFLINE-FIRST)

Before this pass, all five containers in `docker-compose.yml` shared one
flat Docker network - there was no DMZ/analytics isolation of any kind,
and both analytics services queried `Comments` directly over that shared
network.

Implemented: `docker-compose.yml` now defines `collection_net`
(`postgres`, `management-app`) and `analytics_net`
(`channel-audience-app`, `detection-app`, plus `management-app` and
`client-app`, which both legitimately need to reach both tiers - see
that file's comments). `channel-audience-app` and `detection-app` are
not members of `collection_net` under this default topology, so they
have no network route to `postgres` at all. Since they can no longer
query it directly, `management-app` now does so itself and hands each
one a one-way, write-once, Fernet-encrypted snapshot of `Comments`
(`TelegramParser.ServerPy/analytics_transfer.py`, new) through a
bind-mounted `./analytics_transfer` directory (read-write on
management-app, read-only on both analytics services); the matching
decrypt side is duplicated into `TelegramParser.ChannelAudience` and
`TelegramParser.Detection`. Both services' existing `/analyze?input_path=`
mechanism (previously `detection-app`-only, manual-use-only) now carries
this transfer file; `ChannelAudience` gained the equivalent
`load_data()`/file-input support it did not have before.
`ANALYTICS_TRANSFER_KEY` is a new, dedicated secret - deliberately not
reused from `POSTGRES_PASSWORD`/`MANAGEMENT_API_KEY`/`ANALYTICS_API_TOKEN`.

Honestly, against the checklist's exact wording (see
`docs/security_policy.md`'s "Offline-first / DMZ separation" section for
the full breakdown): network separation and the encrypted one-way
transfer are real; "separate key management" is satisfied only in the
narrow sense of "a separate key" (no PKI, no rotation, manual
distribution); `client-app` is a documented, one-way exception that
still proxies directly to both analytics services so the UI can show
their results; and this whole thing is a single-host bind-mount, not a
genuinely separate multi-host/air-gapped deployment - the encryption
compensates for not having network-level isolation of the transfer
itself, but has not been evaluated as sufficient for an actual
network-crossing transfer.

**"Test: analytics with no network" has NOT been run.** The property
("these containers cannot reach postgres") is true by construction of
`docker-compose.yml` as written, but nobody has brought the stack up and
confirmed it - `tests/test_analytics_transfer.py` covers the encryption
round-trip and failure modes in isolation (DB-free), not the network
topology itself. Deferred to the next joint testing pass, same as
everything else in this update.
