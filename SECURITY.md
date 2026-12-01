# Security policy

## Supported versions

Pre-release / Stage 1 (I етап НДР) development. No tagged release yet
(see [`STAGE_1_RESULTS.md`](STAGE_1_RESULTS.md) and [`CHANGELOG.md`](CHANGELOG.md)).

## Reporting a vulnerability

Please do not open a public issue for a security problem. Contact a
maintainer listed in [`AUTHORS.md`](AUTHORS.md) directly instead.

## Known gaps as of this scaffolding pass (must be closed before a "0 critical
findings" ІБ-audit per checklist §2, П1)

These were found during earlier code review and are not yet fixed. Listed
here deliberately so they are tracked, not hidden:

- ~~`TelegramParser.ServerPy/app.py` hardcodes `API_KEY` directly in
  source rather than reading it from an environment variable / secret
  store.~~ **Fixed 2026-11-30 (Z1-SECRETS):** `API_KEY`/`API_TOKEN` in
  all three app services and `POSTGRES_PASSWORD` in `docker-compose.yml`
  are now read from environment variables (`MANAGEMENT_API_KEY`,
  `ANALYTICS_API_TOKEN`, `POSTGRES_PASSWORD`), sourced from a gitignored
  root `.env` (see `.env.example` for the template). The values
  themselves were not rotated in this pass - see
  `docs/security_policy.md`'s "Key / secret management" section for what
  is still open (rotation, and a pre-existing leaked
  `telegramparser.client/.env`).
- `TelegramParser.Detection/app.py`'s `check_token()` exists but is not
  wired in as an actual FastAPI dependency on the routes - i.e. the
  token is effectively not enforced. (Unrelated to the env-var move
  above - the token is now sourced safely, but still not checked.)
- ~~RBAC does not exist yet for `/api/telegram/*`...~~ **Fixed
  2026-11-30 for `management-app` (Z1-RBAC):**
  `TelegramParser.ServerPy/rbac.py` now maps each API key to a named
  actor and one of four roles (admin/collector/analyst/auditor, matching
  `docs/security_policy.md`'s Roles table) via the optional
  `MANAGEMENT_API_KEYS` registry, and every `/api/telegram/*` route
  requires a specific permission for its role - see
  `docs/security_policy.md`'s "Roles" section. The analytics services
  are unaffected - they still have no RBAC or per-user identity at all.
  A tamper-evident `AuditLog` hash chain now does exist
  (`TelegramParser.ServerPy/audit_log.py`,
  `sql/migrations/0002_audit_log.sql` - applied to production 2026-11-30)
  and is wired into every `/api/telegram/*` route, with every row's
  `Actor` now the real actor name from RBAC (or the legacy constant
  `"api-key"` only for callers still using the single fallback key), and
  as of 2026-11-30 has a periodic external anchor on top of it too
  (`TelegramParser.ServerPy/audit_anchor.py` +
  `write_anchor_checkpoint.py`/`verify_anchor_chain.py`) - that anchor is
  still local-host-only, not yet scheduled, and not yet copied off-host
  (see `docs/security_policy.md`'s "Audit logging" section for the full
  picture). `CollectionRuns` (see `docs/chain_of_custody.md`) separately
  records start/finish/status per collection attempt.
- `CORSMiddleware(allow_origins=["*"], allow_credentials=True)` on the
  analytics services is permissive and should be scoped before any public
  deployment.

## Data handling

- `sessions/` (Telegram `.session` files = live account access) and
  `output*/` must never be committed or published - see `.gitignore`.
- Raw per-run test evidence under `testkit/results/` may contain real
  scraped comments and is intentionally excluded from the public repo
  (see checklist §6: only synthetic or properly de-identified/aggregated
  data belongs in a public release).
