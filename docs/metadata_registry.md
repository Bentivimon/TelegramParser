# Metadata registry

**Status: field dictionary below reflects the current implemented schema.
The "Proposed required" column is now actually enforced in code (see
"Required-field validation" below, added 2026-11-30) - but it is still a
*draft* registry, not an approved one: formal approval per checklist §4
("Реєстр метаданих і політик - Затверджений ... Підтвердження
затвердження - внутрішній документ установи") is a separate internal
institutional sign-off step, not something this repository can satisfy
on its own. Treat this file as input to that approval, not the approval
itself.**

## Table `Comments`

Defined in `TelegramParser.ServerPy/models.py` / `sql/create_tables.sql`.

| Field | Type | Nullable (DB) | Proposed "required" for П2 purposes | Notes |
|---|---|---|---|---|
| `Id` | BIGSERIAL (PK) | no | - | surrogate key |
| `ChannelUserName` | TEXT | no | yes | part of natural/dedup key |
| `PostId` | INTEGER | no | yes | part of natural/dedup key |
| `CommentId` | INTEGER | no | yes | part of natural/dedup key |
| `CommentDate` | TIMESTAMPTZ | no | yes | |
| `CommentText` | TEXT | no (empty string allowed) | proposed: yes, but allow empty for media-only comments | measured 98.60% non-empty in a 9899-row sample (2026-09-22) |
| `SenderId` | BIGINT | no | yes | `-1` sentinel = unknown/unresolved sender (measured 3/9899 in the same sample) |
| `Country` | TEXT (`'UK'` \| `'RU'`) | no | yes | set by the caller per collection request, not detected |
| `Language` | TEXT (`'uk'`\|`'ru'`\|`'en'`\|`'other'`\|`'unknown'`) | yes | proposed: no (informational) | detected per-comment by `language_id.detect_language()` at ingestion - a rule-based heuristic, not a certified classifier (see that module's docstring); NULL for rows predating migration 0003 or collected before this field existed. Distinct from `Country`: `Country` is which channel/audience the comment came from (declared by the caller), `Language` is what script/vocabulary the text itself is in - the two can disagree (e.g. an English comment under an RU-tagged channel) |
| `NormalizedText` | TEXT | yes | proposed: no (informational) | `CommentText` after `text_normalize.normalize_text()` (Unicode NFC + whitespace/zero-width cleanup); NULL for the same reason as `Language` |
| `ThreadId` | INTEGER | yes | no | best-effort reply-thread root id (see `TelegramManagementService._thread_id_for()`); NULL for the same reason as `Language`, or where Telethon did not expose enough information to determine it |
| `TopicId` | BIGINT (FK -> `Topics.TopicId`, `ON DELETE SET NULL`) | yes | no (informational) | TF-IDF/NMF topic assignment from the most recent `TelegramParser.ChannelAudience` analysis run that covered this comment - see "TF-IDF/NMF topic persistence" below. NULL until an analysis run has covered this comment's channel, for rows predating `sql/migrations/0005_topics.sql`, or if that migration is not applied at all (write-back degrades gracefully, not required for collection) |
| `SearchVector` | TSVECTOR (generated, `to_tsvector('simple', coalesce(NormalizedText, CommentText, ''))`) | yes | no (derived) | Z3-D31-SEARCH full-text index column - see `sql/migrations/0004_search_index.sql`. Computed automatically by Postgres; application code never writes to it. `'simple'` config chosen over `'english'`/`'russian'` because this data mixes uk/ru/en text - see that migration's header comment |

Indexes (per `sql/create_tables.sql`): `(Country, SenderId)`, `(SenderId)`,
`(CommentDate)`, `(Language)`, `(ThreadId)`, `(TopicId)`, `(ChannelUserName)`,
GIN on `SearchVector`. **No unique constraint on the natural key** -
deduplication is enforced only in application code
(`CommentsRepository.get_by_post_comment_and_channel`). A DB-level unique
constraint is recommended before claiming "З1/П2. Цілісність 100%" or
"D3.1" integration formally.

## Required-field validation (Z2-P2-METADATA)

`TelegramParser.ServerPy/metadata_validation.py` validates every raw
reply against the "Proposed required" column above
(`ChannelUserName`/`PostId`/`CommentId`/`CommentDate`/`SenderId`/
`Country` must be present and non-empty; `CommentText` must be present
as a field but may be an empty string) at the same point
`telegram_management_service.py` writes the RAW/WORM artifact for a
collection run, and writes a `metadata_validation.json` summary
(total/valid/invalid counts, the valid fraction, and - per the
checklist's "unknown senders, gaps and non-text comments tracked
separately" wording - separate `unknown_sender_count` and
`non_text_count` figures) into that same run's `raw_storage/<collection
id>/` directory, write-once like every other manifest in this project.

A record failing a required field is counted as invalid but is **not**
dropped - `validate_rows()` is purely observational, so collection never
stops or silently loses a row because of a validation finding; the
manifest is what a "П2. Обов'язкові поля" measurement run would read
`valid_count`/`total` from. `SenderId == -1` (the sentinel
`telegram_management_service.py` already writes when Telethon exposes no
sender) and an empty `CommentText` (media-only comment) are each
expected, bounded conditions, not data-quality failures, so they are
reported in their own counters rather than folded into
`invalid_count`.

`tests/test_metadata.py` covers this directly (pure, no DB dependency).
Not yet measured: the actual "П2. Обов'язкові поля >=99%" figure needs a
real control sample run through this, which has not been done - see
STAGE_1_RESULTS.md.

## Search (Z3-D31-SEARCH)

`CommentsRepository.search()` (`TelegramParser.ServerPy/repositories.py`)
combines metadata filters (`Country`, `Language`, `SenderId`,
`ChannelUserName`, `CommentDate` range) with an optional free-text query
matched against `SearchVector` via `websearch_to_tsquery`/`ts_rank`, exposed
as `GET /api/telegram/comments/search`. Unlike every other
migration-dependent path in this project, this one is designed to degrade
gracefully: if `SearchVector` does not exist yet (migration 0004 not
applied), the repository catches the resulting error and falls back to a
plain `ILIKE` scan over `CommentText` - slower and unranked, but search
still works. The response reports which path was used (`"mode":
"indexed"|"fallback"|"metadata-only"`).

Controlled export (`GET /api/telegram/comments/search/export`,
`format=csv|jsonl|xlsx`) runs the same search and writes the result set
through `export_catalog.py` - the same write-once-then-read-only +
SHA-256/512-manifest pattern as `raw_storage.py`, under a fresh
`export_id` in `export_catalog/` (bind-mounted, git-ignored, same as
`raw_storage/`). This is the "controlled ... catalogue with a manifest"
half of the checklist's Z3/D3.1 wording; every export is also written to
the `AuditLog` (see `docs/security_policy.md`).

Not yet measured: "П3. Пошук p95 <=2s at N<=100k messages" needs a
100k-message benchmark against representative queries, which has not been
run - see `STAGE_1_RESULTS.md`. TF-IDF/NMF and keyword/topic extraction
(also named under this same checklist line) are produced by
`TelegramParser.ChannelAudience` (see `experiments/ACIT_2026/README.md`)
and are now persisted onto `Comments.TopicId` (see "TF-IDF/NMF topic
persistence" below) - but `CommentsRepository.search()` above does not
use topics as a filter or ranking signal, and nothing here feeds topics
back into `Language`/`NormalizedText`, which remain LID/normalisation-only
columns.

## TF-IDF/NMF topic persistence (Z3)

`TelegramParser.ChannelAudience/analytics_topics.py`'s
`write_topic_assignments()` closes the "keywords/topics" half of
checklist Z3's combined line (LID/normalisation/`ThreadId` are already
covered above). Every `POST /analyze` run on that service re-fits one
TF-IDF+NMF model (`topic_model_nmf_better()`) across the whole queried
snapshot and, before writing its provenance manifest, writes one `Topics`
row per (this run, channel present in the snapshot, topic index) and
points each comment's `Comments.TopicId` at the row matching its own
channel and assigned topic index.

Topic ids and keywords are **not a stable taxonomy** - every run re-fits
the model from scratch, so a given `TopicIndex` means something different
each time (see `Topic`'s docstring in
`TelegramParser.ServerPy/models.py`). `Comments.TopicId` therefore always
reflects only the most recent run that covered that comment's channel, by
design - not a historical record of every past assignment. Scoping each
`Topics` row to one channel (even though one NMF fit covers every channel
in the snapshot at once, so the keyword list is identical across channels
within a run) means a later run whose snapshot only covers some channels
only overwrites `TopicId` for comments in those channels.

Requires `sql/migrations/0005_topics.sql` (new `Topics` table and
`Comments.TopicId` column) - **written but not yet applied to the
production database or end-to-end tested** (see `STAGE_1_RESULTS.md`).
Degrades gracefully if not applied: `write_topic_assignments()` catches
the resulting DB error, logs a warning, and returns without raising - the
rest of that service's analysis output (CSV/graph files, the provenance
manifest) is unaffected either way, same convention as "Required-field
validation" above. `tests/test_analytics_topics.py` covers the two
guard clauses that run before any DB access (missing `Id` column, a
`topic_labels` length mismatch); the actual INSERT/UPDATE path needs a
live database and is left for the manual end-to-end verification pass,
same split as `tests/test_audit_anchor.py`/`tests/test_recovery.py`.

## Table `SenderCrossCountryStatistics`

Derived/aggregated table, refreshed by the Postgres function
`update_sender_cross_country_statistics()`. Only senders with at least one
comment in a UK-tagged channel **and** one in an RU-tagged channel are
present.

| Field | Type | Notes |
|---|---|---|
| `Id` | BIGSERIAL (PK) | |
| `SenderId` | BIGINT (UNIQUE) | |
| `UaCommentsCount` | INTEGER | |
| `RuCommentsCount` | INTEGER | |

## Not yet modelled

- ~~`Comments.CollectionId`, `Comments.Language`, `Comments.NormalizedText`
  and `Comments.ThreadId`... neither migration is applied to the live
  database yet~~ **Both `sql/migrations/0001_collection_provenance.sql`
  and `sql/migrations/0003_language_normalization.sql` were applied to
  the production database on 2026-11-30** (see STAGE_1_RESULTS.md) -
  all four columns are live. The degrade-gracefully-if-missing caveat
  below is kept for anyone running against an older, not-yet-migrated
  database: unlike `CollectionRuns` start/finish and the RAW-artifact
  write (which each have their own try/except), the `Comments` INSERT
  itself always sets all four of these columns, so on an un-migrated
  database the INSERT fails outright and collection stops working
  entirely rather than degrading - see `docs/installation.md`'s
  migration-first warning. `Comments.TopicId` (`sql/migrations/0005_topics.sql`)
  is the exception to that "always sets, fails outright if missing" rule:
  it is written by a separate, later, best-effort step
  (`analytics_topics.write_topic_assignments()`, not the collection-time
  `Comments` INSERT), so an un-migrated database for *that* column alone
  does not break collection at all - see "TF-IDF/NMF topic persistence"
  above.
- "Typing" (full message content-type: photo/video/voice/sticker/...) is
  NOT modelled - only a coarse text/non-text split exists today
  (`text_normalize.is_empty()` on the normalised text, and
  `metadata_validation.py`'s `is_non_text` flag below). Capturing the raw
  Telegram message's media type would need a schema change plus capturing
  more from the Telethon message object at ingestion - not done.
- ~~No separate RAW-vs-CURATED distinction~~ **Done** - see
  `TelegramParser.ServerPy/raw_storage.py` and
  `docs/chain_of_custody.md`: every collection run now writes an
  immutable RAW artifact (pre-dedup, every reply observed) before the
  deduplicated, typed rows land in `Comments` (CURATED).
