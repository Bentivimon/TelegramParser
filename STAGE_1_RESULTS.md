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
| D3.1. Інтегрований прототип | Збір + WORM + індекси | Passed live, 2026-12-02 (`tests/test_end_to_end.py`, full Docker stack, real Postgres) - see "D31-INTEGRATION" section below | tests/test_end_to_end.py |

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
throwaway container and verifies it is queryable, timing the run) exist,
with continuous WAL archiving configured in `docker-compose.yml`'s
`postgres` service - see `docs/backup_recovery.md` and
`backup/README.md`.

**Run live end-to-end on 2026-12-02** against the real stack (250158
real `Comments` rows): `docker compose up -d --force-recreate postgres`
confirmed `archive_mode = on`; a forced `pg_switch_wal()` confirmed
segments actually land under `backups/wal_archive/` (50 segments present
after normal activity + the forced switch); `daily_check.ps1` reported
`[OK] WAL archive has 50 segment(s) from the last 24h` and copied
`sessions/`; `full_backup.ps1` produced a 102MB base backup + a
`sessions/` copy and pruned 53 WAL segments past the 4-week retention
window; `restore_drill.ps1` restored that base backup into a throwaway,
isolated container (never touching the real `telegram_parser_db`) and
confirmed it came up queryable with exactly **250158** `Comments` rows -
an exact match against production, not just "non-empty". **RTO measured:
34.8 seconds** (this one run, this one backup size/hardware - not a
statistical claim).

Getting to that result required fixing **three real bugs in
`restore_drill.ps1` itself**, all surfaced only by actually running it
for the first time:
1 and 2: two `docker rm`/`pg_isready` calls relied on `2>$null` to
   suppress a native command's non-zero exit code, which does not work
   on PowerShell 7.4+ (`$PSNativeCommandUseErrorActionPreference`
   defaults to `$true` there, so a non-zero exit becomes a terminating
   error under `$ErrorActionPreference = "Stop"` regardless of stream
   redirection). The `pg_isready` readiness-polling loop was the more
   serious of the two: it would have thrown on the very first iteration
   where Postgres wasn't ready yet, which is the *normal* state on every
   run - meaning this script could never have completed on that
   PowerShell version. Fixed with `try { ... } catch {}` around each
   call.
2. The final verification query (`psql -c 'SELECT count(*) FROM
   "Comments";'`) hit the exact same Windows/native-exe argument-quoting
   bug already documented in `docs/manual_test_plan.md`'s "Windows /
   PowerShell equivalents" section: the embedded double-quoted
   `"Comments"` silently lost its quotes crossing into `docker exec`'s
   argv on Windows, so Postgres folded it to `comments` and raised
   `relation "comments" does not exist`. Fixed the same way as that
   section: piped via stdin instead of `-c`.

Still true: nothing is scheduled to run unattended yet (needs a manual
Task Scheduler registration step - the `schtasks` commands in
`backup/README.md` are examples, not yet registered), and
point-in-time-to-latest recovery (base backup + replaying the
separately-archived WAL past it, rather than just restoring the base
backup on its own) is still not scripted.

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
same way `tests/test_audit.py` does for `AuditLog`.

**Run live against the real stack on 2026-12-02**:
`write_anchor_checkpoint.py` took a checkpoint of the then-current chain
tip and `verify_anchor_chain.py` confirmed it matches the live
`AuditLog` table; a deliberate tamper test (hand-editing one row's
`Hash` via `UPDATE "AuditLog" SET "Hash"='deadbeef' WHERE "Id" = 1`) was
then run against `AuditLogRepository.verify_chain()` (the deeper,
full-table check, exercised both standalone and via
`tests/test_end_to_end.py`'s own chain-verification step) and correctly
reported a single `ChainViolation` at `Id=1`, with no false-positive
cascading onto later, untouched rows - confirming the chain-break
localizes to the actual tampered row rather than flagging everything
downstream of it. This is still a **local, periodic** anchor: nothing is
scheduled to take checkpoints unattended yet, and the checkpoint files
have not been copied off the primary host, so a privileged attacker with
root on that host could still defeat it by also deleting/rewriting the
checkpoint files themselves - see `docs/security_policy.md`'s "Audit
logging" section.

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
DB-free style as `tests/test_audit.py` / `tests/test_audit_anchor.py`.

**Run live against the real stack on 2026-12-02** via direct `curl`
calls through `management-app`'s RBAC-protected routes with
`MANAGEMENT_API_KEYS` configured for `analyst`/`collector` roles plus
the legacy admin key: a request with an unrecognized key and a request
with a known-but-unauthorized role both correctly returned **403**
(confirmed by reading `rbac.py`: this module deliberately never returns
401 for either case - `get_identity()` and `require_permission(...)`'s
wrapper both raise 403 uniformly, arguably to avoid revealing whether a
key exists at all - this is intentional design, not a bug, correcting
earlier guidance in this project's own test plan that expected a 401).
A request with a correctly-scoped key returned 200. One transient `000`
(curl connection failure) was observed on the very first call right
after `docker compose up -d`, traced to the container being marked "Up"
before uvicorn finished binding its port - not an RBAC defect, confirmed
by the identical request succeeding seconds later.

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
ones that were previously hardcoded. A second, pre-existing leak was
found during this work - `telegramparser.client/.env` (a real client-UI
admin credential) was already tracked in git, with no `.gitignore` entry
for any `.env` file at all before this pass.

**2026-12-01/02: this leak briefly went live in the public GitHub repo,
and was then properly purged.** The repository was made public (per the
project's grant ТЗ - "Відкрита наука" requires the source to be
published openly) before the git-history purge below had been done; a
direct check of `telegramparser.client/.env`'s commit history on
GitHub confirmed the original leaking commits were visible while the
repo was public. The repo was switched back to private immediately on
noticing this. A `gitleaks` scan of the full history then found **two
real hardcoded secret values** (not just the one `.env` file -  the same
two values were also hardcoded directly in several still-live source
files, e.g. `app.py`/`Analytics.jsx`, going back to the original .NET
version) plus 4 harmless false positives (example RBAC keys in
`docs/manual_test_plan.md`). Both real values were confirmed never
deployed anywhere live and dead/unused, and only one local clone of the
repo existed, making a history rewrite safe. Fixed with
`git filter-repo --replace-text <rules>` (redacting both secret
*strings* wherever they appear across any commit/blob, not just
deleting one file's history - `--path --invert-paths` alone would have
destroyed the history of files that still legitimately exist today),
verified clean by both a direct `git log --all -p | grep` for the
values (empty) and a repeat `gitleaks` scan (15 -> 4, only the known-fake
findings remaining), then force-pushed and republished as public.
One residual, low-risk note: a now-orphaned commit remained reachable
by its exact SHA on GitHub for a time after the force-push (standard
GitHub dangling-commit behaviour, not a failed purge) - moot here since
both values are confirmed dead, but the general lesson holds regardless
of history rewriting: anything ever pushed to a public (even briefly
public) repo should be treated as permanently compromised.

None of the exposed values (API key, analytics token, Postgres
password, the client-UI admin credential) have been rotated to fresh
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
stack up.

**Run live on 2026-12-02 against the real Docker stack: 1 passed.**
Getting there required fixing two real infrastructure bugs, both
invisible from reading the code and surfaced only by actually executing
it for the first time: (1) an unpinned `pip install pytest` picked up a
broken `pytest==9.2.0` that crashed on its own `pytest_sessionstart` -
fixed by pinning `pytest==8.3.4`; (2) this test's `_run()` helper called
`asyncio.run()` three separate times while sharing `db.py`'s
module-level async connection pool across those loop boundaries, which
on Windows surfaces as `asyncpg.exceptions.InterfaceError: cannot
perform operation: another operation is in progress` once a pooled
connection outlives the event loop it was opened on - fixed by disposing
the engine (`await engine.dispose()`) at the end of every `_run()` call.
The full suite (`pytest tests/`) passed **105 passed, 3 skipped**
afterwards. Every repository/model call this test makes was already
checked by hand against the real signatures before this run, and that
hand-check turned out accurate - the live run found no logic defects in
the test itself, only the two infrastructure issues above.

## Metadata validation implementation (not yet certifying "P2. Обов'язкові поля >=99%")

`metadata_validation.py` validates every raw reply observed during a
collection run against the required-field list in
`docs/metadata_registry.md` and writes a `metadata_validation.json`
summary (total/valid/invalid, separate unknown-sender and non-text
counts) into that run's `raw_storage/<collection_id>/` directory.
Purely observational - a record failing validation is still collected
and stored, just counted. `tests/test_metadata.py`'s logic was run as
part of the full `pytest tests/` pass on 2026-12-02 (105 passed, 3
skipped overall).

The one real collection run so far
(`raw_storage/34946a94-231e-460d-8fd5-cf8ac5d5d107/`, 2026-11-30) has no
`metadata_validation.json` - checked and confirmed this is expected, not
a wiring bug: `git log --oneline --all -- TelegramParser.ServerPy/metadata_validation.py`
shows exactly one commit in the entire repo history (2026-12-02's), i.e.
this file and its call site in `telegram_management_service.py` were
written and first committed only during this testing pass, after that
Nov-30 run already happened. Live end-to-end verification against a
*new* collection would need an actual QR-login Telegram session, which
is out of scope for this pass. The actual >=99% figure still needs a
real control sample run through this and has not been measured.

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

**Run live against the real stack on 2026-12-02**, as part of the same
DMZ/transfer verification below: the resulting `provenance.json` for a
real 248973-row analysis run correctly recorded
`"mode": "transfer"`, the real `CollectionId`
(`34946a94-231e-460d-8fd5-cf8ac5d5d107`), the real date range, and a
SHA-256 for every output file it produced (including the new
`topic_assignments.json` - see the TF-IDF/NMF section below), confirming
the RAW -> ANALYTICS link holds for a genuine live run, not just by
reading the code.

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
model in `models.py`).

**A real architectural bug was found and fixed on 2026-12-02, live
against the real stack**, not caught by `tests/test_analytics_topics.py`
because that test only exercises the two DB-free guard clauses. The
original design had `TelegramParser.ChannelAudience/analytics_topics.py`
open its **own** direct `create_engine(...)` connection to `postgres`
and write `Topics`/`Comments.TopicId` itself, inside `run_analysis()`.
That is fundamentally incompatible with the Z1-OFFLINE-FIRST DMZ network
split below: `channel-audience-app` has no network route to `postgres`
at all under that topology, so every such write failed with
`psycopg2.OperationalError: could not translate host name "postgres"`
- and the `try/except` around it silently swallowed that, logging a
misleading `"most likely migration not applied"` warning instead of the
real cause. Confirmed live: with migration 0005 actually applied and a
real 250158-row analysis run completed, `Comments.TopicId` stayed NULL
for every single row, and the log showed exactly that OperationalError.

**Fixed by moving the Postgres write to `management-app`**, which still
has a route to `postgres` (it sits on both `collection_net` and
`analytics_net`). `analytics_topics.py` (ChannelAudience/Detection side)
now only serializes the per-run topic assignments to a
`topic_assignments.json` file inside its own output folder, covered by
the existing `/results` and `/results/{filename}` endpoints like any
other output file - no new endpoint needed. A new module,
`TelegramParser.ServerPy/analytics_topics_writeback.py`, does the actual
`INSERT INTO "Topics"` / `UPDATE "Comments" SET "TopicId"` using
management-app's own connection.
`telegram_management_service.py`'s `run_data_analysis_async()` now polls
the analytics service's `/results` for `done.txt` after `POST /analyze`
returns (which only means "queued", since `run_analysis()` is a FastAPI
`BackgroundTask`) before fetching and applying that file - with a
120-second timeout and graceful skip (not a failure) if a service never
produces `topic_assignments.json` (e.g. `detection-app`, which has no
topics feature at all). One more real bug surfaced and was fixed during
this: `asyncpg` (unlike `psycopg2`) requires an actual `datetime` object
for a `TIMESTAMPTZ` bind parameter via raw `text()`, not an ISO string -
the first live attempt failed with
`asyncpg.exceptions.DataError: invalid input for query argument $5:
'...' (expected a datetime.date or datetime.datetime instance, got
'str')`, fixed with `datetime.fromisoformat(...)` before binding (same
reason `audit_log.py` already stores a `datetime` object rather than its
`.isoformat()` string, per that file's own comment on it).

**Verified live end-to-end on 2026-12-02** against all 250158 real
`Comments` rows: migration 0005 applied; `run_data_analysis_async()`
triggered manually against the real stack; `channel-audience-app`'s NMF
run completed and wrote `topic_assignments.json`; `management-app`
polled, fetched it, and committed the write-back - **90 `Topics` rows**
(9 channels x 10 topics) and **248973 of 250158** `Comments.TopicId`
values populated (the remaining 1185 were excluded upstream, at
`load_data()`'s row count - the loaded/transferred snapshot itself was
248973 rows per that run's `provenance.json`, not a loss introduced by
the topic write-back). `detection-app`'s poll correctly timed out after
120s with no error (it has no `topic_assignments.json` to produce) -
confirmed non-fatal to the overall trigger.

`tests/test_analytics_topics.py` still only covers the two guard
clauses that run before any file/DB access (missing `Id` column, a
`topic_labels` length mismatch) against a stub - worth extending to
cover the new file-based path and `analytics_topics_writeback.py`
directly, not yet done.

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

**"Test: analytics with no network" was run live on 2026-12-02** -
`tests/test_analytics_transfer.py` already covered the encryption
round-trip and failure modes in isolation (DB-free); this is the live
network-topology check that no pytest run can do:

- `docker network ls` confirmed both `telegramparser_collection_net` and
  `telegramparser_analytics_net` exist as separate bridge networks.
- `docker compose exec channel-audience-app python3 -c
  "socket.gethostbyname('postgres')"` raised `socket.gaierror` (no
  route) - confirming the isolation is real, not just a code path that
  happens not to be exercised.
- The same command from `management-app` resolved without error
  (confirming it, and only it, sits on both networks).
- A live transfer file's first 200 bytes decoded to
  `gAAAAA...` - the standard Fernet token prefix (version byte +
  timestamp), confirming genuine ciphertext, not a readable CSV header.
- **Negative test**: temporarily commented out `ANALYTICS_TRANSFER_KEY`
  in `.env` and re-triggered - `run_data_analysis_async()` failed hard
  with `"Failed to build the Z1-OFFLINE-DMZ analytics transfer snapshot
  ... ANALYTICS_TRANSFER_KEY is not set"`, wrote **zero** new files
  under `analytics_transfer/` (confirmed: directory listing unchanged
  before/after), and made **no** attempt to fall back to direct
  Postgres access from the analytics services (which would be
  impossible anyway given the network split) - confirming this is a
  hard requirement, not a silent degrade. Key restored and
  `management-app` recreated afterwards.

This also uncovered the real bug described in the "TF-IDF/NMF topic
persistence" section above: the topic write-back path had its own,
separate direct-to-Postgres connection that this network split broke
silently. Fixed there, not here - this section's own transfer mechanism
was already correctly network-isolated throughout.
