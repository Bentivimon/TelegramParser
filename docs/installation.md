# Installation / quick start

## Requirements

- Docker + Docker Compose
- A Telegram `api_id` / `api_hash` (from https://my.telegram.org) for the
  account that will do the collecting
- A real Telegram account to scan the QR login with (this is a user-account
  client via Telethon/MTProto, not a bot)

## Run

```bash
docker compose up -d --build
```

This builds and starts 5 containers (see `docker-compose.yml`):

| Service | Purpose | Port (host:container) |
|---|---|---|
| `client-app` | React/Vite front end behind nginx | `5002:80` |
| `management-app` | FastAPI + Telethon: auth, collection, stats worker | `8030:8000` |
| `channel-audience-app` | Analytics microservice (topic/network) | `8010:8000` |
| `detection-app` | Analytics microservice (coordinated-comment detection) | `8020:8000` |
| `postgres` | PostgreSQL 15, database `telegram` | `5433:5432` |

Open the UI at `http://localhost:5002`. For scripted/API access, or for
collection requests that may run longer than nginx's default 60s
`proxy_read_timeout`, call `management-app` directly on `:8030` instead of
going through the `:5002` front end.

## Applying the prepared migrations

Migrations `0001`-`0004` (`TelegramParser.ServerPy/sql/migrations/`) are
prepared but **none of them run automatically** - see each one's own
header comment, and the per-migration notes further down this file for
which ones are safe to apply late vs. which ones must be applied before
starting `management-app` with this code.

**If this is the existing database this project has already been using**
(real collected data, `sql/create_tables.sql` applied long ago): back it
up, then apply the migrations - do not re-run `sql/create_tables.sql`
(it uses plain `CREATE TABLE`, not `CREATE TABLE IF NOT EXISTS`, and will
fail against tables that already exist; its own header comment says this
too). A convenience script runs all four in order:

```bash
docker compose up -d postgres                       # make sure the DB container is up first
bash TelegramParser.ServerPy/sql/migrations/apply_all.sh
```

Review that script before running it - it only wraps the four
`docker exec ... psql ... < 000N_*.sql` commands so you don't have to
type them by hand; it does not run anything on its own. Each migration
file is individually idempotent (`IF NOT EXISTS` throughout), so running
it again later (e.g. after adding a 5th migration) is safe.

**If this is a brand-new database** (a fresh demo/test deployment, no
existing data): apply `sql/create_tables.sql` once instead - it already
includes every column/table/index from migrations 0001-0005, so none of
the migration files need to be applied afterwards.

Migration `0005_topics.sql` (TF-IDF/NMF topic persistence - see
`docs/metadata_registry.md`'s "TF-IDF/NMF topic persistence" section) is,
like 0004, safe to apply at any time: `TelegramParser.ChannelAudience`'s
write-back degrades gracefully (logs a warning, no-op) if it is missing.

Then bring up (or rebuild) the rest of the stack:

```bash
docker compose up -d --build
```

## First login

1. Open the UI (or `POST /api/telegram/qr/start` directly) and supply the
   `api_id`/`api_hash`.
2. Scan the returned QR code in the Telegram app **promptly** - the token
   is only valid for roughly 30 seconds; the client/testkit re-requests a
   fresh one automatically if it expires.
3. If the account has two-factor auth enabled, you'll be prompted for the
   cloud password (`/qr/password`).
4. The resulting Telethon `.session` file is written under `sessions/`
   (git-ignored) and survives container restarts - it is not deleted or
   regenerated automatically, only moved aside to `sessions/_backup_<ts>/`
   by a fresh "first login" flow.

## RAW storage / provenance (WORM) / LID & normalisation

`management-app` also writes a RAW artifact + SHA-256/512 manifest per
collection run under `./raw_storage` (bind-mounted the same way as
`sessions/`), and records each run in a new `CollectionRuns` table - see
`docs/chain_of_custody.md`. It also computes a per-comment `Language`
(`language_id.py`), `NormalizedText` (`text_normalize.py`) and best-effort
`ThreadId` - see `docs/metadata_registry.md`.

**Migrations `sql/migrations/0001_collection_provenance.sql` and
`sql/migrations/0003_language_normalization.sql` must both be applied
before deploying this version of the code** (neither is run
automatically). The two code paths this affects behave differently if a
migration is missing, and it matters which:

- `CollectionRuns.start()`/`.finish()` and the RAW-artifact write each have
  their own try/except: if migration 0001 is missing, these specific steps
  log an error and are skipped (no `collection_id`, no RAW artifact) -
  collection itself still completes.
- The `Comments` INSERT itself is **not** wrapped the same way: it always
  sets `CollectionId`, `Language`, `NormalizedText` and `ThreadId` on the
  new row. If the corresponding migration has not added those columns to
  the live table yet, this INSERT fails outright with a "column does not
  exist" error, and comment collection for that call fails entirely - it
  does **not** degrade gracefully. Apply both migrations (against a
  backed-up database) before restarting `management-app` with this code,
  not after.

## Search (Z3-D31-SEARCH)

`management-app` also exposes `GET /comments/search` and `GET
/comments/search/export` (format=csv/jsonl/xlsx), backed by a generated
full-text index column - see `sql/migrations/0004_search_index.sql` and
`docs/metadata_registry.md`'s "Search" section. Exports are written under
`./export_catalog` (bind-mounted, git-ignored, same pattern as
`raw_storage/`).

Unlike migrations 0001/0003 above, **migration 0004 is designed to be
safe to apply late**: `CommentsRepository.search()` catches the error if
`Comments.SearchVector` does not exist yet and falls back to a plain
`ILIKE` scan (slower, unranked, but functional) - it does not break
comment collection or any other endpoint. Apply it whenever convenient,
ideally before relying on the search endpoints for anything more than ad
hoc lookups.

## Configuration

Copy `.env.example` to `.env` and fill in real values before the first
`docker compose up` - `docker-compose.yml`'s environment blocks read
`POSTGRES_PASSWORD`, `MANAGEMENT_API_KEY`, `ANALYTICS_API_TOKEN`, and (see
"Offline-first / DMZ network separation" below) `ANALYTICS_TRANSFER_KEY`
from it; `MANAGEMENT_API_KEYS` (Z1-RBAC, per-key roles) is optional. See
`.env.example`'s own comments for what each one is and, for
`ANALYTICS_TRANSFER_KEY`, how to generate it. `api_id`/`api_hash` are
supplied separately, at login time through the UI/API, not via `.env`.

## Offline-first / DMZ network separation (Z1-OFFLINE-DMZ)

`docker-compose.yml` splits services across two Docker networks instead
of the single flat network every service used to share:
`collection_net` (`postgres`, `management-app`) and `analytics_net`
(`channel-audience-app`, `detection-app`, plus `management-app` and
`client-app`, which both need to reach both tiers - see that file's
comments for exactly why). `channel-audience-app` and `detection-app` are
**not** on `collection_net`: they have no network route to `postgres` at
all under this default topology, which is what makes "Test: analytics
with no network [to the collection tier]" a real, checkable property
rather than just a code path that happens to exist.

Since the two analytics services can no longer reach `postgres` directly,
`management-app` now queries `Comments` itself and hands them a one-way,
encrypted snapshot file instead - see
`TelegramParser.ServerPy/analytics_transfer.py`'s module docstring and
`docs/security_policy.md`'s "Offline-first / DMZ separation" section for
the full design and its honest limitations. **This requires
`ANALYTICS_TRANSFER_KEY` to be set** (see "Configuration" above) - without
it, `run_data_analysis_async()` logs an error and skips triggering
analysis entirely each cycle, rather than silently falling back to direct
DB access (which would just fail anyway, with no route to `postgres`).
This is a code-only change - no SQL migration is needed for it.

If upgrading an existing deployment: `docker compose up -d --build` after
pulling this change recreates the two networks and re-attaches every
service per the new topology automatically; no manual network surgery is
required. Set `ANALYTICS_TRANSFER_KEY` in `.env` *before* that command, or
the analytics services simply stop receiving new analysis runs (existing
output and the UI otherwise keep working) until it is set and
`management-app` is restarted.

## Known resource considerations

`detection-app` performs CPU-bound model training/evaluation as part of
each analysis cycle; on a small VM (observed: 2 vCPU / ~3.8 GiB RAM) this
noticeably slows or blocks the whole container while running, and the
same signal is currently enqueued twice per collection (once inside the
collection code path, once in the endpoint itself) - see `testkit/README.md`
and the Sept 2026 async-timing test results for measured numbers. Plan
capacity accordingly before a production deployment.
