# Security policy (roles, access, audit, key management)

**Status: mostly not yet implemented.** This document describes the target
state the checklist (§1 "Аудит і доступ", "Offline-first / ІБ") asks for,
and is explicit about what exists today vs. what's planned, so the Stage 1
ІБ-audit (target: 0 critical findings) has an honest starting point rather
than a document describing a system that doesn't exist yet.

For the live list of concrete, currently-known gaps, see the root
[`SECURITY.md`](../SECURITY.md) - this file is the policy/design doc;
that one is the issue tracker-style gap list.

## Roles (target - not yet enforced in code)

| Role | Intended access |
|---|---|
| Collector operator | Trigger/monitor collection, re-authorize sessions |
| Analyst | Read `Comments`/analytics results, run search/export |
| Auditor | Read-only access to audit log and integrity manifests |
| Admin | Everything above + configuration, backup/restore |

Today: every `/api/telegram/*` call is gated by a single shared `X-Api-Key`
header checked against one hardcoded constant (`verify_api_key` in
`app.py`) - there is no per-role distinction, and the two analytics
services' own token check (`check_token()`) is defined but not actually
applied to their routes. This is a single flat trust level, not RBAC.

## Audit logging (implemented, migration applied; RBAC/external anchor still open)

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

- **RBAC / per-user actor identity.** Every row's `Actor` is currently the
  constant `"api-key"` (see `AUDIT_ACTOR` in `app.py`) because there is
  still only one shared API key - there is no way yet to attribute a call
  to a specific person. The roles table above remains entirely
  unenforced.
- **An external anchor.** The chain is self-contained: a sufficiently
  privileged attacker (e.g. anyone with direct DB access) could rewrite
  the *entire* table self-consistently by recomputing every hash from
  scratch. Closing this would need periodically publishing the latest
  `Hash` somewhere outside this database - not done.
- **Read/query-path audit for the two analytics services** - only
  `management-app`'s own endpoints are wired in so far.

`management-app`'s own `telegram` logger still has no configured handlers
of its own, so this `AuditLog` table - not the application log - is the
actual audit trail going forward.

## Key / secret management (target - not yet implemented)

Currently: the shared API key, the analytics API token, and the Postgres
password are all hardcoded in source / `docker-compose.yml` (see root
`SECURITY.md`). Target: move all of these to environment variables backed
by a secret store (or at minimum `.env`, excluded from git), rotate the
values that have been visible in this repository's history/test output,
and separate the `management-app` key from the two analytics services'
token.

## Offline-first / DMZ separation (target - not yet implemented)

The checklist asks for a DMZ-facing collection tier isolated from an
air-gapped analytics tier, with encrypted transfer and separate key
management between them, plus a test proving analytics can run with no
network access. Today all five containers share one Docker Compose network
with no such split. This is a design change, not a configuration tweak -
flagging it here rather than understating it.

## Backup / recovery

See [`backup_recovery.md`](backup_recovery.md).
