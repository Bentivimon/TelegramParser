# Security policy (roles, access, audit, key management)

**Status: partially implemented.** This document describes the target
state the checklist (§1 "Аудит і доступ", "Offline-first / ІБ") asks for,
and is explicit about what exists today vs. what's planned, so the Stage 1
ІБ-audit (target: 0 critical findings) has an honest starting point rather
than a document describing a system that doesn't exist yet.

For the live list of concrete, currently-known gaps, see the root
[`SECURITY.md`](../SECURITY.md) - this file is the policy/design doc;
that one is the issue tracker-style gap list.

## Roles (implemented 2026-11-30 for management-app; analytics services still out of scope)

| Role | Intended access |
|---|---|
| Collector operator | Trigger/monitor collection, re-authorize sessions |
| Analyst | Read `Comments`/analytics results, run search/export |
| Auditor | Read-only access to audit log and integrity manifests |
| Admin | Everything above + configuration, backup/restore |

`TelegramParser.ServerPy/rbac.py` (Z1-RBAC) now enforces exactly this
table on every `/api/telegram/*` route: each API key maps, via the
`MANAGEMENT_API_KEYS` JSON registry (see `.env.example`), to an *actor*
name (used as the real `AuditLog.Actor`, replacing the old constant
`"api-key"`) and one of these four roles, and each route declares which
permission (`stats_query`, `export_excel`, `search`, `export_search`,
`collect`, `qr_manage`) it needs via `rbac.require_permission(...)`. A
caller with an insufficient role gets `403 Forbidden`. "Auditor" is
defined with its `audit_read` permission as specified in the table above,
but no route exposes reading the audit log yet, so that role currently
grants no actual API access - a placeholder for when such a route exists,
not an oversight. `tests/test_rbac.py` covers the registry parsing and
permission logic directly (not yet run against a live container -
deferred, like `tests/test_audit_anchor.py`, to the next joint testing
pass).

When `MANAGEMENT_API_KEYS` is not set, every request authenticated with
the single `MANAGEMENT_API_KEY` is treated as actor `"api-key"` / role
`"admin"` - today's exact historical behaviour, kept as the default so
this change does not alter access for the already-deployed key until
someone deliberately configures named, role-scoped keys.

Still out of scope: the two analytics services' own token check
(`check_token()` in `TelegramParser.Detection/app.py`) is defined but not
actually applied to their routes, and neither analytics service has any
role distinction - RBAC here only covers `management-app`.

## Audit logging (implemented, migration applied; external anchor and per-actor RBAC added 2026-11-30)

A tamper-evident `AuditLog` table now exists
(`TelegramParser.ServerPy/audit_log.py`, `repositories.py`'s
`AuditLogRepository`, `sql/migrations/0002_audit_log.sql` - applied to the
production database on 2026-11-30), wired into every `/api/telegram/*`
route that reads or writes data: `/stats/senders`,
`/stats/senders/{id}/comments`, `/comments/export_excel`,
`/comments/channel/{channelId}` (success *and* error), and
`/comments/search`/`/comments/search/export` each append one row via
`TelegramManagementService.audit()` in `app.py`. Verified against the real
production database on 2026-11-30: `stats_query`, `search`, `export_search`,
and `collect` rows were all appended correctly during stack testing (see
`STAGE_1_RESULTS.md`).

Each row's `Hash` commits to its own fields plus the previous row's
`Hash` - the same technique certificate-transparency logs use - so editing
or deleting any row breaks every later row's hash chain in a way
`AuditLogRepository.verify_chain()` / `audit_log.verify_chain_rows()` can
detect (`tests/test_audit.py` exercises this directly: a tampered field,
a deleted row, and a reordered pair are all caught). This is what gives
"захист цілісності журналу" a concrete, checkable meaning.

What this does **not** yet give:

- ~~**RBAC / per-user actor identity.** Every row's `Actor` is currently
  the constant `"api-key"`...~~ **Closed 2026-11-30 (Z1-RBAC)** for
  `management-app`: see the "Roles" section above - `AuditLog.Actor` is
  now the real actor name from the caller's `MANAGEMENT_API_KEYS` entry
  (or still `"api-key"` for the legacy single-key fallback, which is
  honest, not a gap: there genuinely is only one identity behind that
  key until it is replaced with named ones). The two analytics services
  remain unauthenticated/unattributed - out of scope for this change.
- ~~**An external anchor.** The chain is self-contained...~~ **Partially
  closed 2026-11-30 (Z1-AUDIT-ANCHOR):**
  `TelegramParser.ServerPy/audit_anchor.py` periodically takes a
  checkpoint of the current chain tip (latest `AuditLog.Id` + `Hash` +
  row count), writes it write-once (same `O_CREAT|O_EXCL` technique as
  `raw_storage.py`) to a separate volume (`./audit_anchor`, mounted into
  `management-app`), and chains the checkpoints themselves the same way.
  `write_anchor_checkpoint.py` takes a new checkpoint;
  `verify_anchor_chain.py` cross-checks every checkpoint against the
  *live* `AuditLog` table, which is what actually detects a
  recompute-the-whole-table rewrite that happened after a checkpoint was
  taken (`tests/test_audit_anchor.py` exercises the pure hash-chain math
  the same way `tests/test_audit.py` does for `AuditLog` itself - not yet
  run, see note below). This is a **periodic, local** anchor, not a
  real-time, off-host one: nothing is scheduled to run these two scripts
  unattended yet (same open item as `backup/*.ps1` - see
  `backup/README.md`), and the checkpoint files live on the same host as
  the database, so an attacker with root on that host could still delete
  or rewrite them (closing that needs the checkpoints to actually leave
  the machine - e.g. folded into the off-host copy of backups once that
  exists - not done yet).
- **Read/query-path audit for the two analytics services** - only
  `management-app`'s own endpoints are wired in so far.

`management-app`'s own `telegram` logger still has no configured handlers
of its own, so this `AuditLog` table - not the application log - is the
actual audit trail going forward.

## Key / secret management (implemented 2026-11-30; rotation and separation still open)

`MANAGEMENT_API_KEY` (management-app), `ANALYTICS_API_TOKEN` (shared by
channel-audience-app and detection-app), and `POSTGRES_PASSWORD` are read
from environment variables (`os.environ[...]`, which fails loudly at
startup if unset) instead of being hardcoded in `app.py` / in
`docker-compose.yml`. The values are supplied via a gitignored root
`.env` (`.env.example` in the repo root is the committed placeholder
template; `docker-compose.yml`'s `${VAR}` references are substituted from
it automatically by Docker Compose).

Still open:

- **No rotation.** The values moved into `.env` are the *same* values
  that were previously hardcoded and have been visible in this
  repository's git history (and, for the API key, in prior test/export
  output pasted during manual verification). Generating fresh values and
  rotating to them is a separate step, not done in this pass.
- **A pre-existing leak, found while doing this work:**
  `telegramparser.client/.env` - containing the real admin password used
  to log into the client UI - was already committed to this repository
  (not introduced by this change; `.gitignore` previously had no `.env`
  pattern at all). `telegramparser.client/.env.example` now exists as
  the placeholder template, `.env` is now gitignored, but removing the
  already-tracked file from git history and rotating that password are
  still outstanding (`git rm --cached telegramparser.client/.env` plus a
  history rewrite/force-push, so the file stops appearing in future
  clones - left for the repo owner to run deliberately rather than done
  automatically here).
- **No real secret store.** `.env` is a plaintext file on disk, not a
  managed secret store (Vault, cloud KMS, etc.) - acceptable for this
  development stage but not for a production deployment.
- **No per-key separation.** `channel-audience-app` and `detection-app`
  still trust the same `ANALYTICS_API_TOKEN` - no per-service distinction
  yet.

## Offline-first / DMZ separation

The checklist asks for a DMZ-facing collection tier isolated from an
air-gapped analytics tier, with encrypted transfer and separate key
management between them, plus a test proving analytics can run with no
network access. Until this pass, all five containers shared one flat
Docker Compose network with no such split at all.

What is now actually in place, honestly against each piece of that
wording:

- **Network separation**: `docker-compose.yml` defines two networks -
  `collection_net` (`postgres`, `management-app`) and `analytics_net`
  (`channel-audience-app`, `detection-app`, plus `management-app` and
  `client-app`, which legitimately need both). `channel-audience-app` and
  `detection-app` are not members of `collection_net` - under this
  default topology they have no network route to `postgres` at all, which
  is a real, checkable property (`docker exec <analytics container>
  getent hosts postgres` fails to resolve), not just a claim.
- **"Test: analytics with no network"**: satisfied in the specific sense
  that the analytics services no longer need, and by default cannot
  reach, the collection tier's database or anything else on
  `collection_net` - they operate entirely off a file management-app
  drops for them. This has **not been run** against the live stack yet
  (deferred, like everything else this session - see
  `STAGE_1_RESULTS.md`), so it is a property of the configuration as
  written, not yet an executed test with a recorded result.
- **Secured transfer**: `management-app` queries `Comments` itself and
  writes the result to a bind-mounted directory
  (`./analytics_transfer`, git-ignored) that both analytics services
  mount read-only - a one-way, local filesystem handoff, not a network
  call. "Secured" here means encrypted at rest (see next point) and
  write-once (same O_CREAT|O_EXCL technique as `raw_storage.py`), not
  secured-in-transit in the TLS sense - there is no network transit for
  this specific hop, by construction.
- **Encryption**: the transfer file is encrypted with `cryptography`'s
  `Fernet` (authenticated symmetric encryption) before being written -
  see `TelegramParser.ServerPy/analytics_transfer.py`.
- **Separate key management**: `ANALYTICS_TRANSFER_KEY` is a distinct
  secret from `POSTGRES_PASSWORD`, `MANAGEMENT_API_KEY`, and
  `ANALYTICS_API_TOKEN` - in the narrow sense of "a separate key for this
  purpose", not a full PKI or key-rotation scheme. The same key still has
  to be copied into both sides' `.env` manually by whoever deploys this;
  there is no automated distribution or rotation.

What this does **not** fully satisfy, stated plainly rather than
overclaimed:

- **`client-app` touches both networks.** Its nginx config
  (`telegramparser.client/nginx.conf`) proxies directly to
  `channel-audience-app`/`detection-app` as well as `management-app`, so
  a browser can view analytics results at all - this is the one
  deliberate exception to "isolated analytics tier", and it is a one-way
  exception (HTTP requests only reach the analytics services' existing
  `/results`-style read endpoints; it gives the analytics containers no
  path back to `postgres`). A genuinely air-gapped deployment would need
  a separate mechanism for viewing analytics output (e.g. a second
  workstation on the analytics network only) - not implemented here.
- **This is a single-host bind-mount, not a multi-host transfer.** The
  "DMZ" and "analytics" tiers are still two Docker networks on the same
  Docker host/daemon, not two physically or virtually separate hosts -
  the encryption-at-rest here has not been validated as sufficient for a
  deployment where the transfer genuinely has to cross a network (it
  would additionally need transport security for that hop, which this
  does not add).
- **Manual key distribution, no rotation.** As above - `ANALYTICS_TRANSFER_KEY`
  is one static shared secret, set once in `.env` on each side.
- **`channel-audience-app`/`detection-app` still contain working
  Postgres-query code paths**, kept deliberately so a non-DMZ/local-dev
  deployment can re-attach them to `collection_net` if desired - the
  isolation is enforced by `docker-compose.yml`'s default topology, not
  by removing the capability from the code.

## Backup / recovery

See [`backup_recovery.md`](backup_recovery.md).
