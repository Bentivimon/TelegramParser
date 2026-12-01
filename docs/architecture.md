# Architecture

A detailed version of this document (with diagrams) exists as
[`docs/Telegram_Auth_and_Comment_Collection.docx`](Telegram_Auth_and_Comment_Collection.docx),
with the same diagrams also available as standalone draw.io files under
[`docs/diagrams/`](diagrams/). This file is the Markdown-native summary for
browsing on GitHub.

## Components

- **`client-app`** - React 18 + Vite, served by nginx. Talks to
  `management-app` over `/api/telegram/*`.
- **`management-app`** - FastAPI service. Uses Telethon (MTProto, user
  account, not a bot) for all Telegram access, SQLAlchemy + asyncpg for
  Postgres. Owns authorization (QR login, 2FA), comment collection, and a
  background `StatisticsUpdateWorker` fed by an in-process `asyncio.Queue`.
- **`channel-audience-app`** / **`detection-app`** - independent FastAPI
  analytics microservices, triggered via `POST /analyze` from
  `management-app`. `channel-audience-app` does topic modelling (NMF) and
  network/community analysis; `detection-app` does coordinated-comment
  detection (rule-based heuristics + a trained ML classifier,
  weak-labelled). Z1-OFFLINE-DMZ: as of the `collection_net`/
  `analytics_net` split in `docker-compose.yml`, neither has a network
  route to `postgres` by default any more - `management-app` instead
  hands each one an encrypted snapshot file via a one-way bind-mount
  (`TelegramParser.ServerPy/analytics_transfer.py`); each still has code
  that *can* query Postgres directly (kept for non-DMZ/local-dev
  deployments that re-attach them to `collection_net`), it just has
  nothing to reach by default. See `docs/security_policy.md`'s
  "Offline-first / DMZ separation" section for the full picture.
- **`postgres`** - single instance, database `telegram`, on
  `collection_net` only (see above). Table `Comments` is the central
  store, with `SenderCrossCountryStatistics` as a derived/aggregated
  table refreshed by a Postgres function
  (`update_sender_cross_country_statistics()`).

## Authorization (QR login)

`management-app` keeps an in-memory registry (`AuthServiceManager`) mapping
a `sessionId` to an `(api_id, api_hash)` pair and a live `TelegramAuthService`.
`POST /qr/start` either confirms an already-authorized session (from a
persisted `.session` file) or begins `qr_login()` and returns a `tg://login`
link to render as a QR code; `POST /qr/confirm` waits (client-side) for the
scan; `POST /qr/password` handles the 2FA case
(`SessionPasswordNeededError`). The `sessionId` itself is only valid for the
life of the container process - it is regenerated on every restart - but
the underlying `.session` file persists on the `sessions/` bind mount, so a
restart does not require re-scanning a QR code (confirmed empirically, see
`testkit` restart scenario).

## Comment collection

For a given channel: resolve the entity, confirm it is a `Channel`, then
`iter_messages(limit=posts)` for the most recent posts (0.5s pause per
item - hardcoded), and for each post that has replies,
`iter_messages(reply_to=post.id, limit=comments)` for its comments (another
0.5s pause per item). Each comment is deduplicated against the DB on the
natural key `(ChannelUserName, PostId, CommentId)` **at the application
layer only** - there is no corresponding unique constraint in Postgres.
Unknown senders are stored with `SenderId = -1`. The response is a CSV
built in-memory (`text/csv`), not JSON with counters - this is why the test
kit derives "new vs. already-existing" by diffing `COUNT(*)` before/after
rather than reading it from the response.

Collection throughput observed in practice: roughly 1.0-1.5 comments/sec,
directly explained by the two hardcoded 0.5s sleeps (one per post, one per
comment).

## Async analytics trigger

The statistics-update signal is enqueued **twice** per collection call (once
inside the collection function itself, once again in the endpoint) - this
is a known duplication, not two independent features. Both
`channel-audience-app` and `detection-app` receive `POST /analyze` shortly
after collection finishes. `channel-audience-app`'s analysis has completed
in single-digit minutes in testing; `detection-app`'s analysis is
substantially slower (it appears to retrain/re-evaluate its model each time
rather than analysing only the new increment) and is the main CPU-bound hot
spot in the whole stack - see `docs/installation.md`'s capacity note.
