# Metadata registry

**Status: field dictionary below reflects the current implemented schema.
The validation/required-field *policy* columns are a draft proposal, not
yet an approved registry per checklist §4 ("Реєстр метаданих і політик -
Затверджений ... Підтвердження затвердження - внутрішній документ
установи"). Treat this file as input to that approval, not the approval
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
| `SearchVector` | TSVECTOR (generated, `to_tsvector('simple', coalesce(NormalizedText, CommentText, ''))`) | yes | no (derived) | Z3-D31-SEARCH full-text index column - see `sql/migrations/0004_search_index.sql`. Computed automatically by Postgres; application code never writes to it. `'simple'` config chosen over `'english'`/`'russian'` because this data mixes uk/ru/en text - see that migration's header comment |

Indexes (per `sql/create_tables.sql`): `(Country, SenderId)`, `(SenderId)`,
`(CommentDate)`, `(Language)`, `(ThreadId)`, `(ChannelUserName)`, GIN on
`SearchVector`. **No unique constraint on the natural key** -
deduplication is enforced only in application code
(`CommentsRepository.get_by_post_comment_and_channel`). A DB-level unique
constraint is recommended before claiming "З1/П2. Цілісність 100%" or
"D3.1" integration formally.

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
(also named under this same checklist line) already exist separately in
`TelegramParser.ChannelAudience` (see `experiments/ACIT_2026/README.md`),
not wired to this search pipeline or to `Comments.NormalizedText`/
`Language`.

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

- `Comments.CollectionId`, `Comments.Language`, `Comments.NormalizedText`
  and `Comments.ThreadId` all exist in code
  (`TelegramParser.ServerPy/models.py`) and in
  `sql/migrations/0001_collection_provenance.sql` /
  `sql/migrations/0003_language_normalization.sql` respectively - **neither
  migration is applied to the live database yet**. Unlike `CollectionRuns`
  start/finish and the RAW-artifact write (which each have their own
  try/except and degrade gracefully if their table/column is missing),
  the `Comments` INSERT itself always sets all four of these columns: if
  the live table does not have them yet, the INSERT fails outright and
  comment collection stops working entirely, rather than degrading - see
  `docs/installation.md`'s migration-first warning before deploying this
  code.
- "Typing" (full message content-type: photo/video/voice/sticker/...) is
  NOT modelled - only a coarse text/non-text split exists today
  (`text_normalize.is_empty()` on the normalised text). Capturing the raw
  Telegram message's media type would need a schema change plus capturing
  more from the Telethon message object at ingestion - not done.
- No separate RAW-vs-CURATED distinction: `Comments` holds parsed/typed
  data directly, there is no immutable RAW layer underneath it (see
  `SECURITY.md` / checklist §1 "WORM").
