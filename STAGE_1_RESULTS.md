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
signed audit protocol or finding count, every row's actor is the constant
`"api-key"` (no RBAC/per-user identity), and the chain has no external
anchor (a privileged attacker with direct DB access could still rewrite it
self-consistently).
